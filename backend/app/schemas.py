"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    # 拦截回执的结构化证据（如存档被哪台同物种设备/在途核验单拦住），
    # 前端据此渲染可点击的“打开实际拦住它的设备”。
    blockers: list[dict[str, Any]] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 个别动作需要附带本次核对数据（如新部署实选物种档案/个体），
    # 通用动作默认不使用；部署交接走专用路由。
    values: dict[str, Any] = Field(default_factory=dict)
