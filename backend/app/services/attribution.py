"""物种归属核对：只认本次实选的物种档案与精确名称，绝不把佩戴对象里的名称片段当归属。

根因背景：旧存档核对用 ``物种名 in 佩戴对象`` 做任意子串匹配，于是给物种「羊」
存档时，佩戴对象「藏羚羊#A034」因为包含「羊」字被误判成同物种活跃设备。

兼容规则（历史记录原样保留，不回写改写）：
  - 佩戴对象写成纯物种名：          ``藏羚羊``        → 精确命中物种档案「藏羚羊」
  - 佩戴对象写成物种名+个体编号：  ``藏羚羊#A034``  → 按编号分隔符取首段精确命中
  - 新部署必须带结构化选择：        ``物种档案ID``（或与档案完全一致的 ``物种名称``）
                                  外加实际佩戴个体/佩戴对象。
「羊」永远不会通过前缀/首段规则命中「藏羚羊」，反之亦然（按注册名精确核对）。
"""
from __future__ import annotations

import re
from typing import Any

from app.store import store

# 设备处于这些状态时才算“活跃在用”；待部署/已回收都不阻塞同物种存档。
ACTIVE_DEVICE_STATUSES: tuple[str, ...] = ("已部署", "信号正常")

# 接机核验单（挂在设备行 pickup_orders 数组上）的单据状态。
ORDER_APPOINTED = "已预约"          # 只有有效预约单，尚未现场核验
ORDER_VERIFIED = "现场已核验"        # 羊组等现场组已完成接机核验、留有完成凭据，但结果未同步工作台
ORDER_CONFIRMED = "已确认部署"       # 已在设备工作台确认接领并入台账
ORDER_HANDED_OVER = "已交接"         # 本轮接领随后被实地交接给另一组，旧单留痕
ORDER_NOT_EXECUTED = "未执行"        # 可确认预约最终未执行（取消/爽约核销）
ORDER_STATES: tuple[str, ...] = (
    ORDER_APPOINTED,
    ORDER_VERIFIED,
    ORDER_CONFIRMED,
    ORDER_HANDED_OVER,
    ORDER_NOT_EXECUTED,
)

# 设备部署台账（挂在设备行 deployments 数组上）的部署状态。
DEPLOY_ACTIVE = "活动"
DEPLOY_RECYCLED = "已回收"
DEPLOY_HANDED_OVER = "已交接"
DEPLOY_STATES: tuple[str, ...] = (DEPLOY_ACTIVE, DEPLOY_RECYCLED, DEPLOY_HANDED_OVER)

# 物种名与个体编号之间的常见分隔符。
_DELIMITER_RE = re.compile(r"[#＃\s（(【\[]+")
# 无分隔符连写时，物种名之后的剩余部分应像个体编号（字母/数字/编号符号）。
_CODE_TAIL_RE = re.compile(r"^[#＃\s\-_:：·A-Za-z0-9]")

KIND_LABELS = {
    "active_device": "同物种活跃设备",
    "active_deployment": "同物种活动部署",
    "field_verification": "现场已核验的在途挂接",
    "confirmed_pending_ledger": "已确认接领待入账",
}


def text(value: Any) -> str:
    return str(value or "").strip()


def parse_wearing_species(wearing_object: Any) -> str:
    """从旧版佩戴对象文本解析物种名首段。

    只在编号分隔符处切分取首段，不做任意子串包含：
    ``藏羚羊#A034`` → ``藏羚羊``；``羊#YQ-01`` → ``羊``；``藏羚羊`` → ``藏羚羊``。
    """
    raw = text(wearing_object)
    if not raw:
        return ""
    head = _DELIMITER_RE.split(raw, maxsplit=1)[0].strip()
    return head or raw


def resolve_species(device: dict[str, Any], species_rows: list[dict] | None = None) -> dict | None:
    """把一台设备或一条部署记录的归属精确核对到物种档案记录；核对不出返回 None。

    核对优先级：结构化物种档案ID → 精确物种名称 → 旧佩戴对象首段精确匹配 →
    注册名前缀+编号边界（兼容无 ``#`` 连写）→ 备注中显式声明的「归约物种:」。
    任何一步都不允许用名称片段做模糊包含。
    """
    rows = species_rows if species_rows is not None else store.rows("species_register")

    sid = device.get("物种档案ID") or device.get("species_id")
    if sid not in (None, ""):
        match = next((r for r in rows if str(r.get("id")) == str(sid)), None)
        if match is not None:
            return match

    explicit_name = text(device.get("物种名称"))
    if explicit_name:
        match = next((r for r in rows if text(r.get("物种名称")) == explicit_name), None)
        if match is not None:
            return match

    wearing = text(device.get("佩戴对象") or device.get("实际佩戴对象"))
    if wearing:
        by_name = {text(r.get("物种名称")): r for r in rows if text(r.get("物种名称"))}
        head = parse_wearing_species(wearing)
        if head in by_name:
            return by_name[head]
        # 兼容“物种名直接连编号”的旧文本，例如 ``藏羚羊A034``；要求前缀后紧跟编号字符。
        for name in sorted(by_name, key=len, reverse=True):
            if name and wearing.startswith(name):
                rest = wearing[len(name):]
                if rest == "" or _CODE_TAIL_RE.match(rest):
                    return by_name[name]

    note = text(device.get("备注说明"))
    for prefix in ("归约物种:", "归约物种："):
        if prefix in note:
            declared = note.split(prefix)[-1].split(";")[0].split("，")[0].strip()
            match = next((r for r in rows if text(r.get("物种名称")) == declared), None)
            if match is not None:
                return match
    return None


def order_species_match(order: dict[str, Any], species: dict[str, Any]) -> bool:
    """接机单与物种档案的归属核对：结构化ID或本次实选的精确物种名。"""
    sid = order.get("物种档案ID")
    if sid not in (None, "") and str(sid) == str(species.get("id")):
        return True
    return text(order.get("目标物种")) == text(species.get("物种名称"))


def deployment_species_match(deployment: dict[str, Any], species: dict[str, Any]) -> bool:
    sid = deployment.get("物种档案ID")
    if sid not in (None, "") and str(sid) == str(species.get("id")):
        return True
    name = text(deployment.get("物种名称"))
    if name and name == text(species.get("物种名称")):
        return True
    resolved = resolve_species(deployment)
    return resolved is not None and str(resolved.get("id")) == str(species.get("id"))


def _device_ref(device: dict[str, Any]) -> dict[str, Any]:
    return {
        "module": "tracking_device",
        "device_id": device.get("id"),
        "device_code": device.get("设备编号", ""),
        "device_status": device.get("status", ""),
        "wearing_object": device.get("佩戴对象", ""),
        "open_path": f"/tracking_device/{device.get('id')}",
    }


def species_blockers(
    species_entry: dict[str, Any],
    devices: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """返回阻止某物种存档的全部“同物种”活跃归属证据。

    只有以下证据构成阻塞（全部按物种档案精确核对）：
      1. active_device         设备当前归属就是该物种且设备状态活跃；
      2. active_deployment      设备部署台账中存在该物种的「活动」部署；
      3. field_verification     该物种的接机单已完成现场核验（有完成凭据）但结果
                                尚未同步工作台 —— 现场已确认实际挂接，存档不能当作
                                没有该物种的活跃设备；
      4. confirmed_pending_ledger 已在工作台确认接领但台账/当前归属尚未对齐的兜底证据。

    不阻塞的情形：仅「已预约」无核验凭据；预约单「未执行」；部署已回收/已交接；
    归属是名称相近但不同的物种（如「藏羚羊」之于「羊」）。
    """
    species_id = species_entry.get("id")
    species_name = text(species_entry.get("物种名称"))
    rows = devices if devices is not None else store.rows("tracking_device")
    blockers: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def add(kind: str, device: dict[str, Any], detail: dict[str, Any], reason: str) -> None:
        key = (
            kind,
            device.get("id"),
            detail.get("order_pk") or detail.get("order_no"),
            detail.get("deployment_no"),
        )
        if key in seen:
            return
        seen.add(key)
        blockers.append(
            {
                "kind": kind,
                "kind_label": KIND_LABELS.get(kind, kind),
                "reason": reason,
                **_device_ref(device),
                **detail,
            }
        )

    for device in rows:
        current = resolve_species(device)
        if (
            current is not None
            and str(current.get("id")) == str(species_id)
            and device.get("status") in ACTIVE_DEVICE_STATUSES
        ):
            add(
                "active_device",
                device,
                {},
                f"设备「{device.get('设备编号')}」当前正佩戴{species_name}个体"
                f"（{device.get('佩戴对象', '')}），状态为「{device.get('status')}」",
            )

        for dep in device.get("deployments") or []:
            if dep.get("状态") == DEPLOY_ACTIVE and deployment_species_match(dep, species_entry):
                add(
                    "active_deployment",
                    device,
                    {
                        "deployment_id": dep.get("id"),
                        "deployment_no": dep.get("部署编号", ""),
                        "wearing_object": dep.get("实际佩戴对象", ""),
                        "effective_range": _effective_range(dep),
                    },
                    f"设备「{device.get('设备编号')}」存在{species_name}的活动部署"
                    f"「{dep.get('部署编号', '')}」（{dep.get('实际佩戴对象', '')}）",
                )

        for order in device.get("pickup_orders") or []:
            if not order_species_match(order, species_entry):
                continue
            state = order.get("单据状态")
            order_no = order.get("接机单号", "")
            group = order.get("接领组别", "")
            if state == ORDER_VERIFIED:
                add(
                    "field_verification",
                    device,
                    {
                        "order_pk": order.get("id"),
                        "order_id": order_no,
                        "order_no": order_no,
                        "group": group,
                        "credential_no": order.get("核验凭据编号", ""),
                        "wearing_object": order.get("目标个体", ""),
                        "verified_at": order.get("现场核验时间", ""),
                    },
                    f"{group or '现场组'}持有效预约单「{order_no}」已完成现场接机核验"
                    f"（完成凭据：{order.get('核验凭据编号') or '现场签字留痕'}），"
                    f"现场确认设备已挂到{species_name}个体（{order.get('目标个体', '')}），"
                    f"确认结果尚未传回追踪设备工作台",
                )
            elif state == ORDER_CONFIRMED:
                linked_active = any(
                    dep.get("状态") == DEPLOY_ACTIVE
                    and (
                        dep.get("关联接机单号") == order_no
                        or dep.get("关联order_id") == order.get("id")
                    )
                    for dep in device.get("deployments") or []
                )
                if not linked_active and device.get("status") in ACTIVE_DEVICE_STATUSES:
                    cur = resolve_species(device)
                    if cur is None or str(cur.get("id")) != str(species_id):
                        add(
                            "confirmed_pending_ledger",
                            device,
                            {
                                "order_pk": order.get("id"),
                                "order_id": order_no,
                                "order_no": order_no,
                                "group": group,
                            },
                            f"接机单「{order_no}」已由{group or '现场组'}在设备工作台确认接领"
                            f"{species_name}，部署台账尚未对齐",
                        )
    return blockers


def _effective_range(dep: dict[str, Any]) -> str:
    start = text(dep.get("生效开始"))
    end = text(dep.get("生效结束"))
    if start and end:
        return f"{start} 至 {end}"
    if start:
        return f"{start} 至今"
    return "生效范围未登记"


def blocker_summary_message(species_name: str, blockers: list[dict[str, Any]]) -> str:
    """生成给管理员看的阻塞回执文案（结构化 blockers 同时随响应返回，供前端打开设备）。"""
    if not blockers:
        return ""
    head = blockers[0]
    return (
        f"物种「{species_name}」存档被拦截：核对到 {len(blockers)} 条同物种活跃归属证据"
        f"（首条：{head.get('kind_label')}，设备 {head.get('device_code')}）。"
        f"名称相近的其他物种设备（如藏羚羊设备）不会拦截{species_name}存档；"
        f"请从拦截回执打开实际拦住记录的设备，核对部署履历与接机单，处置完成后再重新提交存档。"
    )
