"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # 活动事务快照：{"db": 连接, "records": {模块名: 记录列表}}。
        # 单个模块的 edit 与跨模块的 edit_modules 共用同一套读取路径。
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    @staticmethod
    def write(db, module, records):
        # UPSERT：业务子域（如设备部署台账）可能在首次写入时才创建模块文档，
        # 不能依赖种子里已存在该模块行。
        db.execute(
            "INSERT INTO modules (name, records) VALUES (?, ?) "
            "ON CONFLICT(name) DO UPDATE SET records = excluded.records",
            (module, json.dumps(records, ensure_ascii=False)),
        )

    @contextmanager
    def edit(self, module):
        # 同一模块的嵌套 edit 复用外层事务快照（服务编排内部调用子领域服务时），
        # 不另开连接、不重复写回；由最外层事务统一提交。
        active = self.active.get()
        if active is not None and module in active["records"]:
            yield active["records"][module]
            return
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set({"db": db, "records": {module: records}})
            try:
                yield records
                self.write(db, module, records)
            finally:
                self.active.reset(token)

    @contextmanager
    def edit_modules(self, *modules):
        """一个事务内同时持有多个模块文档，供跨模块编排（存档核对/部署交接）使用。"""
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records_map = {module: self.read(db, module) for module in modules}
            token = self.active.set({"db": db, "records": records_map})
            try:
                yield records_map
                for module, records in records_map.items():
                    self.write(db, module, records)
            finally:
                self.active.reset(token)

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active is not None:
            records_map = active["records"]
            if module in records_map:
                return records_map[module]
            # 事务内读取尚未纳入快照的其他模块：复用同一连接，保证读到本事务视角。
            return self.read(active["db"], module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
