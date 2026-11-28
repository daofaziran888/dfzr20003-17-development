"""批量认领署名路由：批次创建、确认送达、档案认领、争议裁定、作者证明、重发与对账。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services import attribution

router = APIRouter(prefix="/api/attribution", tags=["批量认领署名"])


class BatchCreatePayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)


class ArtisanPayload(BaseModel):
    artisan: str | int | None = None
    action: str | None = None
    remark: str = ""


class CertificatePayload(BaseModel):
    purpose: str = "正式出具"


@router.get("/batches")
def list_batches() -> dict[str, Any]:
    """认领批次清单（含逐件明细）。"""
    rows = list(attribution._batches())
    return {"items": rows, "total": len(rows)}


@router.post("/batches")
def create_batch(payload: BatchCreatePayload) -> dict[str, Any]:
    """按拟署名作品清单创建认领批次。"""
    return attribution.create_batch(payload.values, payload.items)


@router.get("/batches/{batch_no}")
def get_batch(batch_no: str) -> dict[str, Any]:
    """批次详情：逐件认领状态。"""
    batch = attribution.find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    return {"ok": True, "entry": batch}


@router.post("/batches/{batch_no}/confirm")
def confirm_batch(batch_no: str) -> dict[str, Any]:
    """确认批次：生成署名确认单并交传承人档案。"""
    return attribution.confirm_batch(batch_no)


@router.post("/batches/{batch_no}/resend")
def resend_batch(batch_no: str) -> dict[str, Any]:
    """重发原批次：已确认作品保留原认领人和原签名时间。"""
    return attribution.resend_batch(batch_no)


@router.get("/batches/{batch_no}/reconcile")
def reconcile_batch(batch_no: str) -> dict[str, Any]:
    """逐件对账。"""
    return attribution.reconcile_batch(batch_no)


@router.post("/batches/{batch_no}/certificates/group")
def issue_group_certificate(batch_no: str, payload: CertificatePayload | None = None) -> dict[str, Any]:
    """出具成组作者证明。"""
    purpose = payload.purpose if payload else "正式出具"
    return attribution.issue_group_certificate(batch_no, purpose)


@router.post("/batches/{batch_no}/items/{reg_no}/certificate")
def issue_single_certificate(batch_no: str, reg_no: str, payload: CertificatePayload | None = None) -> dict[str, Any]:
    """出具单件作者证明（已核实单件可独立送展）。"""
    purpose = payload.purpose if payload else "送展"
    return attribution.issue_single_certificate(batch_no, reg_no, purpose)


@router.post("/batches/{batch_no}/items/{reg_no}/respond")
def respond_to_slip(batch_no: str, reg_no: str, payload: ArtisanPayload) -> dict[str, Any]:
    """传承人接受或退回本人负责的署名确认单。"""
    return attribution.respond_to_slip(batch_no, reg_no, payload.artisan, (payload.action or "").strip(), payload.remark)


@router.post("/batches/{batch_no}/items/{reg_no}/claim")
def claim_work(batch_no: str, reg_no: str, payload: ArtisanPayload) -> dict[str, Any]:
    """传承人按登记编号认领作品（冲突时进入争议）。"""
    return attribution.claim_work(batch_no, reg_no, payload.artisan, payload.remark)


@router.post("/batches/{batch_no}/items/{reg_no}/resolve")
def resolve_dispute(batch_no: str, reg_no: str, payload: ArtisanPayload) -> dict[str, Any]:
    """争议裁定：把作品裁给冲突方之一。"""
    return attribution.resolve_dispute(batch_no, reg_no, payload.artisan, payload.remark)


@router.get("/slips")
def artisan_slips(artisan: str) -> dict[str, Any]:
    """传承人档案视图：与本人相关的署名确认单。"""
    return attribution.artisan_slips(artisan)


@router.get("/certificates")
def list_certificates(batch_no: str | None = None) -> dict[str, Any]:
    """作者证明清单，可按批次过滤。"""
    return attribution.list_certificates(batch_no)
