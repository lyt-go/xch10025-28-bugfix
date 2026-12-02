"""追踪设备部署交接领域服务。

承载任务中的“接机预约单 → 现场核验凭据 → 工作台确认接领 → 实地交接”闭环，
并在设备行上保留两份独立子记录：

* ``pickup_orders``：本轮两张（或多张）接机/接领单，含组别、实选物种档案、
  目标个体、预约时间、现场完成凭据编号与单据状态；
* ``deployments``：每次真实部署一条台账，含独立「部署编号」「生效范围」
  「实际佩戴对象」「接领组别」与状态。设备从旧佩戴对象转给另一物种时只追加
  新部署并把旧部署置为「已交接/已回收」，绝不用新归属覆盖旧部署。

硬规则：
* 新部署必须核对本次实选的物种档案（物种档案ID或精确物种名）与实际个体；
* 已存档物种不能再把新部署确认成活动；
* 同一台设备不能同时向两个已核现场组确认活动部署 —— 冲突时返回结构化冲突回执，
  必须显式办理实地交接（handover）才能关闭旧部署、开新部署。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.attribution import (
    DEPLOY_ACTIVE,
    DEPLOY_HANDED_OVER,
    DEPLOY_RECYCLED,
    ORDER_APPOINTED,
    ORDER_CONFIRMED,
    ORDER_HANDED_OVER,
    ORDER_NOT_EXECUTED,
    ORDER_VERIFIED,
    resolve_species,
    text,
)
from app.store import store

MODULE = "tracking_device"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _ok(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": True, "message": message, **extra}


def _fail(message: str, code: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "message": message, "code": code, **extra}


class DeploymentService:
    MODULE = MODULE

    # ── 查询 ──────────────────────────────────────────────────────────────
    def _get(self, device_id: int) -> dict[str, Any] | None:
        return store.find(MODULE, device_id)

    def detail(self, device_id: int) -> dict[str, Any] | None:
        device = self._get(device_id)
        if device is None:
            return None
        orders = list(device.get("pickup_orders") or [])
        deployments = list(device.get("deployments") or [])
        species_rows = store.rows("species_register")
        return {
            "device": device,
            "deployments": deployments,
            "pickup_orders": orders,
            "groups": self._group_views(device, orders, deployments, species_rows),
            "active_deployment": next(
                (d for d in deployments if d.get("状态") == DEPLOY_ACTIVE), None
            ),
        }

    def _group_views(
        self,
        device: dict[str, Any],
        orders: list[dict[str, Any]],
        deployments: list[dict[str, Any]],
        species_rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """按接领组别汇总：这一轮谁真正拿到设备、凭据状态、还能办哪些手续。"""
        groups: dict[str, dict[str, Any]] = {}

        def slot(group: str) -> dict[str, Any]:
            key = group or "未分组"
            if key not in groups:
                groups[key] = {
                    "group": key,
                    "species_name": "",
                    "order_no": "",
                    "order_state": "",
                    "credential_no": "",
                    "verified": False,
                    "actually_received": False,
                    "current_deployment_no": "",
                    "wearing_object": "",
                    "next_actions": [],
                }
            return groups[key]

        active_dep = next((d for d in deployments if d.get("状态") == DEPLOY_ACTIVE), None)

        for order in orders:
            g = slot(text(order.get("接领组别")))
            g["species_name"] = text(order.get("目标物种"))
            g["order_no"] = text(order.get("接机单号"))
            g["order_state"] = text(order.get("单据状态"))
            g["credential_no"] = text(order.get("核验凭据编号"))
            g["verified"] = order.get("单据状态") in (ORDER_VERIFIED, ORDER_CONFIRMED, ORDER_HANDED_OVER)
            linked_dep = next(
                (
                    d for d in deployments
                    if d.get("关联order_id") == order.get("id")
                    or d.get("关联接机单号") == order.get("接机单号")
                ),
                None,
            )
            if active_dep is not None and linked_dep is not None and linked_dep["id"] == active_dep["id"]:
                g["actually_received"] = True
                g["current_deployment_no"] = active_dep.get("部署编号", "")
                g["wearing_object"] = active_dep.get("实际佩戴对象", "")
            self._append_procedures(g, order, device, linked_dep, active_dep)

        # 台账里有部署但接机单缺失（历史部署）时，也按组别补一张回查卡。
        for dep in deployments:
            group = text(dep.get("接领组别"))
            if not group or any(text(o.get("接领组别")) == group for o in orders):
                continue
            g = slot(group)
            g["species_name"] = text(dep.get("物种名称"))
            g["current_deployment_no"] = text(dep.get("部署编号"))
            g["wearing_object"] = text(dep.get("实际佩戴对象"))
            if dep.get("状态") == DEPLOY_ACTIVE:
                g["actually_received"] = True
            g["next_actions"] = [
                {"key": "view_history", "label": "回查该组历史部署记录"},
            ]

        return list(groups.values())

    @staticmethod
    def _append_procedures(
        g: dict[str, Any],
        order: dict[str, Any],
        device: dict[str, Any],
        linked_dep: dict[str, Any] | None,
        active_dep: dict[str, Any] | None,
    ) -> None:
        state = order.get("单据状态")
        actions: list[dict[str, str]] = []
        if state == ORDER_APPOINTED:
            actions = [
                {"key": "verify", "label": "登记现场完成凭据（现场核验）"},
                {"key": "cancel", "label": "确认预约最终未执行"},
            ]
        elif state == ORDER_VERIFIED:
            other_active = bool(
                active_dep is not None
                and not (linked_dep is not None and linked_dep["id"] == active_dep["id"])
            )
            actions.append(
                {"key": "confirm", "label": "同步现场确认到工作台并确认部署"}
            )
            if other_active:
                actions.append(
                    {"key": "handover", "label": "办理实地交接（关闭旧部署、新开本次部署）"}
                )
        elif state == ORDER_CONFIRMED:
            if linked_dep is not None and linked_dep.get("状态") == DEPLOY_ACTIVE:
                actions = [
                    {"key": "mark_normal", "label": "标记设备信号正常"},
                    {"key": "recycle", "label": "办理设备回收（结束本次部署）"},
                    {"key": "handover", "label": "办理实地交接转给其他组/物种"},
                ]
            else:
                actions = [{"key": "view_history", "label": "查看本次部署台账"}]
        elif state == ORDER_HANDED_OVER:
            actions = [
                {"key": "view_history", "label": "回查被接替的部署与交接记录"},
                {"key": "rebook", "label": "为该组登记新的接机预约"},
            ]
        elif state == ORDER_NOT_EXECUTED:
            actions = [{"key": "rebook", "label": "重新登记有效接机预约"}]
        g["next_actions"] = actions

    # ── 接机单 ──────────────────────────────────────────────────────────────
    def create_pickup(self, device_id: int, values: dict[str, Any]) -> dict[str, Any]:
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")
            species = self._selected_species(values)
            if species is None:
                return _fail(
                    "请核对本次实选的物种档案：需提供 species_id（物种档案ID）或与物种登记"
                    "完全一致的「目标物种」名称",
                    code="SPECIES_REQUIRED",
                )
            orders = device.setdefault("pickup_orders", [])
            order_pk = max((int(o.get("id", 0)) for o in orders), default=0) + 1
            seq = len(orders) + 1
            device_code = text(device.get("设备编号"))
            order_no = text(values.get("接机单号")) or f"JJ-{int(device_id):03d}-{seq:02d}"
            if any(text(o.get("接机单号")) == order_no for o in orders):
                return _fail(f"接机单号「{order_no}」已存在", code="ORDER_DUPLICATE")
            target_individual = text(values.get("目标个体") or values.get("individual"))
            order = {
                "id": order_pk,
                "接机单号": order_no,
                "设备编号": device_code,
                "接领组别": text(values.get("接领组别") or values.get("group")) or "未分组",
                "目标物种": text(species.get("物种名称")),
                "物种档案ID": species.get("id"),
                "目标个体": target_individual,
                "预约时间": text(values.get("预约时间") or values.get("appointment_time")),
                "预约人": text(values.get("预约人") or values.get("contact")),
                "单据状态": ORDER_APPOINTED,
                "现场核验时间": "",
                "核验凭据编号": "",
                "核验人": "",
                "核验说明": "",
                "确认时间": "",
                "交接时间": "",
                "备注说明": text(values.get("备注说明") or values.get("remark")),
                "创建时间": now_str(),
            }
            orders.append(order)
            return _ok(
                f"接机预约单「{order_no}」已登记：{order['接领组别']}预约接领"
                f"{order['目标物种']}（{target_individual or '个体待现场确认'}）",
                order=order,
                entry=device,
            )

    def verify_pickup(
        self, device_id: int, order_pk: int, values: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        values = values or {}
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")
            order = self._find_order(device, order_pk)
            if order is None:
                return _fail(f"接机单 {order_pk} 不存在", code="ORDER_NOT_FOUND")
            if order.get("单据状态") != ORDER_APPOINTED:
                return _fail(
                    f"接机单「{order.get('接机单号')}」当前状态为「{order.get('单据状态')}」，"
                    f"不能重复登记现场核验",
                    code="ORDER_STATE_INVALID",
                    order=order,
                )
            credential = text(values.get("核验凭据编号") or values.get("credential_no"))
            if not credential:
                credential = (
                    f"XC-{int(device_id):03d}-{int(order.get('id', 0)):02d}-"
                    f"{datetime.now().strftime('%Y%m%d')}"
                )
            order["单据状态"] = ORDER_VERIFIED
            order["核验凭据编号"] = credential
            order["核验人"] = text(values.get("核验人") or values.get("verifier"))
            order["核验说明"] = text(values.get("核验说明") or values.get("evidence"))
            order["现场核验时间"] = text(values.get("核验时间")) or now_str()
            if values.get("目标个体") or values.get("individual"):
                order["目标个体"] = text(values.get("目标个体") or values.get("individual"))
            return _ok(
                f"接机单「{order['接机单号']}」已登记现场完成凭据 {credential}："
                f"{order['接领组别']}现场确认挂接{order['目标物种']}个体"
                f"（{order.get('目标个体', '')}）；确认结果尚未同步追踪设备工作台",
                order=order,
                entry=device,
            )

    def cancel_pickup(
        self, device_id: int, order_pk: int, values: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        values = values or {}
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")
            order = self._find_order(device, order_pk)
            if order is None:
                return _fail(f"接机单 {order_pk} 不存在", code="ORDER_NOT_FOUND")
            if order.get("单据状态") != ORDER_APPOINTED:
                return _fail(
                    f"接机单「{order.get('接机单号')}」已进入「{order.get('单据状态')}」环节，"
                    f"不能按“预约最终未执行”核销",
                    code="ORDER_STATE_INVALID",
                    order=order,
                )
            reason = text(values.get("reason") or values.get("备注说明")) or "现场确认预约未执行"
            order["单据状态"] = ORDER_NOT_EXECUTED
            order["交接时间"] = now_str()
            order["备注说明"] = (
                f"{text(order.get('备注说明'))}；预约核销：{reason}（{now_str()}）".strip("；")
            )
            return _ok(
                f"接机单「{order['接机单号']}」已确认预约最终未执行并核销；"
                f"该预约不再构成{order['目标物种']}的活跃设备归属",
                order=order,
                entry=device,
            )

    # ── 部署台账 ───────────────────────────────────────────────────────────
    def record_deployment(self, device_id: int, values: dict[str, Any]) -> dict[str, Any]:
        """补录一条部署台账（默认历史部署，不改动设备当前佩戴对象）。

        用于“原属某物种、已回收”的旧部署留痕；若显式 ``activate=true`` 则走激活逻辑。
        """
        if bool(values.get("activate")):
            return self.confirm_deployment(device_id, values)
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")
            species = self._selected_species(values)
            if species is None:
                return _fail(
                    "无法核对部署物种：需提供 species_id 或与物种登记完全一致的物种名称",
                    code="SPECIES_REQUIRED",
                )
            state = text(values.get("状态")) or DEPLOY_RECYCLED
            if state not in ("活动", DEPLOY_RECYCLED, DEPLOY_HANDED_OVER):
                state = DEPLOY_RECYCLED
            dep = self._build_deployment(device, species, values, order=None, state=state)
            device.setdefault("deployments", []).append(dep)
            return _ok(
                f"已补录部署「{dep['部署编号']}」：{dep['物种名称']} / {dep['实际佩戴对象']}"
                f"（生效范围 {dep['生效开始'] or '—'}~{dep['生效结束'] or '—'}，状态 {state}），"
                f"设备当前归属保持不变",
                deployment=dep,
                entry=device,
            )

    def confirm_deployment(self, device_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """把一次已核实的接领确认为活动部署（设备工作台确认/现场凭据同步入账）。"""
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")

            order = None
            order_pk = payload.get("order_id") or payload.get("order_pk")
            if order_pk not in (None, ""):
                order = self._find_order(device, int(order_pk))
                if order is None:
                    return _fail(f"接机单 {order_pk} 不存在", code="ORDER_NOT_FOUND")
                if order.get("单据状态") == ORDER_NOT_EXECUTED:
                    return _fail(
                        f"接机单「{order.get('接机单号')}」已确认预约未执行，不能确认部署",
                        code="ORDER_NOT_EXECUTED",
                        order=order,
                    )

            species = self._selected_species(payload)
            if species is None and order is not None:
                species = self._species_by_id(order.get("物种档案ID")) or self._species_by_name(
                    order.get("目标物种")
                )
            if species is None:
                return _fail(
                    "新部署须核对本次实选的物种档案和个体：请选择物种档案（species_id）"
                    "并填写实际佩戴对象/个体编号",
                    code="SPECIES_REQUIRED",
                )
            if species.get("status") == "已存档":
                return _fail(
                    f"物种「{species.get('物种名称')}」档案已存档，不允许把该物种的新部署"
                    f"确认成活动设备；请先恢复物种档案或改用其他物种",
                    code="SPECIES_ARCHIVED",
                    species=species,
                )

            deployments = device.setdefault("deployments", [])
            current = next((d for d in deployments if d.get("状态") == DEPLOY_ACTIVE), None)
            same_order_current = (
                current is not None
                and order is not None
                and (current.get("关联order_id") == order.get("id")
                     or current.get("关联接机单号") == order.get("接机单号"))
            )
            if current is not None and not same_order_current and not bool(payload.get("handover")):
                # 硬规则：同一设备不能向两个已核现场组同时确认部署。
                conflict_order = self._order_for_deployment(device, current)
                return _fail(
                    f"设备「{device.get('设备编号')}」已有{current.get('接领组别','另一组')}"
                    f"的活动部署「{current.get('部署编号')}」（{current.get('物种名称')}"
                    f"/{current.get('实际佩戴对象')}），不能同时向两个已核现场组确认部署；"
                    f"如设备已实地转交本组，请显式办理实地交接（handover），系统将保留两次部署记录",
                    code="DEPLOYMENT_CONFLICT",
                    conflict={
                        "current_deployment": current,
                        "current_order": conflict_order,
                        "requested_order": order,
                        "device_id": device_id,
                        "open_path": f"/tracking_device/{device_id}",
                    },
                    blockers=[
                        {
                            "kind": "deployment_conflict",
                            "kind_label": "活动部署冲突",
                            "reason": f"设备当前活动部署属于{current.get('接领组别','另一组')}",
                            "module": MODULE,
                            "device_id": device_id,
                            "device_code": device.get("设备编号", ""),
                            "device_status": device.get("status", ""),
                            "open_path": f"/tracking_device/{device_id}",
                        }
                    ],
                )

            closed = None
            if current is not None and not same_order_current:
                closed = self._close_deployment(current, payload)
                old_order = self._order_for_deployment(device, current)
                if old_order is not None and old_order.get("单据状态") == ORDER_CONFIRMED:
                    old_order["单据状态"] = ORDER_HANDED_OVER
                    old_order["交接时间"] = now_str()

            dep = self._build_deployment(device, species, payload, order=order, state=DEPLOY_ACTIVE)
            deployments.append(dep)

            # 设备当前归属只反映最新一次部署；旧部署仍完整保留在台账中。
            device["佩戴对象"] = dep["实际佩戴对象"]
            device["物种档案ID"] = species.get("id")
            device["物种名称"] = species.get("物种名称")
            device["个体编号"] = dep.get("个体编号", "")
            device["status"] = "已部署"
            device["pending"] = True
            device["abnormal"] = False
            if not text(device.get("部署日期")):
                device["部署日期"] = dep["生效开始"]

            if order is not None:
                order["单据状态"] = ORDER_CONFIRMED
                order["确认时间"] = now_str()
                if not order.get("核验凭据编号") and dep.get("凭据编号"):
                    order["核验凭据编号"] = dep["凭据编号"]

            message = (
                f"设备「{device.get('设备编号')}」已确认部署「{dep['部署编号']}」："
                f"{dep['接领组别']}实际佩戴 {dep['物种名称']}个体 {dep['实际佩戴对象']}"
                f"（生效范围 {dep['生效开始'] or '—'} 起）"
            )
            if closed is not None:
                message += (
                    f"；原活动部署「{closed.get('部署编号')}」已按实地交接置为「已交接」"
                    f"并保留其编号、生效范围与佩戴对象"
                )
            return _ok(
                message,
                deployment=dep,
                closed_deployment=closed,
                order=order,
                entry=device,
            )

    def handover(self, device_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        """实地交接：关闭当前活动部署，为转入物种/组别新开一条独立部署。"""
        payload = dict(payload or {})
        payload["handover"] = True
        if not text(payload.get("note") or payload.get("handover_note")):
            payload["note"] = "现场办理实地交接，旧部署结束并保留留痕"
        result = self.confirm_deployment(device_id, payload)
        if result.get("ok"):
            result["message"] = result["message"].replace("已确认部署", "已完成实地交接并确认新部署")
            result["code"] = "HANDOVER_DONE"
        return result

    def recycle_deployment(self, device_id: int, deployment_no: str | None = None) -> dict[str, Any]:
        """结束活动部署（设备回收时由通用动作联动调用，也可单独调用）。"""
        with store.edit(MODULE):
            device = self._get(device_id)
            if device is None:
                return _fail(f"设备 {device_id} 不存在", code="DEVICE_NOT_FOUND")
            deployments = device.setdefault("deployments", [])
            targets = [
                d for d in deployments
                if d.get("状态") == DEPLOY_ACTIVE
                and (not deployment_no or d.get("部署编号") == deployment_no)
            ]
            if not targets:
                return _ok("设备没有需要结束的活动部署", entry=device)
            for dep in targets:
                self._close_deployment(dep, {"effective_end": today_str(), "note": "设备回收"})
            return _ok(
                f"已结束 {len(targets)} 条活动部署并保留台账",
                deployments=targets,
                entry=device,
            )

    # ── 内部工具 ──────────────────────────────────────────────────────────
    def _selected_species(self, values: dict[str, Any]) -> dict[str, Any] | None:
        sid = values.get("species_id") or values.get("物种档案ID")
        if sid not in (None, ""):
            row = self._species_by_id(sid)
            if row is not None:
                return row
        name = text(values.get("species") or values.get("物种名称") or values.get("目标物种"))
        if name:
            return self._species_by_name(name)
        # 兜底：从佩戴对象文本精确解析（兼容旧写法），但新流程要求显式选择，
        # 只有在显式给出佩戴对象且能精确核对时才放行。
        probe = {
            "佩戴对象": values.get("wearing_object") or values.get("佩戴对象") or values.get("目标个体"),
            "备注说明": values.get("备注说明"),
        }
        resolved = resolve_species(probe)
        return resolved

    @staticmethod
    def _species_by_id(sid: Any) -> dict[str, Any] | None:
        return next(
            (r for r in store.rows("species_register") if str(r.get("id")) == str(sid)),
            None,
        )

    @staticmethod
    def _species_by_name(name: Any) -> dict[str, Any] | None:
        name = text(name)
        return next(
            (r for r in store.rows("species_register") if text(r.get("物种名称")) == name),
            None,
        )

    @staticmethod
    def _find_order(device: dict[str, Any], order_pk: int) -> dict[str, Any] | None:
        return next(
            (o for o in device.get("pickup_orders") or [] if int(o.get("id", -1)) == int(order_pk)),
            None,
        )

    @staticmethod
    def _order_for_deployment(device: dict[str, Any], dep: dict[str, Any]) -> dict[str, Any] | None:
        return next(
            (
                o for o in device.get("pickup_orders") or []
                if o.get("id") == dep.get("关联order_id")
                or o.get("接机单号") == dep.get("关联接机单号")
            ),
            None,
        )

    @staticmethod
    def _close_deployment(dep: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        dep["状态"] = DEPLOY_HANDED_OVER if payload.get("handover") else DEPLOY_RECYCLED
        dep["生效结束"] = text(payload.get("effective_end") or payload.get("生效结束")) or today_str()
        if payload.get("note") or payload.get("handover_note"):
            dep["交接说明"] = text(payload.get("note") or payload.get("handover_note"))
        dep["结束时间"] = now_str()
        return dep

    def _build_deployment(
        self,
        device: dict[str, Any],
        species: dict[str, Any],
        payload: dict[str, Any],
        order: dict[str, Any] | None,
        state: str,
    ) -> dict[str, Any]:
        deployments = device.setdefault("deployments", [])
        dep_pk = max((int(d.get("id", 0)) for d in deployments), default=0) + 1
        device_code = text(device.get("设备编号"))
        dep_no = text(payload.get("deployment_no") or payload.get("部署编号")) or (
            f"DEP-{device_code}-D{dep_pk}"
        )
        individual_raw = text(
            payload.get("individual")
            or payload.get("个体编号")
            or (order.get("目标个体") if order else "")
        )
        wearing = text(
            payload.get("wearing_object")
            or payload.get("实际佩戴对象")
            or (order.get("目标个体") if order else "")
            or individual_raw
            or species.get("物种名称")
        )
        # 个体编号取“物种名#编号”里的裸编号；实际佩戴对象保留完整写法留痕。
        individual = individual_raw
        if individual and ("#" in individual or "＃" in individual):
            individual = re.split(r"[#＃]", individual, maxsplit=1)[-1].strip()
        # 若给的是裸个体编号且没有显式佩戴对象，则补成“物种名#编号”的完整实际佩戴对象。
        if wearing and "#" not in wearing and "＃" not in wearing and wearing == individual_raw \
                and individual_raw and not text(payload.get("wearing_object")):
            wearing = f"{species.get('物种名称')}#{individual_raw}"
        start = (
            text(payload.get("effective_start") or payload.get("生效开始"))
            or (text(order.get("现场核验时间"))[:10] if order and order.get("现场核验时间") else "")
            or text(device.get("部署日期"))
            or today_str()
        )
        end = text(payload.get("effective_end") or payload.get("生效结束"))
        group = text(payload.get("group") or payload.get("接领组别")) or (
            text(order.get("接领组别")) if order else ""
        )
        credential = text(
            payload.get("credential_no")
            or payload.get("核验凭据编号")
            or (order.get("核验凭据编号") if order else "")
        )
        source = text(payload.get("source") or payload.get("来源"))
        if not source:
            if order is not None and order.get("单据状态") == ORDER_VERIFIED:
                source = "现场完成凭据同步"
            elif order is not None:
                source = "设备工作台确认接领"
            else:
                source = "部署台账补录"
        return {
            "id": dep_pk,
            "部署编号": dep_no,
            "设备编号": device_code,
            "物种档案ID": species.get("id"),
            "物种名称": text(species.get("物种名称")),
            "个体编号": individual,
            "实际佩戴对象": wearing,
            "接领组别": group or "未分组",
            "来源": source,
            "关联order_id": order.get("id") if order else payload.get("order_id"),
            "关联接机单号": order.get("接机单号", "") if order else text(payload.get("order_no")),
            "凭据编号": credential,
            "生效开始": start,
            "生效结束": end,
            "状态": state,
            "经办人": text(payload.get("operator") or payload.get("经办人"))
            or (text(order.get("核验人")) if order else ""),
            "交接说明": text(payload.get("note") or payload.get("备注说明")),
            "记录时间": now_str(),
        }


deployment_service = DeploymentService()
