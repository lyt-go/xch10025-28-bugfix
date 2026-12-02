#!/usr/bin/env python3
"""端到端验收脚本：用 HTTP 走查任务叙述的两种数据变体与全部硬规则。

三个隔离临时库、三个本地端口，互不污染：
  S0 回归：干净种子上新建物种「羊」直接存档 —— 藏羚羊设备不得误拦（原 bug 复现点）。
  S1 凭据变体：羊组有现场完成凭据（未同步）→ 存档必须被 GPS-YANG-009 拦截并带结构化回执；
     无交接直接确认第二组 → DEPLOYMENT_CONFLICT；办理实地交接 → 保留三次/两次部署台账；
     羊在用期间存档仍被拦；回收后存档成功；已存档物种新部署被拒。
  S2 预约变体：羊组只有预约 → 羊存档成功；已存档羊的新部署（含通用确认部署动作）被拒；
     设备详情保留 D1 羊(已回收)/D2 藏羚羊(活动) 两条独立部署；两组核对信息与手续齐全；
     羊预约可核销为「未执行」。

运行：/workspace/backend/.venv/bin/python /workspace/selfcheck/verify_workflow.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

BACKEND = Path("/workspace/backend")
PYTHON = str(BACKEND / ".venv" / "bin" / "python")

failures: list[str] = []
passes = 0


def check(cond: bool, label: str, detail: object = "") -> None:
    global passes
    if cond:
        passes += 1
        print(f"  PASS  {label}")
    else:
        failures.append(f"{label} :: {detail}")
        print(f"  FAIL  {label} :: {detail}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Client:
    def __init__(self, base: str):
        self.base = base

    def call(self, method: str, path: str, body: dict | None = None, expect_json: bool = True):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                status = resp.status
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8")
            status = e.code
        if not expect_json:
            return status, raw
        try:
            return status, json.loads(raw)
        except json.JSONDecodeError:
            return status, {"_raw": raw}

    def get(self, path):
        return self.call("GET", path)

    def post(self, path, body=None):
        return self.call("POST", path, body or {})


@contextmanager
def server(db_path: Path):
    port = free_port()
    env = os.environ.copy()
    env["WORKBENCH_DB"] = str(db_path)
    proc = subprocess.Popen(
        [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        ready = False
        last = ""
        for _ in range(60):
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"uvicorn 提前退出:\n{out[-2000:]}")
            try:
                with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception as e:  # noqa: BLE001
                last = str(e)
                time.sleep(0.5)
        if not ready:
            raise RuntimeError(f"服务未就绪: {last}")
        print(f"[server] {base} db={db_path.name}")
        yield Client(base)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def create_sheep(c: Client, name: str = "羊") -> int:
    _, r = c.post("/api/species_register", {"values": {
        "物种名称": name, "保护等级": "国家二级", "分布区域": "三江源周边草场",
        "种群数量": "约8000", "栖息地类型": "高寒草甸", "登记人": "张凤龙",
        "登记日期": "2026-12-02", "备注说明": "验收脚本创建",
    }})
    assert r.get("ok"), r
    sid = r["entry"]["id"]
    _, r2 = c.post(f"/api/species_register/{sid}/actions", {"action": "确认入库"})
    assert r2.get("ok"), r2
    return sid


def create_conflict_device(c: Client, code: str, cla_individual: str, deploy_date: str = "2026-11-28") -> int:
    _, r = c.post("/api/tracking_device", {"values": {
        "设备编号": code, "设备类型": "GPS卫星项圈", "佩戴对象": f"藏羚羊#{cla_individual}",
        "信号频率": "401.650MHz", "电池续航": "24个月", "部署日期": deploy_date,
        "负责人": "张凤龙", "备注说明": "验收冲突设备；归约物种:藏羚羊",
    }})
    assert r.get("ok"), r
    return r["entry"]["id"]


def record_d1_sheep(c: Client, did: int, sheep_id: int, code: str, individual: str = "YQ-021"):
    _, r = c.post(f"/api/tracking_device/{did}/deployments", {
        "deployment_no": f"DEP-{code}-D1", "species_id": sheep_id,
        "individual": individual, "wearing_object": f"羊#{individual}",
        "group": "羊组", "effective_start": "2026-03-10", "effective_end": "2026-11-20",
        "状态": "已回收", "source": "历史部署（已回收）", "operator": "扎西",
        "credential_no": f"HS-{code}-D1", "note": "旧羊部署回收留痕",
    })
    assert r.get("ok"), r


def make_pickup(c: Client, did: int, group: str, species_id: int, target: str,
                order_no: str | None = None, appointment: str = "2026-12-01 08:30") -> dict:
    body = {"接领组别": group, "species_id": species_id, "目标个体": target,
            "预约时间": appointment, "预约人": group + "负责人"}
    if order_no:
        body["接机单号"] = order_no
    _, r = c.post(f"/api/tracking_device/{did}/pickups", body)
    assert r.get("ok"), r
    return r["order"]


def verify_order(c: Client, did: int, order: dict, credential: str, verifier: str = "现场核验员"):
    _, r = c.post(f"/api/tracking_device/{did}/pickups/{order['id']}/verify", {
        "核验凭据编号": credential, "核验人": verifier,
        "核验时间": "2026-12-01 11:20:00", "核验说明": "现场照片与签字凭据",
    })
    assert r.get("ok"), r
    return r["order"]


# ── S0：原 bug 回归（干净种子 + 新建羊档案直接存档） ─────────────────────────
def scenario_regression(tmp: Path) -> None:
    print("\n=== S0 回归：子串误拦修复（干净种子，羊无任何部署/预约） ===")
    with server(tmp / "s0.sqlite3") as c:
        _, devs = c.get("/api/tracking_device?size=200")
        cla_active = [d for d in devs["items"]
                      if "藏羚羊" in str(d.get("佩戴对象", "")) and d.get("status") in ("已部署", "信号正常")]
        check(len(cla_active) >= 2, "种子中确有藏羚羊活跃设备（GPS-CLA-001/SAT-CLA-008）",
              [(d["设备编号"], d["status"]) for d in cla_active])

        sid = create_sheep(c, "羊")
        check(sid == 9, "新羊物种档案 id=9（种子8个物种之后）", sid)

        _, res = c.post(f"/api/species_register/{sid}/actions", {"action": "存档记录"})
        check(res.get("ok") is True, "给「羊」存档成功，藏羚羊设备不再因名称片段拦截", res.get("message"))
        _, sp = c.get(f"/api/species_register/{sid}")
        check(sp.get("status") == "已存档", "羊档案状态已变为「已存档」", sp.get("status"))
        check(not res.get("blockers"), "成功回执不带 blockers", res.get("blockers"))


# ── S1：羊组有现场完成凭据（变体 A） ───────────────────────────────────────
def scenario_credential(tmp: Path) -> None:
    print("\n=== S1 凭据变体：羊组现场已核验但未同步；存档拦截→回执开设备→冲突→交接→回收→存档 ===")
    with server(tmp / "s1.sqlite3") as c:
        sheep_id = create_sheep(c)
        did = create_conflict_device(c, "GPS-YANG-009", "A091")
        check(did == 9, "冲突设备 id=9", did)
        record_d1_sheep(c, did, sheep_id, "GPS-YANG-009")

        sheep_order = make_pickup(c, did, "羊组", sheep_id, "羊#YQ-021", "JJ-009-01")
        sheep_order = verify_order(c, did, sheep_order, "XC-YANG-20261201-01", "羊组 扎西/索南")
        check(sheep_order["单据状态"] == "现场已核验" and sheep_order["核验凭据编号"],
              "羊组预约已登记现场完成凭据", sheep_order)

        cla_order = make_pickup(c, did, "藏羚羊组", 1, "藏羚羊#A091", "JJ-009-02",
                                appointment="2026-11-28 10:00")
        cla_order = verify_order(c, did, cla_order, "XC-CLA-20261128-09", "张凤龙")
        _, conf = c.post(f"/api/tracking_device/{did}/deployments/confirm", {
            "order_id": cla_order["id"], "deployment_no": "DEP-GPS-YANG-009-D2",
            "effective_start": "2026-11-28", "operator": "张凤龙",
        })
        check(conf.get("ok") is True and conf["deployment"]["状态"] == "活动",
              "藏羚羊组从设备工作台确认 D2 活动部署", conf.get("message"))

        # 1) 存档被拦，且只拦真正的同物种在途凭据设备
        _, arc = c.post(f"/api/species_register/{sheep_id}/actions", {"action": "存档记录"})
        check(arc.get("ok") is False, "羊存档被拦截（羊组现场凭据构成真实在途挂接）", arc.get("message"))
        blockers = arc.get("blockers", [])
        check(len(blockers) == 1, f"拦截回执恰好 1 条证据（实际 {len(blockers)}）",
              [(b["kind"], b["device_code"]) for b in blockers])
        b0 = blockers[0] if blockers else {}
        check(b0.get("kind") == "field_verification", "拦截类型=现场已核验在途挂接", b0.get("kind"))
        check(b0.get("device_id") == did and b0.get("device_code") == "GPS-YANG-009",
              "回执指向实际拦住它的设备 GPS-YANG-009", b0)
        check(b0.get("open_path") == f"/tracking_device/{did}", "回执携带设备详情页路径", b0.get("open_path"))
        check(b0.get("order_no") == "JJ-009-01" and b0.get("credential_no") == "XC-YANG-20261201-01",
              "回执含羊组接单与凭据编号", b0)
        blocker_ids = {b.get("device_id") for b in blockers}
        check(1 not in blocker_ids and 8 not in blocker_ids,
              "种子里的藏羚羊设备 GPS-CLA-001(id1)/SAT-CLA-008(id8) 未被误列为羊的阻塞设备", blocker_ids)

        # 2) 设备详情：两条独立部署 + 两组核对视图
        _, detail = c.get(f"/api/tracking_device/{did}/detail")
        deps = detail["deployments"]
        check(len(deps) == 2, "详情 initially 保留 D1/D2 两条独立部署", [d["部署编号"] for d in deps])
        d1, d2 = deps
        check(d1["部署编号"] == "DEP-GPS-YANG-009-D1" and d1["物种名称"] == "羊"
              and d1["状态"] == "已回收" and d1["生效开始"] == "2026-03-10"
              and d1["生效结束"] == "2026-11-20" and d1["实际佩戴对象"] == "羊#YQ-021",
              "D1 旧羊部署编号/生效范围/佩戴对象完整保留", d1)
        check(d2["部署编号"] == "DEP-GPS-YANG-009-D2" and d2["物种名称"] == "藏羚羊"
              and d2["状态"] == "活动" and d2["实际佩戴对象"] == "藏羚羊#A091",
              "D2 藏羚羊部署独立编号/范围/对象", d2)
        gmap = {g["group"]: g for g in detail["groups"]}
        check(set(gmap) >= {"羊组", "藏羚羊组"}, "两个组各自有核对卡片", list(gmap))
        check(gmap["藏羚羊组"]["actually_received"] is True, "藏羚羊组=本轮当前实际取得设备",
              gmap["藏羚羊组"])
        check(gmap["羊组"]["actually_received"] is False and gmap["羊组"]["order_state"] == "现场已核验",
              "羊组有凭据但尚未同步，暂未计为当前取得", gmap["羊组"])
        sheep_keys = {a["key"] for a in gmap["羊组"]["next_actions"]}
        check({"confirm", "handover"} <= sheep_keys, "羊组可继续的手续含同步确认/实地交接", sheep_keys)

        # 3) 不办交接直接确认羊组 → 双确认冲突
        _, conflict = c.post(f"/api/tracking_device/{did}/deployments/confirm",
                              {"order_id": sheep_order["id"]})
        check(conflict.get("ok") is False and conflict.get("code") == "DEPLOYMENT_CONFLICT",
              "同一设备不能向两个已核现场组同时确认部署（返回冲突回执）",
              (conflict.get("code"), conflict.get("message")))
        check(conflict.get("conflict", {}).get("current_deployment", {}).get("部署编号")
              == "DEP-GPS-YANG-009-D2",
              "冲突回执指明当前活动部署 D2", conflict.get("conflict"))

        # 4) 办理实地交接（羊组凭据同步入账）
        _, ho = c.post(f"/api/tracking_device/{did}/handover", {
            "order_id": sheep_order["id"], "note": "羊组现场凭据属实，设备实地转交羊组",
        })
        check(ho.get("ok") is True and ho["deployment"]["物种名称"] == "羊"
              and ho["deployment"]["状态"] == "活动", "实地交接新开羊 D3 活动部署", ho.get("message"))
        check(ho["closed_deployment"]["部署编号"] == "DEP-GPS-YANG-009-D2"
              and ho["closed_deployment"]["状态"] == "已交接", "旧 D2 置为已交接但记录保留",
              ho.get("closed_deployment"))
        _, detail2 = c.get(f"/api/tracking_device/{did}/detail")
        deps2 = detail2["deployments"]
        check(len(deps2) == 3, "台账现有 D1/D2/D3 三次部署且全部保留", [d["部署编号"] for d in deps2])
        check([d["状态"] for d in deps2] == ["已回收", "已交接", "活动"],
              "部署状态链正确（回收/交接/活动）", [d["状态"] for d in deps2])
        dev = detail2["device"]
        check(dev["佩戴对象"] == "羊#YQ-021" and str(dev.get("物种档案ID")) == str(sheep_id),
              "设备当前归属更新为羊（新归属不覆盖旧部署）", (dev["佩戴对象"], dev.get("物种档案ID")))
        gmap2 = {g["group"]: g for g in detail2["groups"]}
        check(gmap2["羊组"]["actually_received"] is True
              and gmap2["羊组"]["current_deployment_no"] == "DEP-GPS-YANG-009-D3",
              "交接后羊组=本轮真正拿到设备的组", gmap2["羊组"])
        check(gmap2["藏羚羊组"]["actually_received"] is False,
              "藏羚羊组卡片不再显示为当前取得（历史可查）", gmap2["藏羚羊组"])

        # 5) 羊实际在用 → 再次存档仍被拦，物种档案没有被存掉
        _, arc2 = c.post(f"/api/species_register/{sheep_id}/actions", {"action": "存档记录"})
        check(arc2.get("ok") is False and len(arc2.get("blockers", [])) >= 1,
              "羊设备实际在用时再次存档仍被拦截（不会把在用羊档案存掉）", arc2.get("message"))
        _, sp = c.get(f"/api/species_register/{sheep_id}")
        check(sp["status"] == "已入库", "羊物种档案仍为「已入库」，未被错误存档", sp["status"])

        # 6) 回收设备 → 活动部署闭环 → 存档成功
        _, rec = c.post(f"/api/tracking_device/{did}/actions", {"action": "回收设备"})
        check(rec.get("ok") is True, "通用「回收设备」动作成功并联动台账", rec.get("message"))
        _, detail3 = c.get(f"/api/tracking_device/{did}/detail")
        active_now = [d for d in detail3["deployments"] if d["状态"] == "活动"]
        check(not active_now and detail3["device"]["status"] == "已回收",
              "回收后无活动部署，设备状态=已回收", detail3["device"]["status"])
        _, arc3 = c.post(f"/api/species_register/{sheep_id}/actions", {"action": "存档记录"})
        check(arc3.get("ok") is True, "羊设备回收后羊存档成功", arc3.get("message"))
        _, sp2 = c.get(f"/api/species_register/{sheep_id}")
        check(sp2["status"] == "已存档", "羊档案最终状态=已存档", sp2["status"])

        # 7) 已存档物种不能再确认新部署为活动
        _, blocked_new = c.post(f"/api/tracking_device/{did}/deployments/confirm", {
            "species_id": sheep_id, "wearing_object": "羊#YQ-099", "group": "羊组",
        })
        check(blocked_new.get("ok") is False and blocked_new.get("code") == "SPECIES_ARCHIVED",
              "已存档羊物种的新部署确认被拒", (blocked_new.get("code"), blocked_new.get("message")))

        # 8) 值班员回查：历史真实部署全部还在
        _, detail4 = c.get(f"/api/tracking_device/{did}/detail")
        codes = {d["部署编号"] for d in detail4["deployments"]}
        check({"DEP-GPS-YANG-009-D1", "DEP-GPS-YANG-009-D2", "DEP-GPS-YANG-009-D3"} <= codes,
              "值班员可从设备详情回查三轮真实部署编号", codes)


# ── S2：羊组只有预约（变体 B） ─────────────────────────────────────────────
def scenario_appointment_only(tmp: Path) -> None:
    print("\n=== S2 预约变体：羊组只有预约无凭据；羊可存档；藏羚羊设备不拦；台账两组可查 ===")
    with server(tmp / "s2.sqlite3") as c:
        sheep_id = create_sheep(c)
        did = create_conflict_device(c, "GPS-YANG-010", "A092", deploy_date="2026-11-29")
        record_d1_sheep(c, did, sheep_id, "GPS-YANG-010", individual="YQ-021")

        sheep_order = make_pickup(c, did, "羊组", sheep_id, "羊#YQ-021", "JJ-010-01",
                                  appointment="2026-12-02 09:00")
        check(sheep_order["单据状态"] == "已预约" and not sheep_order.get("核验凭据编号"),
              "羊组数据仅为有效预约单（无现场完成凭据）", sheep_order["单据状态"])

        cla_order = make_pickup(c, did, "藏羚羊组", 1, "藏羚羊#A092", "JJ-010-02",
                                appointment="2026-11-29 10:00")
        cla_order = verify_order(c, did, cla_order, "XC-CLA-20261129-02", "张凤龙")
        _, conf = c.post(f"/api/tracking_device/{did}/deployments/confirm", {
            "order_id": cla_order["id"], "deployment_no": "DEP-GPS-YANG-010-D2",
            "effective_start": "2026-11-29",
        })
        check(conf.get("ok"), "藏羚羊 D2 工作台确认成功", conf.get("message"))

        # 存档：只有预约不构成同物种活跃设备；当前设备归属藏羚羊（不同物种）
        _, arc = c.post(f"/api/species_register/{sheep_id}/actions", {"action": "存档记录"})
        check(arc.get("ok") is True, "仅预约的羊组不阻塞羊存档，藏羚羊设备也不拦", arc.get("message"))
        check(not arc.get("blockers"), "存档成功无拦截回执", arc.get("blockers"))
        _, sp = c.get(f"/api/species_register/{sheep_id}")
        check(sp["status"] == "已存档", "羊档案=已存档", sp["status"])

        # 已存档后，羊组那张预约即使去确认部署也必须被拒
        _, blocked = c.post(f"/api/tracking_device/{did}/deployments/confirm",
                            {"order_id": sheep_order["id"]})
        check(blocked.get("ok") is False and blocked.get("code") == "SPECIES_ARCHIVED",
              "已存档物种的预约单不能确认成活动部署", (blocked.get("code"), blocked.get("message")))

        # 通用工作台「确认部署」动作对已存档羊同样拦截（新建一台羊佩戴设备并带部署日期）
        _, nd = c.post("/api/tracking_device", {"values": {
            "设备编号": "GPS-YANG-011", "设备类型": "GPS卫星项圈", "佩戴对象": "羊#YQ-030",
            "信号频率": "401.650MHz", "电池续航": "24个月", "部署日期": "2026-12-02",
            "负责人": "扎西", "备注说明": "备用羊设备"}})
        check(nd.get("ok"), "可登记归属羊的新设备档案（在库）", nd.get("message"))
        ndid = nd["entry"]["id"]
        _, ga = c.post(f"/api/tracking_device/{ndid}/actions", {"action": "确认部署"})
        check(ga.get("ok") is False and "已存档" in ga.get("message", ""),
              "通用确认部署动作拦截已存档羊物种", ga.get("message"))

        # 详情页：两条独立部署 + 两组手续
        _, detail = c.get(f"/api/tracking_device/{did}/detail")
        deps = detail["deployments"]
        check(len(deps) == 2, "保留两次独立部署", [d["部署编号"] for d in deps])
        d1, d2 = deps
        check(d1["部署编号"] == "DEP-GPS-YANG-010-D1" and d1["生效开始"] == "2026-03-10"
              and d1["生效结束"] == "2026-11-20"
              and d1["实际佩戴对象"] == "羊#YQ-021" and d1["状态"] == "已回收",
              "D1 羊旧部署编号/生效范围/实际佩戴对象独立保留", d1)
        check(d2["部署编号"] == "DEP-GPS-YANG-010-D2" and d2["生效开始"] == "2026-11-29"
              and d2["实际佩戴对象"] == "藏羚羊#A092" and d2["状态"] == "活动",
              "D2 藏羚羊部署独立保留且当前活动", d2)
        gmap = {g["group"]: g for g in detail["groups"]}
        check(gmap["藏羚羊组"]["actually_received"] is True, "藏羚羊组查到本轮真正拿到设备",
              gmap["藏羚羊组"])
        check(gmap["羊组"]["actually_received"] is False
              and gmap["羊组"]["order_state"] == "已预约", "羊组卡片显示仅预约、未取得", gmap["羊组"])
        keys = {a["key"] for a in gmap["羊组"]["next_actions"]}
        check({"verify", "cancel"} <= keys, "羊组可继续手续=现场核验 或 确认预约未执行", keys)

        # 核销羊预约最终未执行
        _, cancel = c.post(
            f"/api/tracking_device/{did}/pickups/{sheep_order['id']}/cancel",
            {"reason": "羊群当日未到达接机点，预约最终未执行"})
        check(cancel.get("ok") and cancel["order"]["单据状态"] == "未执行",
              "羊组预约可确认最终未执行并核销", cancel.get("message"))
        _, detail2 = c.get(f"/api/tracking_device/{did}/detail")
        sheep_g = next(g for g in detail2["groups"] if g["group"] == "羊组")
        check(sheep_g["order_state"] == "未执行"
              and any(a["key"] == "rebook" for a in sheep_g["next_actions"]),
              "核销后羊组可继续的手续=重新预约接机", sheep_g)

        # 404 行为
        st, _ = c.get("/api/tracking_device/9999/detail")
        check(st == 404, "不存在设备详情返回 404", st)


# ── S3：统一动作接口别名 + values 透传（兼容通用 /actions 调用方） ──────────
def scenario_generic_aliases(tmp: Path) -> None:
    print("\n=== S3 通用动作别名：/api/tracking_device/{id}/actions 携带 values 办理核验/确认/交接/核销 ===")
    with server(tmp / "s3.sqlite3") as c:
        sheep_id = create_sheep(c)
        _, r = c.post("/api/tracking_device", {"values": {
            "设备编号": "GPS-YANG-020", "设备类型": "GPS卫星项圈", "佩戴对象": "藏羚羊#A099",
            "信号频率": "401.650MHz", "电池续航": "24个月", "部署日期": "2026-12-01",
            "负责人": "张凤龙", "备注说明": "别名动作验收设备"}})
        assert r.get("ok"), r
        did = r["entry"]["id"]

        _, po = c.post(f"/api/tracking_device/{did}/pickups", {
            "接领组别": "羊组", "species_id": sheep_id, "目标个体": "羊#YQ-020",
            "预约时间": "2026-12-02 08:00"})
        sheep_o = po["order"]
        _, po2 = c.post(f"/api/tracking_device/{did}/pickups", {
            "接领组别": "羊组", "species_id": sheep_id, "目标个体": "羊#YQ-022",
            "预约时间": "2026-12-03 08:00"})
        sheep_o2 = po2["order"]

        _, a1 = c.post(f"/api/tracking_device/{did}/actions", {
            "action": "现场核验",
            "values": {"order_id": sheep_o["id"], "核验凭据编号": "GEN-ALIAS-01", "核验人": "别名核验员"}})
        check(a1.get("ok") is True, "通用动作「现场核验」别名成功并透传 values", a1.get("message"))
        _, d1 = c.get(f"/api/tracking_device/{did}/detail")
        o1 = next(o for o in d1["pickup_orders"] if o["id"] == sheep_o["id"])
        check(o1["单据状态"] == "现场已核验" and o1["核验凭据编号"] == "GEN-ALIAS-01",
              "别名核验结果已持久化到接机单", o1)

        _, a2 = c.post(f"/api/tracking_device/{did}/actions", {
            "action": "确认接领", "values": {"order_id": sheep_o["id"]}})
        check(a2.get("ok") is True, "通用动作「确认接领」别名确认羊部署", a2.get("message"))
        _, d2 = c.get(f"/api/tracking_device/{did}/detail")
        check(d2["device"]["佩戴对象"] == "羊#YQ-020"
              and d2["active_deployment"]["物种名称"] == "羊",
              "别名确认后设备当前归属=羊", d2["device"].get("佩戴对象"))

        _, a3 = c.post(f"/api/tracking_device/{did}/actions", {
            "action": "实地交接",
            "values": {"species_id": 1, "wearing_object": "藏羚羊#A100",
                       "group": "藏羚羊组", "note": "通用别名办理跨物种实地交接"}})
        check(a3.get("ok") is True, "通用动作「实地交接」别名成功", a3.get("message"))
        _, d3 = c.get(f"/api/tracking_device/{did}/detail")
        states = [(x["部署编号"], x["物种名称"], x["状态"]) for x in d3["deployments"]]
        check(any(s[1] == "羊" and s[2] == "已交接" for s in states)
              and d3["active_deployment"]["物种名称"] == "藏羚羊"
              and d3["device"]["佩戴对象"] == "藏羚羊#A100",
              "别名交接保留旧羊部署(已交接)并新开藏羚羊活动部署", states)

        _, a4 = c.post(f"/api/tracking_device/{did}/actions", {
            "action": "确认预约未执行", "values": {"order_id": sheep_o2["id"], "reason": "别名核销"}})
        check(a4.get("ok") is True, "通用动作「确认预约未执行」别名核销第二张预约", a4.get("message"))
        _, d4 = c.get(f"/api/tracking_device/{did}/detail")
        o2 = next(o for o in d4["pickup_orders"] if o["id"] == sheep_o2["id"])
        check(o2["单据状态"] == "未执行", "第二张预约状态=未执行", o2["单据状态"])

        _, a5 = c.post(f"/api/tracking_device/{did}/actions", {"action": "不存在的动作"})
        check(a5.get("ok") is False and "不属于" in a5.get("message", ""),
              "未知动作仍被拒绝", a5.get("message"))


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="wf-verify-"))
    print(f"临时验收目录: {tmp}")
    try:
        scenario_regression(tmp)
        scenario_credential(tmp)
        scenario_appointment_only(tmp)
        scenario_generic_aliases(tmp)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        failures.append(f"场景异常: {e}")
    print("\n" + "=" * 70)
    print(f"通过 {passes} 项，失败 {len(failures)} 项")
    for f in failures:
        print(" -", f)
    print("=" * 70)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
