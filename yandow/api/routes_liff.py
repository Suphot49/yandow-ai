"""LINE LIFF REST APIs (`/api/liff/*`) for YANDOW AI (ญาณดาว)."""

from __future__ import annotations

import datetime
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from yandow.api.deps import AppContainer, get_container, require_line_user_id
from yandow.db import ChatMessage, CreditLedger, Report, session_scope
from yandow.db.repository import (
    DomainError,
    FREE_BIRTH_EDITS_PER_PROFILE,
    InsufficientCreditsError,
    MAX_PROFILES_PER_USER,
    NoActiveReceivingAccountError,
    PAID_BIRTH_EDIT_COST,
    ProfileLimitExceededError,
    can_claim_free_hook,
    create_profile,
    delete_profile,
    delete_profile_chat_history,
    get_effective_credit_status,
    get_or_create_user,
    list_profiles,
    log_chat_turn,
    mark_free_hook_used,
    record_pdpa_consent,
    switch_active_profile,
    update_profile,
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
    render_promptpay_qr_png_bytes,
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


class UpdateProfileRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=80)
    birth_date: datetime.date
    birth_time: Optional[str] = None  # "HH:MM"
    birth_time_known: bool = True
    gender: Optional[str] = None
    birth_province: str = "กรุงเทพมหานคร"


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

        primary_free_summary = None
        if user.free_hook_used:
            primary_prof = next((p for p in profiles if p.is_primary), None)
            if primary_prof is not None:
                first_msg = s.execute(
                    select(ChatMessage)
                    .where(
                        ChatMessage.user_id == user.id,
                        ChatMessage.profile_id == primary_prof.id,
                        ChatMessage.role == "assistant",
                    )
                    .order_by(ChatMessage.created_at.asc())
                    .limit(1)
                ).scalar_one_or_none()
                if first_msg is not None:
                    primary_free_summary = first_msg.content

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
                    "birth_edit_count": int(p.birth_edit_count or 0),
                    "free_edits_remaining": max(0, FREE_BIRTH_EDITS_PER_PROFILE - int(p.birth_edit_count or 0)),
                    "paid_edit_cost": PAID_BIRTH_EDIT_COST,
                    "has_free_card": bool(p.is_primary and user.free_hook_used),
                    "free_card_url": (
                        container.asset_storage.get_url(f"cards/{p.id}.png")
                        if (p.is_primary and user.free_hook_used)
                        else None
                    ),
                    "free_summary_text": (
                        primary_free_summary
                        if (p.is_primary and user.free_hook_used)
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
        free_summary_text = None
        claimed_free_hook = False
        if can_claim_free_hook(s, user.id, profile.id):
            full_ctx = build_full_reading_context(profile.natal_chart_json)
            card_rel = f"cards/{profile.id}.png"
            with tempfile.TemporaryDirectory(prefix="yandow_card_") as tmpdir:
                tmp_png = Path(tmpdir) / "card.png"
                export_free_hook_card_png(full_ctx, tmp_png)
                free_card_url = container.asset_storage.save_file(
                    card_rel, tmp_png, "image/png"
                )

            # Generate polite AI Free Hook summary + 3 in-scope suggested questions
            model_used = "fallback"
            tokens_in = 0
            tokens_out = 0
            try:
                ai_res = container.ai_service.generate_reading(
                    full_context=full_ctx,
                    service_type="free_hook",
                )
                free_summary_text = ai_res.text
                model_used = ai_res.model_used
                tokens_in = ai_res.tokens_in
                tokens_out = ai_res.tokens_out
            except Exception:
                conv = full_ctx["convergence_signals"]
                lunar_th = profile.natal_chart_json["astrological_date_resolution"]["lunar_display_th"]
                seven_code = profile.natal_chart_json["seven_numbers"]["code_display"]
                free_summary_text = (
                    f"📌 ผลการวิเคราะห์สำหรับ: {profile.label}\n\n"
                    f"ผู้ช่วยญาณดาวผูกดวง 3 ศาสตร์ให้เรียบร้อยแล้วครับ ({lunar_th} • รหัสเลข 7 ตัว {seven_code})\n"
                    f"ภาพรวมจังหวะชีวิตช่วงนี้: {conv['overall_momentum']}\n\n"
                    "✨ ประเด็นที่อาจอยากลองถามต่อ\n"
                    "• ทิศทางการงานและโอกาสเติบโตในช่วง 6 เดือนข้างหน้าควรเน้นเรื่องใด?\n"
                    "• จังหวะการเงินและวิธีวางแผนเก็บออมที่เหมาะกับพื้นดวงนี้คืออะไร?\n"
                    "• ช่วง 14 วันข้างหน้ามีวันดี (ฤกษ์สะดวก) วันไหนเหมาะกับการเริ่มต้นหรือเจรจางาน?"
                )

            log_chat_turn(
                session=s,
                user_id=user.id,
                profile_id=profile.id,
                consultation_id=None,
                user_text=f"ผูกดวง 3 ศาสตร์ฟรี ({profile.label})",
                assistant_text=free_summary_text,
                model_used=model_used,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            mark_free_hook_used(s, user.id)
            claimed_free_hook = True

            # Push both the Free Hook Card PNG and AI Summary + 3 Suggested Questions into LINE chat (1x per new user)
            if container.line_client is not None and free_card_url and free_summary_text:
                try:
                    push_msgs = []
                    if free_card_url.startswith("https://"):
                        push_msgs.append(
                            {
                                "type": "image",
                                "originalContentUrl": free_card_url,
                                "previewImageUrl": free_card_url,
                            }
                        )
                    push_msgs.append({"type": "text", "text": free_summary_text[:4900]})
                    container.line_client.push_messages(line_user_id, push_msgs)
                except Exception:
                    pass

        return {
            "profile_id": profile.id,
            "label": profile.label,
            "is_primary": profile.is_primary,
            "claimed_free_hook": claimed_free_hook,
            "free_card_url": free_card_url,
            "free_summary_text": free_summary_text,
            "lunar_display_th": profile.natal_chart_json["astrological_date_resolution"]["lunar_display_th"],
            "seven_code": profile.natal_chart_json["seven_numbers"]["code_display"],
        }


@router.put("/profiles/{profile_id}")
def api_update_profile(
    profile_id: str,
    body: UpdateProfileRequest,
    line_user_id: str = Depends(require_line_user_id),
    container: AppContainer = Depends(get_container),
):
    b_time: Optional[datetime.time] = None
    if body.birth_time_known and body.birth_time:
        try:
            hh, mm = [int(x) for x in body.birth_time.strip().split(":")[:2]]
            b_time = datetime.time(hh, mm)
        except ValueError:
            raise HTTPException(status_code=400, detail="รูปแบบเวลาเกิดไม่ถูกต้อง (ใช้ HH:MM)")

    with session_scope(container.session_factory) as s:
        user = get_or_create_user(s, line_user_id)
        try:
            profile, birth_changed, credits_charged = update_profile(
                s,
                user.id,
                profile_id,
                BirthProfileInput(
                    label=body.label,
                    birth_date=body.birth_date,
                    birth_time=b_time,
                    birth_time_known=bool(body.birth_time_known and b_time is not None),
                    gender=body.gender,
                    birth_province=body.birth_province,
                ),
            )
        except InsufficientCreditsError as exc:
            raise HTTPException(status_code=402, detail=str(exc))
        except DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        # Re-render the primary profile's Free Hook Card PNG automatically on birth-data edit (0 AI tokens)
        free_card_url = None
        if profile.is_primary and user.free_hook_used:
            if birth_changed:
                full_ctx = build_full_reading_context(profile.natal_chart_json)
                card_rel = f"cards/{profile.id}.png"
                with tempfile.TemporaryDirectory(prefix="yandow_card_edit_") as tmpdir:
                    tmp_png = Path(tmpdir) / "card.png"
                    export_free_hook_card_png(full_ctx, tmp_png)
                    free_card_url = container.asset_storage.save_file(
                        card_rel, tmp_png, "image/png"
                    )
            else:
                free_card_url = container.asset_storage.get_url(f"cards/{profile.id}.png")

        credit_status = get_effective_credit_status(s, user.id)
        return {
            "profile_id": profile.id,
            "label": profile.label,
            "birth_changed": birth_changed,
            "credits_charged": credits_charged,
            "credit_balance": credit_status["credit_balance"],
            "birth_edit_count": int(profile.birth_edit_count or 0),
            "free_edits_remaining": max(0, FREE_BIRTH_EDITS_PER_PROFILE - int(profile.birth_edit_count or 0)),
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
        container.asset_storage.delete(f"cards/{profile_id}.png")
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
        qr_bytes = render_promptpay_qr_png_bytes(order.promptpay_payload)
        qr_url = container.asset_storage.save_bytes(qr_rel, qr_bytes, "image/png")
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
                    "pdf_url": container.asset_storage.get_url(r.pdf_storage_path),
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
