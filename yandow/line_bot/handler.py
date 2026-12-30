"""
LINE OA Event & Conversation State Machine Handler for YANDOW AI (ญาณดาว).

Orchestrates:
  - Follow / Welcome onboarding
  - Rich Menu & Postback routing with Explicit Active Profile confirmation
  - Pre-Deduction Safety Guardrails (0 credits deducted when blocked)
  - 3-Astrology Engine + Gemini Model Tiering + 2-Layer Memory update
  - 49 THB 1x Follow-up entitlement
  - 199 THB Deep Report PDF generation
  - Automatic Slip Image Verification via EasySlip Adapter + Order Snapshot
"""

from __future__ import annotations

import datetime
import tempfile
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs

from sqlalchemy.orm import Session

from yandow.ai import GeminiService, update_profile_memory
from yandow.db.repository import (
    DomainError,
    InsufficientCreditsError,
    NoActiveReceivingAccountError,
    consume_followup_entitlement,
    create_consultation,
    deduct_credits,
    get_active_profile,
    get_effective_credit_status,
    get_or_create_user,
    get_recent_profile_messages,
    list_profiles,
    log_chat_turn,
    save_report_record,
    switch_active_profile,
)
from yandow.engine import build_full_reading_context
from yandow.knowledge.guardrails import evaluate_user_input
from yandow.line_bot.client import LineMessagingClient
from yandow.line_bot.flex_messages import (
    build_deep_report_ready_flex,
    build_follow_greeting_text,
    build_promptpay_qr_flex,
    build_question_confirm_flex,
    build_service_confirm_flex,
    build_slip_reminder_text,
    build_topup_packages_flex,
    build_welcome_flex,
    quick_reply_postback,
    text_message,
)
from yandow.line_bot.receptionist import (
    ADMIN_PAUSE_MINUTES,
    is_admin_handoff_request,
    match_instant_faq,
    run_receptionist_ai,
)
from yandow.payment import (
    SlipVerifier,
    create_topup_order,
    get_service_cost,
    process_slip_submission,
    render_promptpay_qr_png_bytes,
)
from yandow.renderer import export_deep_report_pdf
from yandow.storage import AssetStorage

STATE_TIMEOUT_MINUTES = 15


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _reset_state(user) -> None:
    user.conversation_state = "idle"
    user.pending_service_type = None
    user.pending_consultation_id = None
    user.pending_question_text = None
    user.pending_draft_id = None
    user.state_updated_at = None


def _expire_stale_state_if_needed(user, now: Optional[datetime.datetime] = None) -> bool:
    """Auto-reset pending question/draft states after STATE_TIMEOUT_MINUTES of inactivity."""
    if user.conversation_state == "idle":
        return False
    ts = user.state_updated_at
    if ts is None:
        return False
    cur = now or _utcnow()
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=datetime.timezone.utc)
    if (cur - ts) > datetime.timedelta(minutes=STATE_TIMEOUT_MINUTES):
        _reset_state(user)
        return True
    return False


def _is_bot_paused(user, now: Optional[datetime.datetime] = None) -> bool:
    """Return True if automatic AI replies are paused for human admin chat."""
    until = getattr(user, "bot_paused_until", None)
    if until is None:
        return False
    cur = now or _utcnow()
    if until.tzinfo is None:
        until = until.replace(tzinfo=datetime.timezone.utc)
    if cur < until:
        return True
    user.bot_paused_until = None
    return False


def _activate_admin_handoff(user, custom_reply: Optional[str] = None) -> list[dict[str, Any]]:
    """Pause automatic bot replies for ADMIN_PAUSE_MINUTES so human admin can chat cleanly."""
    _reset_state(user)
    user.bot_paused_until = _utcnow() + datetime.timedelta(minutes=ADMIN_PAUSE_MINUTES)
    msg = custom_reply or (
        "รับเรื่องติดต่อแอดมินเรียบร้อยแล้วครับ 🙏\n\n"
        "ระหว่างนี้คุณสามารถพิมพ์รายละเอียดหรือแนบหลักฐานเพิ่มเติมไว้ในแชทได้เลยครับ "
        f"ระบบจะพักการตอบอัตโนมัติชั่วคราว ({ADMIN_PAUSE_MINUTES} นาที) เพื่อให้แอดมินเข้ามาดูแลโดยตรงโดยไม่มีบอทแทรก\n\n"
        "หากต้องการกลับมาใช้งานผู้ช่วย AI ต่อเมื่อไร สามารถกดปุ่มด้านล่างหรือเมนูได้เลยครับ"
    )
    return [
        text_message(
            msg,
            quick_reply_items=[
                quick_reply_postback("🤖 กลับมาใช้ AI ต่อ", "action=resume_bot", "กลับมาใช้งาน AI ต่อครับ"),
            ],
        )
    ]


def _support_quick_replies() -> list[dict[str, Any]]:
    return [
        quick_reply_postback("🔮 ถามดวง AI", "action=menu_ask", "ถามคำถามดวงชะตา"),
        quick_reply_postback("💳 เติมเครดิต", "action=menu_topup", "เติมเครดิต"),
        quick_reply_postback("👤 ติดต่อแอดมิน", "action=contact_admin", "ขอติดต่อแอดมินครับ"),
    ]


def _ensure_profile_or_prompt(session: Session, user_id: str, liff_url: str):
    profile = get_active_profile(session, user_id)
    if profile is None:
        return None, [build_welcome_flex(liff_url)]
    return profile, None


def handle_line_event(
    session: Session,
    event: dict[str, Any],
    ai_service: GeminiService,
    slip_verifier: SlipVerifier,
    line_client: Optional[LineMessagingClient],
    public_base_url: str,
    asset_storage: AssetStorage,
    liff_id: str = "",
) -> list[dict[str, Any]]:
    """
    Process a single LINE webhook event and return the list of LINE reply messages.
    (Also dispatches via `line_client.reply_messages` when a replyToken & client are present.)
    """
    event_type = event.get("type")
    source = event.get("source") or {}
    line_user_id = source.get("userId")
    reply_token = event.get("replyToken")

    if not line_user_id:
        return []

    base_url = public_base_url.rstrip("/")
    liff_url = f"https://liff.line.me/{liff_id.strip()}" if liff_id and liff_id.strip() else f"{base_url}/liff"
    user = get_or_create_user(session, line_user_id)
    _expire_stale_state_if_needed(user)
    replies: list[dict[str, Any]] = []

    if event_type == "follow":
        replies = [build_follow_greeting_text(), build_welcome_flex(liff_url)]

    elif event_type == "postback":
        data_str = (event.get("postback") or {}).get("data", "")
        params = {k: v[0] for k, v in parse_qs(data_str).items()}
        action = params.get("action", "")
        replies = _handle_postback(
            session=session,
            user=user,
            action=action,
            params=params,
            ai_service=ai_service,
            base_url=base_url,
            liff_url=liff_url,
            asset_storage=asset_storage,
        )

    elif event_type == "message":
        msg = event.get("message") or {}
        msg_type = msg.get("type")

        if msg_type == "image":
            # Treat image upload as a potential PromptPay bank slip!
            msg_id = msg.get("id")
            if line_client is None or not msg_id:
                replies = [text_message("ไม่สามารถดาวน์โหลดภาพสลิปได้ชั่วคราว กรุณาลองอัปโหลดผ่านหน้าเติมเครดิตครับ")]
            else:
                try:
                    img_bytes = line_client.get_message_content(msg_id)
                except Exception:
                    replies = [text_message("ไม่สามารถดาวน์โหลดภาพสลิปจาก LINE ได้ กรุณาส่งใหม่อีกครั้งครับ")]
                else:
                    outcome = process_slip_submission(
                        session=session,
                        user_id=user.id,
                        slip_verifier=slip_verifier,
                        image_bytes=img_bytes,
                    )
                    replies = [text_message(outcome.message_th)]

        elif msg_type == "text":
            raw_text = (msg.get("text") or "").strip()
            replies = _handle_text_message(
                session=session,
                user=user,
                text=raw_text,
                ai_service=ai_service,
                base_url=base_url,
                liff_url=liff_url,
                asset_storage=asset_storage,
            )

    if replies and reply_token and line_client is not None:
        line_client.reply_messages(reply_token, replies)

    return replies


def _handle_postback(
    session: Session,
    user,
    action: str,
    params: dict[str, str],
    ai_service: GeminiService,
    base_url: str,
    liff_url: str,
    asset_storage: AssetStorage,
) -> list[dict[str, Any]]:
    credit_status = get_effective_credit_status(session, user.id)
    bal = credit_status["credit_balance"]

    if action == "contact_admin":
        return _activate_admin_handoff(user)

    if action == "resume_bot":
        user.bot_paused_until = None
        _reset_state(user)
        return [
            text_message(
                "เปิดใช้งานผู้ช่วยญาณดาว AI กลับมาดูแลต่อเรียบร้อยแล้วครับ ✨ "
                "เลือกบริการจากเมนูด้านล่างหรือพิมพ์สอบถามวิธีใช้งานได้เลยครับ"
            )
        ]

    # Tapping any Rich Menu / Flex button resumes bot automatically if previously paused
    if getattr(user, "bot_paused_until", None) is not None:
        user.bot_paused_until = None

    if action == "menu_topup":
        _reset_state(user)
        exp_label = (
            f"เหลืออายุ {credit_status['days_until_expiry']} วัน"
            if bal > 0 and credit_status["credit_expires_at"]
            else "เครดิตมีอายุ 12 เดือน"
        )
        return [build_topup_packages_flex(bal, exp_label, liff_url)]

    if action == "select_topup":
        _reset_state(user)
        pkg_code = params.get("package", "popular_99")
        try:
            order = create_topup_order(session, user.id, pkg_code)
        except NoActiveReceivingAccountError as exc:
            return [text_message(str(exc))]
        except ValueError:
            return [text_message("ไม่พบแพ็กเกจเครดิตที่เลือกครับ")]

        qr_rel = f"qr/{order.id}.png"
        qr_bytes = render_promptpay_qr_png_bytes(order.promptpay_payload)
        qr_url = asset_storage.save_bytes(qr_rel, qr_bytes, "image/png")
        snap = order.receiver_snapshot_json
        return [
            build_promptpay_qr_flex(
                amount_thb=order.amount_thb,
                credits_to_grant=order.credits_to_grant,
                receiver_name_th=snap["account_name_th"],
                bank_code=snap["bank_code"],
                qr_image_url=qr_url,
            ),
            build_slip_reminder_text(
                amount_thb=order.amount_thb,
                credits_to_grant=order.credits_to_grant,
                receiver_name_th=snap["account_name_th"],
                bank_code=snap["bank_code"],
            ),
        ]

    if action == "switch_profile":
        pid = params.get("profile_id", "")
        try:
            p = switch_active_profile(session, user.id, pid)
            _reset_state(user)
            return [text_message(f"สลับเจ้าของดวงเป็น 📌 **{p.label}** เรียบร้อยแล้วครับ สามารถเลือกเมนูถามคำถามได้เลยครับ")]
        except DomainError as exc:
            return [text_message(str(exc))]

    # All reading actions require an active profile
    profile, onboarding = _ensure_profile_or_prompt(session, user.id, liff_url)
    if onboarding is not None:
        return onboarding

    if action == "menu_ask":
        _reset_state(user)
        return [build_service_confirm_flex(profile.label, bal, "qa", liff_url)]

    if action == "menu_dream_goodday":
        _reset_state(user)
        return [build_service_confirm_flex(profile.label, bal, "dream_goodday", liff_url)]

    if action == "menu_report":
        _reset_state(user)
        return [build_service_confirm_flex(profile.label, bal, "report_199", liff_url)]

    if action == "start_service":
        svc = params.get("service", "quick_29")
        cost = get_service_cost(svc)
        if bal < cost:
            return [
                text_message(
                    f"เครดิตคงเหลือ ({bal} เครดิต) ไม่เพียงพอสำหรับบริการนี้ ({cost} เครดิต) ครับ กรุณาเติมเครดิตก่อนนะครับ"
                ),
                build_topup_packages_flex(bal, "เติมง่ายผ่าน PromptPay QR", liff_url),
            ]
        user.conversation_state = "awaiting_question"
        user.pending_service_type = svc
        user.pending_consultation_id = None
        user.pending_question_text = None
        user.pending_draft_id = None
        user.state_updated_at = _utcnow()

        prompt_hint = {
            "quick_29": f"เชิญพิมพ์คำถามสำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ระบบจะให้กดยืนยันก่อนหัก 29 เครดิต)",
            "deep_49": f"เชิญพิมพ์คำถามเจาะลึก 3 ศาสตร์สำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ระบบจะให้กดยืนยันก่อนหัก 49 เครดิต + ถามต่อฟรี 1 ครั้ง)",
            "dream_29": f"เชิญเล่าเรื่องราวความฝันสำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ระบบจะให้กดยืนยันก่อนหัก 29 เครดิต • ไม่ใบ้หวย)",
            "good_day_29": f"เชิญพิมพ์กิจกรรมที่ต้องการเช็กวันดีในช่วง 14 วันข้างหน้า สำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ระบบจะให้กดยืนยันก่อนหัก 29 เครดิต)",
        }.get(svc, f"เชิญพิมพ์คำถามสำหรับดวงของ 📌 {profile.label} ได้เลยครับ")

        return [
            text_message(
                prompt_hint,
                quick_reply_items=[
                    quick_reply_postback("ยกเลิก", "action=cancel", "ยกเลิก")
                ],
            )
        ]

    if action == "start_followup":
        cid = params.get("consultation_id", "")
        user.conversation_state = "awaiting_followup"
        user.pending_service_type = "deep_49_followup"
        user.pending_consultation_id = cid
        user.pending_question_text = None
        user.pending_draft_id = None
        user.state_updated_at = _utcnow()
        return [
            text_message(
                f"เชิญพิมพ์คำถามต่อยอดในประเด็นเดิมสำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ฟรี — ระบบจะให้กดยืนยันก่อนใช้สิทธิ์ต่อยอดของโหมด 49฿)",
                quick_reply_items=[
                    quick_reply_postback("ยกเลิก", "action=cancel", "ยกเลิก")
                ],
            )
        ]

    if action == "edit_draft":
        draft_id = params.get("draft_id", "")
        if (
            user.conversation_state not in ("confirming_question", "confirming_followup")
            or not user.pending_draft_id
            or user.pending_draft_id != draft_id
        ):
            return [text_message("คำสั่งเดิมหมดอายุหรือถูกยกเลิกไปแล้วครับ สามารถเลือกบริการจากเมนูด้านล่างได้เลยครับ")]

        is_fu = user.conversation_state == "confirming_followup"
        user.conversation_state = "awaiting_followup" if is_fu else "awaiting_question"
        user.pending_question_text = None
        user.pending_draft_id = None
        user.state_updated_at = _utcnow()
        return [
            text_message(
                f"เชิญพิมพ์คำถามใหม่สำหรับดวงของ 📌 {profile.label} ได้เลยครับ (ยังไม่ได้หักเครดิตครับ)",
                quick_reply_items=[
                    quick_reply_postback("ยกเลิก", "action=cancel", "ยกเลิก")
                ],
            )
        ]

    if action == "confirm_draft":
        draft_id = params.get("draft_id", "")
        if (
            user.conversation_state not in ("confirming_question", "confirming_followup")
            or not user.pending_draft_id
            or user.pending_draft_id != draft_id
            or not user.pending_question_text
        ):
            return [text_message("รายการนี้ดำเนินการหรือยกเลิกไปแล้วครับ (ระบบไม่ได้หักเครดิตซ้ำครับ)")]

        return _execute_confirmed_question(
            session=session,
            user=user,
            profile=profile,
            ai_service=ai_service,
            liff_url=liff_url,
        )

    if action == "confirm_report_199":
        _reset_state(user)
        return _execute_deep_report_199(
            session=session,
            user=user,
            profile=profile,
            ai_service=ai_service,
            base_url=base_url,
            liff_url=liff_url,
            asset_storage=asset_storage,
        )

    if action == "cancel":
        _reset_state(user)
        return [text_message("ยกเลิกคำสั่งเรียบร้อยแล้วครับ (ไม่ได้หักเครดิต) หากต้องการปรึกษาเมื่อไรเลือกจากเมนูด้านล่างได้เลยครับ")]

    return [text_message("สามารถเลือกบริการที่ต้องการจากเมนูด้านล่างได้เลยครับ")]


def _execute_confirmed_question(
    session: Session,
    user,
    profile,
    ai_service: GeminiService,
    liff_url: str,
) -> list[dict[str, Any]]:
    """Run AI reading and deduct credit/follow-up ONLY after explicit user confirmation."""
    svc = user.pending_service_type or "quick_29"
    is_followup = user.conversation_state == "confirming_followup"
    pending_cid = user.pending_consultation_id
    question_text = (user.pending_question_text or "").strip()

    # Clear draft nonce immediately to guarantee idempotency against double-taps
    _reset_state(user)

    if not question_text:
        return [text_message("ไม่พบข้อความคำถามครับ กรุณาเลือกบริการใหม่อีกครั้ง (ระบบไม่ได้หักเครดิตครับ)")]

    full_ctx = build_full_reading_context(
        profile.natal_chart_json,
        include_good_days=(svc == "good_day_29"),
    )
    recent_msgs = get_recent_profile_messages(session, profile.id, limit=6)

    ai_res = ai_service.generate_reading(
        full_context=full_ctx,
        service_type=svc,
        user_question=question_text,
        client_context_summary=profile.context_summary,
        recent_messages=recent_msgs,
    )

    if ai_res.guardrail_blocked or not ai_res.should_deduct_credit:
        return [text_message(ai_res.text)]

    try:
        if is_followup:
            if not pending_cid:
                raise DomainError("ไม่พบสิทธิ์ถามต่อยอดครับ")
            consultation = consume_followup_entitlement(session, user.id, pending_cid)
        else:
            cost = get_service_cost(svc)
            deduct_credits(
                session,
                user.id,
                cost,
                reason=svc,
                note=f"บริการ {svc} สำหรับดวง {profile.label}",
            )
            consultation = create_consultation(
                session, user.id, profile.id, svc, credits_charged=cost
            )
    except InsufficientCreditsError as exc:
        bal = get_effective_credit_status(session, user.id)["credit_balance"]
        return [
            text_message(str(exc)),
            build_topup_packages_flex(bal, "เติมง่ายผ่าน PromptPay QR", liff_url),
        ]
    except DomainError as exc:
        return [text_message(str(exc))]

    log_chat_turn(
        session=session,
        user_id=user.id,
        profile_id=profile.id,
        consultation_id=consultation.id,
        user_text=question_text,
        assistant_text=ai_res.text,
        model_used=ai_res.model_used,
        tokens_in=ai_res.tokens_in,
        tokens_out=ai_res.tokens_out,
    )
    profile.context_summary = update_profile_memory(
        ai_service=ai_service,
        profile_label=profile.label,
        existing_summary=profile.context_summary,
        latest_user_question=question_text,
        latest_assistant_answer=ai_res.text,
    )

    qr_items = None
    if svc == "deep_49" and consultation.followups_remaining > 0:
        qr_items = [
            quick_reply_postback(
                "💬 ถามต่อยอดฟรี (1 ครั้ง)",
                f"action=start_followup&consultation_id={consultation.id}",
                "ขอใช้สิทธิ์ถามต่อยอดฟรีครับ",
            )
        ]
    return [text_message(ai_res.text, quick_reply_items=qr_items)]


def _handle_text_message(
    session: Session,
    user,
    text: str,
    ai_service: GeminiService,
    base_url: str,
    liff_url: str,
    asset_storage: AssetStorage,
) -> list[dict[str, Any]]:
    # 0. Human Admin Handoff Pause: silence bot on idle text messages while admin is chatting
    if user.conversation_state == "idle" and _is_bot_paused(user):
        if text in ("เปิดบอท", "กลับมาใช้ AI", "กลับมาใช้งาน AI ต่อครับ"):
            user.bot_paused_until = None
            return [text_message("เปิดใช้งานผู้ช่วยญาณดาว AI กลับมาดูแลต่อเรียบร้อยแล้วครับ ✨")]
        return []

    # 1. Explicit cancel command
    if text in ("ยกเลิก", "cancel"):
        _reset_state(user)
        return [text_message("ยกเลิกเรียบร้อยแล้วครับ (ไม่ได้หักเครดิต)")]

    # 2. If user is awaiting or retyping a question/follow-up -> Guardrail first, then Confirm-Before-Charge card!
    if user.conversation_state in (
        "awaiting_question",
        "awaiting_followup",
        "confirming_question",
        "confirming_followup",
    ):
        profile, onboarding = _ensure_profile_or_prompt(session, user.id, liff_url)
        if onboarding is not None:
            _reset_state(user)
            return onboarding

        svc = user.pending_service_type or "quick_29"
        is_followup = user.conversation_state in ("awaiting_followup", "confirming_followup")

        # Run safety/ethics guardrails BEFORE showing confirmation card (0 credits deducted!)
        guard = evaluate_user_input(text, service_type=svc)
        if not guard.allowed:
            _reset_state(user)
            return [text_message(guard.polite_response or "ไม่สามารถดำเนินการคำถามนี้ได้ครับ (ระบบไม่ได้หักเครดิตครับ)")]

        bal = get_effective_credit_status(session, user.id)["credit_balance"]
        cost = 0 if is_followup else get_service_cost(svc)
        if not is_followup and bal < cost:
            _reset_state(user)
            return [
                text_message(
                    f"เครดิตคงเหลือ ({bal} เครดิต) ไม่เพียงพอสำหรับบริการนี้ ({cost} เครดิต) ครับ กรุณาเติมเครดิตก่อนนะครับ"
                ),
                build_topup_packages_flex(bal, "เติมง่ายผ่าน PromptPay QR", liff_url),
            ]

        draft_id = uuid.uuid4().hex[:12]
        user.conversation_state = "confirming_followup" if is_followup else "confirming_question"
        user.pending_question_text = text
        user.pending_draft_id = draft_id
        user.state_updated_at = _utcnow()

        return [
            build_question_confirm_flex(
                profile_label=profile.label,
                service_type=svc,
                question_text=text,
                draft_id=draft_id,
                credit_balance=bal,
                cost=cost,
                is_followup=is_followup,
            )
        ]

    # 3. Layer 3: Human Admin Handoff trigger (pauses bot 30 mins cleanly)
    if is_admin_handoff_request(text):
        return _activate_admin_handoff(user)

    # 4. Layer 1: Instant Zero-Token FAQ matcher (0 THB, instant reply)
    faq_answer = match_instant_faq(text)
    if faq_answer is not None:
        return [text_message(faq_answer, quick_reply_items=_support_quick_replies())]

    # 5. Idle keyword routing (supports Rich Menu text triggers seamlessly)
    keyword_map = {
        "ถามคำถาม": "menu_ask",
        "ดูดวง": "menu_ask",
        "ทำนายฝัน": "menu_dream_goodday",
        "เช็กวันดี": "menu_dream_goodday",
        "รายงานเจาะลึก": "menu_report",
        "รายงาน 199": "menu_report",
        "เติมเครดิต": "menu_topup",
        "เช็กยอด": "menu_topup",
    }
    for kw, act in keyword_map.items():
        if kw in text:
            return _handle_postback(
                session=session,
                user=user,
                action=act,
                params={},
                ai_service=ai_service,
                base_url=base_url,
                liff_url=liff_url,
                asset_storage=asset_storage,
            )

    if "สลับดวง" in text:
        profs = list_profiles(session, user.id)
        if not profs:
            return [build_welcome_flex(liff_url)]
        items = [
            quick_reply_postback(
                f"📌 {p.label}"[:20],
                f"action=switch_profile&profile_id={p.id}",
                f"สลับเป็นดวง {p.label}",
            )
            for p in profs
        ]
        return [text_message("เลือกเจ้าของดวงที่ต้องการปรึกษาด้านล่างได้เลยครับ", quick_reply_items=items)]

    # 6. Layer 2: Receptionist AI (`gemini-3.5-flash-lite`) for natural-language support
    #    with strict NO-FREE-FORTUNE guardrail that converts fortune questions to paid mode!
    profile = get_active_profile(session, user.id)
    bal = get_effective_credit_status(session, user.id)["credit_balance"]

    rec_outcome = run_receptionist_ai(
        ai_service=ai_service,
        user_text=text,
        has_profile=(profile is not None),
        profile_label=(profile.label if profile is not None else None),
    )
    if rec_outcome is not None:
        if rec_outcome.intent == "admin_handoff":
            return _activate_admin_handoff(user, custom_reply=rec_outcome.reply_th)
        if rec_outcome.intent == "support":
            return [text_message(rec_outcome.reply_th, quick_reply_items=_support_quick_replies())]
        if rec_outcome.intent == "fortune_question":
            next_card = (
                build_service_confirm_flex(profile.label, bal, "qa", liff_url)
                if profile is not None
                else build_welcome_flex(liff_url)
            )
            return [text_message(rec_outcome.reply_th), next_card]

    # Fallback polite guide when Receptionist AI is unavailable
    if profile is None:
        return [build_welcome_flex(liff_url)]
    return [build_service_confirm_flex(profile.label, bal, "qa", liff_url)]


def _execute_deep_report_199(
    session: Session,
    user,
    profile,
    ai_service: GeminiService,
    base_url: str,
    liff_url: str,
    asset_storage: AssetStorage,
) -> list[dict[str, Any]]:
    cost = get_service_cost("report_199")
    bal = get_effective_credit_status(session, user.id)["credit_balance"]
    if bal < cost:
        return [
            text_message(f"เครดิตคงเหลือ ({bal} เครดิต) ไม่เพียงพอสำหรับรายงานเจาะลึก ({cost} เครดิต) ครับ"),
            build_topup_packages_flex(bal, "แพ็กเกจ 199฿ รับ 215 เครดิต", liff_url),
        ]

    full_ctx = build_full_reading_context(profile.natal_chart_json)
    ai_res = ai_service.generate_reading(
        full_context=full_ctx,
        service_type="report_199",
        client_context_summary=profile.context_summary,
    )
    if not ai_res.parsed_json:
        return [text_message("เกิดข้อขัดข้องระหว่างจัดทำรายงาน ระบบยังไม่ได้หักเครดิต กรุณาลองใหม่อีกครั้งครับ")]

    deduct_credits(
        session,
        user.id,
        cost,
        reason="report_199",
        note=f"รายงานเจาะลึก 3 ศาสตร์สำหรับ {profile.label}",
    )
    consultation = create_consultation(session, user.id, profile.id, "report_199", cost)

    pdf_rel = f"reports/{consultation.id}.pdf"
    with tempfile.TemporaryDirectory(prefix="yandow_pdf_") as tmpdir:
        tmp_pdf = Path(tmpdir) / "report.pdf"
        export_deep_report_pdf(full_ctx, ai_res.parsed_json, tmp_pdf)
        pdf_url = asset_storage.save_file(pdf_rel, tmp_pdf, "application/pdf")

    target_year_be = datetime.date.today().year + 543
    save_report_record(
        session=session,
        user_id=user.id,
        profile_id=profile.id,
        consultation_id=consultation.id,
        target_year_be=target_year_be,
        pdf_storage_path=pdf_rel,
        report_json=ai_res.parsed_json,
    )
    log_chat_turn(
        session=session,
        user_id=user.id,
        profile_id=profile.id,
        consultation_id=consultation.id,
        user_text="ขอรับรายงานเจาะลึกพื้นดวงและดวงจรรายปี (199 เครดิต)",
        assistant_text=ai_res.text,
        model_used=ai_res.model_used,
        tokens_in=ai_res.tokens_in,
        tokens_out=ai_res.tokens_out,
    )

    return [
        build_deep_report_ready_flex(
            profile_label=profile.label,
            teaser_text=ai_res.text,
            pdf_url=pdf_url,
        )
    ]
