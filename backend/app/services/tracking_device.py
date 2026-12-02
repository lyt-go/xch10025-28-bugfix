"""追踪设备领域服务：设备必须绑定已登记物种，部署后向位置记录提供数据，是L1链和L4链的关键节点。

归属核对不再使用佩戴对象里的名称片段：
* 历史记录的「物种名」或「物种名#个体编号」两种佩戴对象原样保留，由
  app.services.attribution 精确解析到物种档案；
* 新部署/新登记须核对本次实选的物种档案与个体（物种档案ID/精确物种名）；
* 部署履历（deployments）与接机单（pickup_orders）挂在设备行上，
  实地交接只追加新部署，不覆盖旧部署（见 app.services.deployment）。
"""
from __future__ import annotations

from typing import Any

from app.services.attribution import (
    DEPLOY_ACTIVE,
    resolve_species,
)
from app.services.base import BaseModuleService, current_action_payload
from app.services.deployment import deployment_service, today_str
from app.store import store


class TrackingDeviceService(BaseModuleService):
    MODULE = "tracking_device"
    ENTITY = "设备档案"
    LIST_FIELDS = [
        "设备编号", "设备类型", "佩戴对象", "物种档案ID", "物种名称", "个体编号",
        "信号频率", "电池续航", "部署日期", "负责人", "备注说明",
    ]
    REQUIRED_FIELDS = ["设备编号", "设备类型", "佩戴对象"]
    STATUS_ORDER = ["待部署", "已部署", "信号正常", "已回收"]
    ACTION_RULES = {"确认部署": "已部署", "标记正常": "信号正常", "回收设备": "已回收"}
    NEGATIVE_ACTIONS = []

    # 部署交接闭环的动作别名：除专用子资源路由外，也允许走统一动作接口
    # （POST /api/tracking_device/{id}/actions，values 里带 order_id 等核对数据）。
    WORKFLOW_ALIASES = {
        "现场核验": "verify",
        "接机核验": "verify",
        "现场接机核验": "verify",
        "登记现场核验": "verify",
        "登记现场完成凭据": "verify",
        "确认接领": "confirm",
        "同步现场确认": "confirm",
        "实地交接": "handover",
        "办理实地交接": "handover",
        "交接设备": "handover",
        "确认预约未执行": "cancel",
        "核销预约": "cancel",
        "预约最终未执行": "cancel",
    }

    # 佩戴对象的跨模块归属改由 attribution.resolve_species 精确核对
    # （兼容“物种名#个体编号”复合文本），不再要求整段文本等于物种名称。
    CROSS_VALIDATE = {}

    def _run_workflow_alias(self, entry: dict[str, Any], action: str):
        """把部署交接类动作名分派到 DeploymentService（复用当前写事务）。"""
        kind = self.WORKFLOW_ALIASES.get(action)
        if kind is None:
            return None
        payload = current_action_payload()
        device_id = int(entry["id"])
        order_pk = payload.get("order_id") or payload.get("order_pk")
        orders = entry.get("pickup_orders") or []

        def latest_order(state: str, group: str = "") -> dict[str, Any] | None:
            candidates = [
                o for o in orders
                if o.get("单据状态") == state
                and (not group or str(o.get("接领组别", "")) == str(group))
            ]
            return candidates[-1] if candidates else None

        if kind == "verify":
            if order_pk in (None, ""):
                group = str(payload.get("group") or payload.get("接领组别") or "")
                order = latest_order("已预约", group)
                if order is None:
                    return None, "现场核验需要 order_id，且该设备没有可核验的「已预约」接机单", {}
                order_pk = order["id"]
            result = deployment_service.verify_pickup(device_id, int(order_pk), payload)
        elif kind == "cancel":
            if order_pk in (None, ""):
                group = str(payload.get("group") or payload.get("接领组别") or "")
                order = latest_order("已预约", group)
                if order is None:
                    return None, "核销预约需要 order_id，且该设备没有「已预约」接机单", {}
                order_pk = order["id"]
            result = deployment_service.cancel_pickup(device_id, int(order_pk), payload)
        elif kind == "handover":
            result = deployment_service.handover(device_id, payload)
        else:  # confirm
            result = deployment_service.confirm_deployment(device_id, payload)

        context = {"data": result, "blockers": result.get("blockers", []) or []}
        if result.get("ok"):
            return entry, result.get("message", "操作成功"), context
        return None, result.get("message", "操作失败"), context

    def _run_action(self, entry_id: int, action: str):
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在", {}

        alias_result = self._run_workflow_alias(entry, action)
        if alias_result is not None:
            return alias_result

        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围", {}

        dev_code = str(entry.get("设备编号", ""))

        if action == "确认部署":
            if not entry.get("部署日期"):
                return None, "请先填写部署日期再确认部署", {}
            # 精确核对本次归属的物种档案（结构化选择优先，旧文本按首段精确解析）。
            species = resolve_species(entry)
            if species is None:
                return None, (
                    f"设备{dev_code}的佩戴对象「{entry.get('佩戴对象', '')}」无法核对到物种登记档案，"
                    f"请选择本次实选的物种档案和个体后再确认部署"
                ), {}
            if species.get("status") == "已存档":
                return None, f"物种「{species.get('物种名称')}」已存档，不允许部署新设备/确认新部署", {}

            # 与部署台账对齐：没有活动部署时直接在当前事务的设备行上补开一条
            # 独立编号的部署记录，保证从通用工作台确认的部署也能在设备详情履历回查。
            deployments = entry.setdefault("deployments", [])
            if not any(d.get("状态") == DEPLOY_ACTIVE for d in deployments):
                dep = deployment_service._build_deployment(
                    entry,
                    species,
                    {
                        "individual": entry.get("个体编号", ""),
                        "wearing_object": entry.get("佩戴对象", ""),
                        "group": entry.get("负责人", ""),
                        "effective_start": entry.get("部署日期", ""),
                        "source": "设备工作台确认部署",
                        "note": "通用工作台「确认部署」动作入账",
                    },
                    order=None,
                    state=DEPLOY_ACTIVE,
                )
                deployments.append(dep)
                entry["物种档案ID"] = species.get("id")
                entry["物种名称"] = species.get("物种名称", "")
                entry["个体编号"] = dep.get("个体编号", "")

        if action == "标记正常":
            # 验证有位置数据
            loc_rows = store.rows("location_record")
            has_data = any(r for r in loc_rows if str(r.get("设备编号", "")) == dev_code)
            if not has_data:
                return None, f"设备{dev_code}尚未收到任何位置数据，请确认数据回传后再标记正常", {}

        if action == "回收设备":
            # 检查是否存在未处理的异常位置记录
            loc_rows = store.rows("location_record")
            abnormal = [r for r in loc_rows
                        if str(r.get("设备编号", "")) == dev_code and r.get("status") == "异常数据"]
            if abnormal:
                return None, f"设备{dev_code}仍有{len(abnormal)}条异常位置记录未处理，请先处理异常数据", {}
            # 联动结束台账中的活动部署（在当前事务的设备行上直接留痕，
            # 保留部署编号、生效范围与实际佩戴对象，不删除历史）。
            for dep in entry.setdefault("deployments", []):
                if dep.get("状态") == DEPLOY_ACTIVE:
                    deployment_service._close_deployment(
                        dep,
                        {"effective_end": today_str(), "note": "设备回收（通用回收动作联动）"},
                    )

        entry["status"] = target
        entry["pending"] = target not in ("信号正常", "已回收")
        entry["abnormal"] = target == "已回收" and entry.get("电池续航", "") == "已耗尽"
        return entry, f"{self.ENTITY}已{action}", {}

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [f for f in self.REQUIRED_FIELDS if not str(values.get(f, "")).strip()]
        if missing:
            return None, missing

        dev_code = str(values.get("设备编号", "")).strip()
        existing = store.rows(self.MODULE)
        dup = [r for r in existing if str(r.get("设备编号", "")) == dev_code]
        if dup:
            return None, [f"设备编号「{dev_code}」已存在(记录ID:{dup[0]['id']})"]

        # 新登记设备同样要精确核对物种归属：支持结构化物种档案ID/物种名称，
        # 也兼容旧表单直接填写“物种名”或“物种名#个体编号”。
        probe = dict(values)
        resolved = resolve_species(probe)
        if resolved is None:
            return None, [
                "佩戴对象无法核对到物种档案：请在物种登记中建立对应物种，"
                "或按“物种名#个体编号”填写（物种名须与档案完全一致，不能只写名称片段）"
            ]

        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field, "") for field in self.LIST_FIELDS})
        # 落定结构化归属，后续新部署以此为准（本次实选的物种档案）。
        entry["物种档案ID"] = values.get("物种档案ID") or resolved.get("id")
        entry["物种名称"] = values.get("物种名称") or resolved.get("物种名称", "")
        entry.setdefault("deployments", [])
        entry.setdefault("pickup_orders", [])
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []
