"""追踪设备部署交接接口：设备详情（部署履历+接机单+两组核对）与交接操作。

路径全部挂在 ``/api/tracking_device/{device_id}/...`` 子资源下，
与通用资源路由 ``/api/{module}/{entry_id}/actions`` 不冲突（段数/末段不同）。
业务失败统一返回 200 + ``{ok: false, message, code, ...}``，与全站动作回执约定一致。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from app.services.deployment import deployment_service

router = APIRouter(prefix="/api/tracking_device", tags=["部署交接"])


@router.get("/{device_id}/detail")
def device_detail(device_id: int) -> dict[str, Any]:
    bundle = deployment_service.detail(device_id)
    if bundle is None:
        raise HTTPException(status_code=404, detail=f"设备档案 {device_id} 不存在")
    return bundle


@router.post("/{device_id}/pickups")
def create_pickup(device_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return deployment_service.create_pickup(device_id, payload)


@router.post("/{device_id}/pickups/{order_id}/verify")
def verify_pickup(
    device_id: int, order_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    return deployment_service.verify_pickup(device_id, order_id, payload)


@router.post("/{device_id}/pickups/{order_id}/cancel")
def cancel_pickup(
    device_id: int, order_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    return deployment_service.cancel_pickup(device_id, order_id, payload)


@router.post("/{device_id}/deployments")
def record_deployment(
    device_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    return deployment_service.record_deployment(device_id, payload)


@router.post("/{device_id}/deployments/confirm")
def confirm_deployment(
    device_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    return deployment_service.confirm_deployment(device_id, payload)


@router.post("/{device_id}/handover")
def handover_device(
    device_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    return deployment_service.handover(device_id, payload)


@router.post("/{device_id}/deployments/recycle")
def recycle_deployment(
    device_id: int, payload: dict[str, Any] = Body(default_factory=dict)
) -> dict[str, Any]:
    deployment_no = payload.get("deployment_no") if isinstance(payload, dict) else None
    return deployment_service.recycle_deployment(device_id, deployment_no)
