"""LINE LIFF REST APIs (`/api/liff/*`) for YANDOW AI (ญาณดาว)."""

from __future__ import annotations

import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from yandow.api.deps import AppContainer, get_container, require_line_user_id
from yandow.db import ChatMessage, CreditLedger, Report, session_scope
from yandow.db.repository import (
    DomainError,
    MAX_PROFILES_PER_USER,
    NoActiveReceivingAccountError,
    ProfileLimitExceededError,
    can_claim_free_hook,
    create_profile,
    delete_profile,
    delete_profile_chat_history,
    get_effective_credit_status,
    get_or_create_user,
    list_profiles,
    mark_free_hook_used,
    record_pdpa_consent,
    switch_active_profile,
)
from yandow.engine import (
    BirthProfileInput,
    build_full_reading_context,
    load_thai_provinces,
)
from yandow.payment import (
    TOPUP_PACKAGES,
    create_topup_order,
    process_slip_submission,
    save_promptpay_qr_png,
)
from yandow.renderer import export_free_hook_card_png

router = APIRouter(prefix="/api/liff", tags=["LINE LIFF"])


class CreateProfileRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)
    birth_date: datetime.date
    birth_time: Optional[str] = None  # "HH:MM"
    birth_time_known: bool = True
    gender: Optional[str] = None
    birth_province: str = "กรุงเทพมหานคร"
    pdpa_consent: bool = True
    display_name: Optional[str] = None


class CreateTopupOrderRequest(BaseModel):
    package_code: str


@router.get("/config")
def get_liff_config(container: AppContainer = Depends(get_container)):
    provinces = sorted(load_thai_provinces().keys())
    packages = [
        {
            "code": p.code,
            "name_th": p.name_th,
            "amount_thb": p.amount_thb,
            "credits": p.credits,
            "bonus_label": p.bonus_label,
        }
        for p in TOPUP_PACKAGES.values()
    ]
    return {
        "brand": "ญาณดาว (YANDOW AI)",
        "tagline": "ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต",
        "liff_id": container.liff_id,
        "max_profiles": MAX_PROFILES_PER_USER,
        "provinces": provinces,
        "packages": packages,
    }


@router.get("/me")
def get_me(
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        credit_status = get_effective_credit_status(s, user.id)
        profiles = list_profiles(s, user.id)

        return {
            "user_id": user.id,
            "line_user_id": user.line_user_id,
            "display_name": user.display_name,
            "active_profile_id": user.active_profile_id,
            "free_hook_used": user.free_hook_used,
            "pdpa_consent_at": user.pdpa_consent_at.isoformat() if user.pdpa_consent_at else None,
            "credits": credit_status,
            "profiles": [
                {
                    "id": p.id,
                    "label": p.label,
                    "is_primary": p.is_primary,
                    "gender": p.gender,
                    "birth_date": p.birth_date.isoformat(),
                    "birth_time": p.birth_time.strftime("%H:%M") if p.birth_time else None,
                    "birth_time_known": p.birth_time_known,
                    "birth_province": p.birth_province,
                    "lunar_display_th": p.natal_chart_json["astrological_date_resolution"]["lunar_display_th"],
                    "seven_code": p.natal_chart_json["seven_numbers"]["code_display"],
                    "lagna_sign": (
                        p.natal_chart_json["thai_zodiac"]["lagna"]["sign_th"]
                        if p.natal_chart_json["thai_zodiac"]["lagna_available"]
                        else None
                    ),
                    "has_free_card": (container.assets_dir / "cards" / f"{p.id}.png").exists(),
                    "free_card_url": (
                        f"{container.public_base_url.rstrip('/')}/assets/cards/{p.id}.png"
                        if (container.assets_dir / "cards" / f"{p.id}.png").exists()
                        else None
                    ),
                }
                for p in profiles
            ],
        }


@router.post("/profiles")
def api_create_profile(
    body: CreateProfileRequest,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    if not body.pdpa_consent:
        raise HTTPException(
            status_code=400,
            detail="กรุณายอมรับนโยบายความเป็นส่วนตัว (PDPA) ก่อนบันทึกข้อมูลดวงชะตาครับ",
        )

    b_time: Optional[datetime.time] = None
    if body.birth_time_known and body.birth_time:
        try:
            hh, mm = [int(x) for x in body.birth_time.strip().split(":")[:2]]
            b_time = datetime.time(hh, mm)
        except ValueError:
            raise HTTPException(status_code=400, detail="รูปแบบเวลาเกิดไม่ถูกต้อง (ใช้ HH:MM)")

    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id, display_name=body.display_name)
        record_pdpa_consent(s, user.id)
        try:
            profile = create_profile(
                s,
                user.id,
                BirthProfileInput(
                    label=body.label,
                    birth_date=body.birth_date,
                    birth_time=b_time,
                    birth_time_known=bool(body.birth_time_known and b_time is not None),
                    gender=body.gender,
                    birth_province=body.birth_province,
                ),
                set_as_active=True,
            )
        except ProfileLimitExceededError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        free_card_url = None
        claimed_free_hook = False
        if can_claim_free_hook(s, user.id, profile.id):
            full_ctx = build_full_reading_context(profile.natal_chart_json)
            card_rel = f"cards/{profile.id}.png"
            export_free_hook_card_png(full_ctx, container.assets_dir / card_rel)
            mark_free_hook_used(s, user.id)
            claimed_free_hook = True
            free_card_url = f"{container.public_base_url.rstrip('/')}/assets/{card_rel}"

        return {
            "profile_id": profile.id,
            "label": profile.label,
            "is_primary": profile.is_primary,
            "claimed_free_hook": claimed_free_hook,
            "free_card_url": free_card_url,
            "lunar_display_th": profile.natal_chart_json["astrological_date_resolution"]["lunar_display_th"],
            "seven_code": profile.natal_chart_json["seven_numbers"]["code_display"],
        }


@router.post("/profiles/{profile_id}/activate")
def api_activate_profile(
    profile_id: str,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        try:
            p = switch_active_profile(s, user.id, profile_id)
        except DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"active_profile_id": p.id, "label": p.label}


@router.delete("/profiles/{profile_id}/history")
def api_delete_profile_history(
    profile_id: str,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    """PDPA right: erase chat history & context memory for a specific profile."""
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        try:
            deleted = delete_profile_chat_history(s, user.id, profile_id)
        except DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"deleted_messages": deleted}


@router.delete("/profiles/{profile_id}")
def api_delete_profile(
    profile_id: str,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    """PDPA right: permanently delete a profile and all linked readings."""
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        try:
            delete_profile(s, user.id, profile_id)
        except DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"deleted": True}


@router.post("/topup/orders")
def api_create_topup_order(
    body: CreateTopupOrderRequest,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        try:
            order = create_topup_order(s, user.id, body.package_code)
        except NoActiveReceivingAccountError as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        qr_rel = f"qr/{order.id}.png"
        save_promptpay_qr_png(order.promptpay_payload, container.assets_dir / qr_rel)
        qr_url = f"{container.public_base_url.rstrip('/')}/assets/{qr_rel}"
        snap = order.receiver_snapshot_json

        return {
            "order_id": order.id,
            "package_code": order.package_code,
            "amount_thb": order.amount_thb,
            "credits_to_grant": order.credits_to_grant,
            "receiver_name_th": snap["account_name_th"],
            "receiver_bank": snap["bank_code"],
            "qr_image_url": qr_url,
            "expires_at": order.expires_at.isoformat(),
        }


@router.post("/topup/orders/{order_id}/slip")
async def api_upload_slip(
    order_id: str,
    file: UploadFile = File(...),
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    img_bytes = await file.read()
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        outcome = process_slip_submission(
            session=s,
            user_id=user.id,
            slip_verifier=container.slip_verifier,
            image_bytes=img_bytes,
            order_id=order_id,
        )
        return {
            "success": outcome.success,
            "status": outcome.status,
            "message_th": outcome.message_th,
            "order_id": outcome.order_id,
            "credits_granted": outcome.credits_granted,
            "new_balance": outcome.new_balance,
        }


@router.get("/history")
def api_get_history(
    profile_id: Optional[str] = Query(default=None),
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        target_pid = profile_id or user.active_profile_id
        if not target_pid:
            return {"messages": [], "reports": []}

        msgs = list(
            s.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.user_id == user.id,
                    ChatMessage.profile_id == target_pid,
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(50)
            ).scalars()
        )
        reps = list(
            s.execute(
                select(Report)
                .where(
                    Report.user_id == user.id,
                    Report.profile_id == target_pid,
                )
                .order_by(Report.created_at.desc())
                .limit(20)
            ).scalars()
        )
        base = container.public_base_url.rstrip("/")
        return {
            "profile_id": target_pid,
            "messages": [
                {
                    "id": m.id,
                    "role": m.role,
                    "content": m.content,
                    "created_at": m.created_at.isoformat(),
                }
                for m in reversed(msgs)
            ],
            "reports": [
                {
                    "id": r.id,
                    "target_year_be": r.target_year_be,
                    "pdf_url": f"{base}/assets/{r.pdf_storage_path}",
                    "created_at": r.created_at.isoformat(),
                }
                for r in reps
            ],
        }


@router.get("/ledger")
def api_get_ledger(
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        status = get_effective_credit_status(s, user.id)
        entries = list(
            s.execute(
                select(CreditLedger)
                .where(CreditLedger.user_id == user.id)
                .order_by(CreditLedger.created_at.desc())
                .limit(50)
            ).scalars()
        )
        return {
            "credits": status,
            "entries": [
                {
                    "id": e.id,
                    "delta": e.delta,
                    "balance_after": e.balance_after,
                    "reason": e.reason,
                    "note": e.note,
                    "created_at": e.created_at.isoformat(),
                }
                for e in entries
            ],
        }
