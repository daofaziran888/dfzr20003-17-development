"""批量认领署名领域服务：工作室交接时按拟署名作品清单批量确认署名。

业务流程：
1. 工作室按拟署名作品清单创建认领批次，同批重名作品一律按登记编号区分，
   任何认领、接受、退回、办证都只认登记编号，不按作品名称替换另一件；
2. 批次确认后生成署名确认单，按拟署名送达传承人档案；
3. 传承人在个人档案接受或退回本人负责的作品，接受后生成确认回执；
4. 他人对同一登记编号登记认领时作品进入争议，争议未确认前不能取得
   可用于正式出具的作者证明；
5. 确认回执可出具成组作者证明，也可为已核实单件出具单件证明独立送展；
6. 重发同一批次时已确认作品保留原认领人和原签名时间，争议原样保留；
7. 逐件对账核对批次内每件作品的认领、回执与证明状态。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


class AttributionClaimService(BaseModuleService):
    """认领批次的通用资源服务：列表、详情由通用路由分派，流程动作走专用接口。"""

    MODULE = "attribution_claim"
    ENTITY = "认领批次"
    OPERATION_TERM = "创建认领批次"
    LIST_FIELDS = ["批次号", "交接工作室", "拟署名作品数", "已确认件数", "争议件数", "登记编号", "负责人", "备注说明"]
    REQUIRED_FIELDS = ["批次号", "交接工作室"]
    STATUS_ORDER = ["草稿", "待认领", "认领中", "已完成"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []


# ── 基础读取 ──────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _batches() -> list[dict[str, Any]]:
    return store.rows("attribution_claim")


def _certificates() -> list[dict[str, Any]]:
    return store.rows("attribution_certificate")


def find_batch(batch_no: str) -> dict[str, Any] | None:
    for row in _batches():
        if str(row.get("批次号", "")) == str(batch_no):
            return row
    return None


def _find_work_by_reg(reg_no: str) -> dict[str, Any] | None:
    """作品一律按登记编号定位，绝不按名称匹配（重名作品保护）。"""
    for row in store.rows("creation_work"):
        if str(row.get("登记编号", "")) == str(reg_no):
            return row
    return None


def _find_artisan(ref: Any) -> dict[str, Any] | None:
    """传承人按档案 id 或姓名定位。"""
    if ref is None or str(ref).strip() == "":
        return None
    text = str(ref).strip()
    for row in store.rows("artisan"):
        if text.isdigit() and int(row.get("id", 0)) == int(text):
            return row
        if str(row.get("姓名", "")) == text:
            return row
    return None


def _find_item(batch: dict[str, Any], reg_no: str) -> dict[str, Any] | None:
    for item in batch.get("items") or []:
        if str(item.get("登记编号", "")) == str(reg_no):
            return item
    return None


def _refresh_batch(batch: dict[str, Any]) -> None:
    """根据明细重算批次状态、确认/争议件数和异常标记。"""
    items = batch.get("items") or []
    claimed = sum(1 for item in items if item.get("状态") == "已认领")
    disputed = sum(1 for item in items if item.get("状态") == "争议中")
    batch["已确认件数"] = claimed
    batch["争议件数"] = disputed
    batch["abnormal"] = disputed > 0
    if batch.get("status") == "草稿":
        batch["pending"] = True
        return
    if items and claimed == len(items):
        batch["status"] = "已完成"
        batch["pending"] = False
    elif claimed or any(item.get("状态") in ("已退回", "争议中") for item in items):
        batch["status"] = "认领中"
        batch["pending"] = True
    else:
        batch["status"] = "待认领"
        batch["pending"] = True


# ── 批次创建与确认送达 ─────────────────────────────────────────

def _next_batch_no() -> str:
    year = datetime.now().year
    seq = sum(1 for row in _batches() if str(row.get("批次号", "")).startswith(f"BATCH-{year}")) + 1
    return f"BATCH-{year}-{seq:03d}"


def _next_batch_reg() -> str:
    seq = max((int(row.get("id", 0)) for row in _batches()), default=0) + 1
    return f"ATTR-{seq:04d}"


def create_batch(values: dict[str, Any], items: list[dict[str, Any]]) -> dict[str, Any]:
    """按拟署名作品清单创建认领批次（草稿，尚未送达）。"""
    workshop = str(values.get("交接工作室", "") or "").strip()
    if not workshop:
        return {"ok": False, "message": "缺少必填字段：交接工作室"}
    if not items:
        return {"ok": False, "message": "拟署名作品清单不能为空"}

    batch_no = str(values.get("批次号") or "").strip() or _next_batch_no()
    if find_batch(batch_no) is not None:
        return {"ok": False, "message": f"批次号 {batch_no} 已存在，交接补送请使用重发原批次"}

    errors: list[str] = []
    seen: set[str] = set()
    claim_items: list[dict[str, Any]] = []
    name_groups: dict[str, list[str]] = {}
    for index, raw in enumerate(items, 1):
        reg_no = str(raw.get("登记编号", "") or "").strip()
        artisan_ref = raw.get("拟署名")
        if not reg_no:
            errors.append(f"第{index}行缺少登记编号")
            continue
        if reg_no in seen:
            errors.append(f"登记编号 {reg_no} 在清单中重复，同一批次只能登记一次")
            continue
        seen.add(reg_no)
        work = _find_work_by_reg(reg_no)
        if work is None:
            errors.append(f"登记编号 {reg_no} 未在作品创作中登记")
            continue
        artisan = _find_artisan(artisan_ref)
        if artisan is None:
            errors.append(f"第{index}行拟署名「{artisan_ref}」未在传承人档案中登记")
            continue
        claim_items.append({
            "登记编号": reg_no,
            "作品ID": work.get("id"),
            "作品名称": work.get("作品名称", ""),
            "拟署名": artisan.get("姓名", ""),
            "拟署名ID": artisan.get("id"),
            "确认单号": "",
            "状态": "待送达",
            "认领人": "",
            "认领人ID": None,
            "签名时间": "",
            "回执号": "",
            "回执历史": [],
            "证书号": "",
            "争议": None,
            "认领记录": [],
        })
        name_groups.setdefault(str(work.get("作品名称", "")), []).append(reg_no)
    if errors:
        return {"ok": False, "message": "；".join(errors)}

    batch = {
        "id": max((int(row.get("id", 0)) for row in _batches()), default=0) + 1,
        "status": "草稿",
        "pending": True,
        "abnormal": False,
        "批次号": batch_no,
        "交接工作室": workshop,
        "拟署名作品数": len(claim_items),
        "已确认件数": 0,
        "争议件数": 0,
        "登记编号": _next_batch_reg(),
        "负责人": str(values.get("负责人", "") or ""),
        "备注说明": str(values.get("备注说明", "") or ""),
        "items": claim_items,
        "发送次数": 0,
        "创建时间": _now(),
        "最近发送时间": "",
    }
    _batches().append(batch)

    message = f"认领批次 {batch_no} 已创建，共 {len(claim_items)} 件拟署名作品"
    duplicates = {name: regs for name, regs in name_groups.items() if len(regs) > 1}
    if duplicates:
        detail = "；".join(f"「{name}」按登记编号 {'、'.join(regs)} 分别署名" for name, regs in duplicates.items())
        message += f"；同批重名作品已按登记编号区分：{detail}"
    return {"ok": True, "message": message, "entry": batch}


def confirm_batch(batch_no: str) -> dict[str, Any]:
    """确认批次：生成署名确认单并送达各传承人档案。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    if batch.get("status") != "草稿":
        return {"ok": False, "message": f"批次 {batch_no} 已送达（发送 {batch.get('发送次数', 0)} 次），补送请使用重发原批次"}
    items = batch.get("items") or []
    if not items:
        return {"ok": False, "message": "批次没有拟署名明细，不能确认送达"}
    for item in items:
        item["确认单号"] = f"QD-{batch_no}-{item['登记编号']}"
        item["状态"] = "待认领"
    batch["status"] = "待认领"
    batch["发送次数"] = 1
    batch["最近发送时间"] = _now()
    _refresh_batch(batch)
    return {"ok": True, "message": f"批次 {batch_no} 已确认，{len(items)} 张署名确认单已交传承人档案认领", "entry": batch}


# ── 传承人档案：确认单接受/退回、认领异议 ───────────────────────

def artisan_slips(artisan_ref: Any) -> dict[str, Any]:
    """传承人档案视图：列出与本人相关的署名确认单（拟署名、已认领或争议涉及）。"""
    artisan = _find_artisan(artisan_ref)
    if artisan is None:
        return {"ok": False, "message": f"传承人「{artisan_ref}」未在档案中登记"}
    slips: list[dict[str, Any]] = []
    for batch in _batches():
        for item in batch.get("items") or []:
            involved = (
                item.get("拟署名ID") == artisan.get("id")
                or item.get("认领人ID") == artisan.get("id")
                or any(record.get("认领人ID") == artisan.get("id") for record in item.get("认领记录", []))
            )
            if not involved:
                continue
            slips.append({
                "批次号": batch.get("批次号"),
                "确认单号": item.get("确认单号"),
                "登记编号": item.get("登记编号"),
                "作品名称": item.get("作品名称"),
                "拟署名": item.get("拟署名"),
                "状态": item.get("状态"),
                "认领人": item.get("认领人") or "—",
                "签名时间": item.get("签名时间") or "—",
                "回执号": item.get("回执号") or "—",
                "证书号": item.get("证书号") or "—",
                "争议": (item.get("争议") or {}).get("状态", "—"),
            })
    return {"ok": True, "artisan": {"id": artisan.get("id"), "姓名": artisan.get("姓名", "")}, "slips": slips}


def _issue_receipt(batch: dict[str, Any], item: dict[str, Any], artisan: dict[str, Any], sign_time: str, manner: str, remark: str = "") -> str:
    """签发确认回执并写入认领记录，回执号按件递增保证唯一。"""
    history = item.setdefault("回执历史", [])
    seq = len(history) + 1
    receipt_no = f"HZ-{batch['批次号']}-{item['登记编号']}" + (f"-R{seq}" if seq > 1 else "")
    history.append(receipt_no)
    item["回执号"] = receipt_no
    item["认领记录"].append({
        "认领人": artisan.get("姓名", ""),
        "认领人ID": artisan.get("id"),
        "时间": sign_time,
        "方式": manner,
        "说明": remark,
        "回执号": receipt_no,
    })
    return receipt_no


def respond_to_slip(batch_no: str, reg_no: str, artisan_ref: Any, action: str, remark: str = "") -> dict[str, Any]:
    """传承人接受或退回本人负责的署名确认单。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    item = _find_item(batch, reg_no)
    if item is None:
        return {"ok": False, "message": f"批次 {batch_no} 中没有登记编号 {reg_no} 的作品"}
    artisan = _find_artisan(artisan_ref)
    if artisan is None:
        return {"ok": False, "message": f"传承人「{artisan_ref}」未在档案中登记"}
    if item.get("拟署名ID") != artisan.get("id"):
        return {"ok": False, "message": f"确认单 {item.get('确认单号') or reg_no} 拟署名为 {item.get('拟署名')}，{artisan.get('姓名')} 可对本人负责的作品应答；认为署名有误请登记认领异议"}
    if item.get("状态") != "待认领":
        return {"ok": False, "message": f"作品 {reg_no} 当前状态为 {item.get('状态')}，不能{action}"}

    if action == "接受":
        item["状态"] = "已认领"
        item["认领人"] = artisan.get("姓名", "")
        item["认领人ID"] = artisan.get("id")
        item["签名时间"] = _now()
        receipt_no = _issue_receipt(batch, item, artisan, item["签名时间"], "确认单接受", remark)
        _refresh_batch(batch)
        return {"ok": True, "message": f"{artisan.get('姓名')} 已接受 {reg_no}（{item.get('作品名称')}）署名，确认回执 {receipt_no} 可用于出具作者证明", "entry": item, "batch": batch}
    if action == "退回":
        item["状态"] = "已退回"
        item["认领记录"].append({
            "认领人": artisan.get("姓名", ""),
            "认领人ID": artisan.get("id"),
            "时间": _now(),
            "方式": "确认单退回",
            "说明": remark,
            "回执号": "",
        })
        _refresh_batch(batch)
        return {"ok": True, "message": f"{artisan.get('姓名')} 已退回 {reg_no} 的署名确认单，重发批次后可再次应答", "entry": item, "batch": batch}
    return {"ok": False, "message": f"不支持的动作：{action}（应为 接受 或 退回）"}


def _mark_dispute(item: dict[str, Any], artisan: dict[str, Any], remark: str) -> None:
    """把作品置入争议：保留原有认领痕迹，记录全部冲突方。"""
    parties: list[dict[str, Any]] = []
    if item.get("认领人ID"):
        parties.append({"认领人": item.get("认领人"), "认领人ID": item.get("认领人ID")})
    elif item.get("拟署名ID"):
        parties.append({"认领人": item.get("拟署名"), "认领人ID": item.get("拟署名ID")})
    if not any(party.get("认领人ID") == artisan.get("id") for party in parties):
        parties.append({"认领人": artisan.get("姓名", ""), "认领人ID": artisan.get("id")})
    item["认领记录"].append({
        "认领人": artisan.get("姓名", ""),
        "认领人ID": artisan.get("id"),
        "时间": _now(),
        "方式": "档案认领",
        "说明": remark,
        "回执号": "",
    })
    item["争议"] = {
        "冲突方": parties,
        "说明": remark or "署名认领冲突",
        "状态": "未解决",
        "登记时间": _now(),
        "解决说明": "",
        "解决时间": "",
    }
    item["状态"] = "争议中"


def _freeze_certificates(batch: dict[str, Any], item: dict[str, Any]) -> None:
    """作品进入争议后，含该作品的作者证明一律冻结，不得用于正式出具。"""
    for cert in _certificates():
        if cert.get("批次号") != batch.get("批次号") or cert.get("状态") != "有效":
            continue
        if item.get("登记编号") in (cert.get("作品登记编号") or []):
            cert["状态"] = "冻结"
            cert["冻结原因"] = f"作品 {item.get('登记编号')} 署名争议未决"


def claim_work(batch_no: str, reg_no: str, artisan_ref: Any, remark: str = "") -> dict[str, Any]:
    """传承人按登记编号认领作品；与他人冲突时作品进入争议。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    item = _find_item(batch, reg_no)
    if item is None:
        return {"ok": False, "message": f"批次 {batch_no} 中没有登记编号 {reg_no} 的作品；重名作品必须按登记编号认领"}
    artisan = _find_artisan(artisan_ref)
    if artisan is None:
        return {"ok": False, "message": f"传承人「{artisan_ref}」未在档案中登记"}

    status = item.get("状态")
    if status == "待送达":
        return {"ok": False, "message": f"批次 {batch_no} 尚未确认送达，不能认领"}
    if status == "已退回":
        return {"ok": False, "message": f"作品 {reg_no} 的确认单已退回，请重发批次后再认领"}
    if status == "已认领":
        if item.get("认领人ID") == artisan.get("id"):
            return {"ok": True, "message": f"作品 {reg_no} 已由 {artisan.get('姓名')} 认领，回执 {item.get('回执号')} 与签名时间 {item.get('签名时间')} 保持不变", "entry": item, "batch": batch}
        _mark_dispute(item, artisan, remark)
        _freeze_certificates(batch, item)
        _refresh_batch(batch)
        return {"ok": True, "message": f"{artisan.get('姓名')} 对 {reg_no} 的认领与原认领人 {item.get('认领人')} 冲突，作品进入争议，未确认前不能取得可用于正式出具的作者证明", "entry": item, "batch": batch}
    if status == "待认领":
        if item.get("拟署名ID") == artisan.get("id"):
            return respond_to_slip(batch_no, reg_no, artisan_ref, "接受", remark)
        _mark_dispute(item, artisan, remark)
        _refresh_batch(batch)
        return {"ok": True, "message": f"{artisan.get('姓名')} 的认领与拟署名 {item.get('拟署名')} 冲突，作品进入争议，未确认前不能取得可用于正式出具的作者证明", "entry": item, "batch": batch}
    if status == "争议中":
        dispute = item.get("争议") or {}
        parties = dispute.get("冲突方", [])
        if not any(party.get("认领人ID") == artisan.get("id") for party in parties):
            parties.append({"认领人": artisan.get("姓名", ""), "认领人ID": artisan.get("id")})
            item["认领记录"].append({
                "认领人": artisan.get("姓名", ""),
                "认领人ID": artisan.get("id"),
                "时间": _now(),
                "方式": "档案认领",
                "说明": remark,
                "回执号": "",
            })
        return {"ok": True, "message": f"作品 {reg_no} 已处于争议中，{artisan.get('姓名')} 的认领已并入争议记录，待裁定", "entry": item, "batch": batch}
    return {"ok": False, "message": f"作品 {reg_no} 状态异常：{status}"}


def resolve_dispute(batch_no: str, reg_no: str, artisan_ref: Any, remark: str = "") -> dict[str, Any]:
    """争议裁定：把作品裁给冲突方之一，保留其最早认领时间作为签名时间。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    item = _find_item(batch, reg_no)
    if item is None:
        return {"ok": False, "message": f"批次 {batch_no} 中没有登记编号 {reg_no} 的作品"}
    if item.get("状态") != "争议中":
        return {"ok": False, "message": f"作品 {reg_no} 当前状态为 {item.get('状态')}，没有待裁定的争议"}
    artisan = _find_artisan(artisan_ref)
    if artisan is None:
        return {"ok": False, "message": f"传承人「{artisan_ref}」未在档案中登记"}
    dispute = item.get("争议") or {}
    parties = dispute.get("冲突方", [])
    if not any(party.get("认领人ID") == artisan.get("id") for party in parties):
        names = "、".join(str(party.get("认领人")) for party in parties)
        return {"ok": False, "message": f"只能裁定给争议冲突方（{names}）之一"}

    previous_id = item.get("认领人ID")
    claim_times = [record.get("时间") for record in item.get("认领记录", []) if record.get("认领人ID") == artisan.get("id") and record.get("时间")]
    sign_time = min(claim_times) if claim_times else _now()

    item["认领人"] = artisan.get("姓名", "")
    item["认领人ID"] = artisan.get("id")
    item["签名时间"] = sign_time
    if previous_id == artisan.get("id") and item.get("回执号"):
        receipt_no = item["回执号"]
    else:
        receipt_no = _issue_receipt(batch, item, artisan, sign_time, "争议裁定", remark)
    item["状态"] = "已认领"
    dispute["状态"] = "已解决"
    dispute["解决说明"] = remark or f"裁定归 {artisan.get('姓名')}"
    dispute["解决时间"] = _now()
    item["争议"] = dispute

    for cert in _certificates():
        if cert.get("批次号") != batch.get("批次号"):
            continue
        if reg_no not in (cert.get("作品登记编号") or []):
            continue
        if cert.get("状态") == "冻结":
            if previous_id == artisan.get("id"):
                cert["状态"] = "有效"
                cert.pop("冻结原因", None)
            else:
                cert["状态"] = "作废"
                cert["作废原因"] = "争议裁定变更署名，需按新署名重新出具"
    _refresh_batch(batch)
    return {"ok": True, "message": f"作品 {reg_no} 争议已裁定归 {artisan.get('姓名')}，签名时间 {sign_time}，回执 {receipt_no} 可用于出具作者证明", "entry": item, "batch": batch}


# ── 作者证明：成组出具与单件送展 ────────────────────────────────

def _next_certificate_no(batch_no: str) -> str:
    seq = sum(1 for cert in _certificates() if cert.get("批次号") == batch_no) + 1
    return f"ZS-{batch_no}-{seq:03d}"


def _exclude_reason(item: dict[str, Any]) -> str:
    return {
        "争议中": "署名争议未决",
        "待认领": "尚未认领",
        "已退回": "确认单已退回",
        "待送达": "批次未送达",
    }.get(str(item.get("状态")), "未确认")


def issue_group_certificate(batch_no: str, purpose: str = "正式出具") -> dict[str, Any]:
    """出具成组作者证明：只覆盖已确认作品，争议/未确认作品列明原因不含入。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    items = batch.get("items") or []
    confirmed = [item for item in items if item.get("状态") == "已认领" and item.get("回执号")]
    if not confirmed:
        return {"ok": False, "message": "批次内没有已确认的作品，不能出具成组作者证明"}
    excluded = [
        {"登记编号": item.get("登记编号"), "作品名称": item.get("作品名称"), "原因": _exclude_reason(item)}
        for item in items if item not in confirmed
    ]
    cert = {
        "id": max((int(cert.get("id", 0)) for cert in _certificates()), default=0) + 1,
        "证书号": _next_certificate_no(batch_no),
        "类型": "成组",
        "批次号": batch_no,
        "作品登记编号": [item.get("登记编号") for item in confirmed],
        "明细": [
            {"登记编号": item.get("登记编号"), "作品名称": item.get("作品名称"), "作者": item.get("认领人"), "签名时间": item.get("签名时间"), "回执号": item.get("回执号")}
            for item in confirmed
        ],
        "未含作品": excluded,
        "用途": purpose,
        "状态": "有效",
        "出具时间": _now(),
    }
    _certificates().append(cert)
    message = f"成组作者证明 {cert['证书号']} 已出具，覆盖 {len(confirmed)}/{len(items)} 件作品"
    if excluded:
        message += "；未含：" + "、".join(f"{entry['登记编号']}（{entry['原因']}）" for entry in excluded)
    return {"ok": True, "message": message, "certificate": cert}


def issue_single_certificate(batch_no: str, reg_no: str, purpose: str = "送展") -> dict[str, Any]:
    """出具单件作者证明：已核实单件可独立送展；争议未确认不出证。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    item = _find_item(batch, reg_no)
    if item is None:
        return {"ok": False, "message": f"批次 {batch_no} 中没有登记编号 {reg_no} 的作品"}
    if item.get("状态") == "争议中":
        return {"ok": False, "message": f"作品 {reg_no} 署名争议未确认，不能取得可用于正式出具的作者证明"}
    if item.get("状态") != "已认领" or not item.get("回执号"):
        return {"ok": False, "message": f"作品 {reg_no} 尚未完成认领确认（当前 {item.get('状态')}），不能出具作者证明"}
    cert = {
        "id": max((int(cert.get("id", 0)) for cert in _certificates()), default=0) + 1,
        "证书号": _next_certificate_no(batch_no),
        "类型": "单件",
        "批次号": batch_no,
        "作品登记编号": [item.get("登记编号")],
        "明细": [
            {"登记编号": item.get("登记编号"), "作品名称": item.get("作品名称"), "作者": item.get("认领人"), "签名时间": item.get("签名时间"), "回执号": item.get("回执号")}
        ],
        "未含作品": [],
        "用途": purpose,
        "状态": "有效",
        "出具时间": _now(),
    }
    _certificates().append(cert)
    item["证书号"] = cert["证书号"]
    return {"ok": True, "message": f"单件作者证明 {cert['证书号']} 已出具，{reg_no}（{item.get('作品名称')}）可独立送展", "certificate": cert}


# ── 重发与逐件对账 ─────────────────────────────────────────────

def resend_batch(batch_no: str) -> dict[str, Any]:
    """重发原批次：已确认作品保留原认领人和原签名时间，争议原样保留。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    if not batch.get("发送次数"):
        return {"ok": False, "message": f"批次 {batch_no} 尚未确认送达，请先确认批次"}
    kept: list[str] = []
    redelivered: list[str] = []
    disputed: list[str] = []
    for item in batch.get("items") or []:
        if item.get("状态") == "已认领":
            # 保留原认领人、原签名时间、回执与证书，不重复签收
            kept.append(str(item.get("登记编号")))
        elif item.get("状态") == "争议中":
            # 争议未决，原样保留等待裁定
            disputed.append(str(item.get("登记编号")))
        else:
            item["状态"] = "待认领"
            redelivered.append(str(item.get("登记编号")))
    batch["发送次数"] = int(batch.get("发送次数", 0)) + 1
    batch["最近发送时间"] = _now()
    _refresh_batch(batch)
    parts = [f"批次 {batch_no} 第 {batch['发送次数']} 次送达"]
    if kept:
        parts.append(f"保留已确认 {len(kept)} 件（原认领人与签名时间不变）：{'、'.join(kept)}")
    if redelivered:
        parts.append(f"重新送达 {len(redelivered)} 件：{'、'.join(redelivered)}")
    if disputed:
        parts.append(f"争议保留 {len(disputed)} 件：{'、'.join(disputed)}")
    return {"ok": True, "message": "；".join(parts), "entry": batch, "保留": kept, "重发": redelivered, "争议保留": disputed}


def reconcile_batch(batch_no: str) -> dict[str, Any]:
    """逐件对账：核对每件作品的拟署名、认领人、回执与作者证明。"""
    batch = find_batch(batch_no)
    if batch is None:
        return {"ok": False, "message": f"认领批次 {batch_no} 不存在"}
    items = batch.get("items") or []
    lines: list[dict[str, Any]] = []
    for item in items:
        dispute = item.get("争议") or {}
        claimant = item.get("认领人") or ""
        lines.append({
            "登记编号": item.get("登记编号"),
            "作品名称": item.get("作品名称"),
            "拟署名": item.get("拟署名"),
            "认领人": claimant or "—",
            "状态": item.get("状态"),
            "签名时间": item.get("签名时间") or "—",
            "回执号": item.get("回执号") or "—",
            "证书号": item.get("证书号") or "—",
            "争议": dispute.get("状态", "—"),
            "署名变更": "是" if claimant and claimant != item.get("拟署名") else "否",
        })
    certs = [cert for cert in _certificates() if cert.get("批次号") == batch_no]
    summary = {
        "作品数": len(items),
        "已认领": sum(1 for item in items if item.get("状态") == "已认领"),
        "待认领": sum(1 for item in items if item.get("状态") == "待认领"),
        "已退回": sum(1 for item in items if item.get("状态") == "已退回"),
        "争议中": sum(1 for item in items if item.get("状态") == "争议中"),
        "成组证明": [cert.get("证书号") for cert in certs if cert.get("类型") == "成组"],
        "单件证明": [cert.get("证书号") for cert in certs if cert.get("类型") == "单件"],
    }
    outstanding = [f"{item.get('登记编号')}（{item.get('状态')}）" for item in items if item.get("状态") != "已认领"]
    if outstanding:
        result = "批次未对平，待处理：" + "、".join(outstanding)
    else:
        result = f"批次对账齐：{len(items)} 件作品全部确认署名，作者证明可正式出具"
    return {
        "ok": True,
        "批次号": batch_no,
        "发送次数": batch.get("发送次数", 0),
        "明细": lines,
        "汇总": summary,
        "对账结果": result,
        "证书": certs,
    }


def list_certificates(batch_no: str | None = None) -> dict[str, Any]:
    """列出作者证明，可按批次过滤。"""
    certs = _certificates()
    if batch_no:
        certs = [cert for cert in certs if cert.get("批次号") == batch_no]
    return {"ok": True, "items": certs, "total": len(certs)}
