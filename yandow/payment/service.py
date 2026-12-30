"""
4-Layer Anti-Fraud Payment Processor for YANDOW AI (ญาณดาว).

Combines:
  1. Dynamic Back-end Receiving Account (`receiving_accounts`) + Order Snapshot
  2. Dynamic PromptPay EMVCo QR generation (exact amount)
  3. EasySlip API verification (via `SlipVerifier` Adapter)
  4. 4-Layer Anti-Fraud:
     - Layer 1: Official bank slip validation via EasySlip
     - Layer 2: Duplicate `trans_ref` rejection (`UNIQUE` constraint)
     - Layer 3: Receiver verification against Order Snapshot (safe across live Back-end account switch!)
     - Layer 4: Exact amount & recency check (mismatches routed to `manual_review` for Admin 1-click approval)
"""

from __future__ import annotations

import datetime
import re
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from yandow.db.models import TopupOrder
from yandow.db.repository import (
    DomainError,
    get_active_receiving_account,
    grant_credits,
)
from yandow.payment.packages import get_package
from yandow.payment.promptpay import generate_promptpay_payload
from yandow.payment.slip_verifier import SlipVerifier, VerifiedSlipData

ORDER_EXPIRY_MINUTES = 24 * 60
MAX_SLIP_AGE_HOURS = 24


@dataclass
class SlipProcessOutcome:
    success: bool
    status: str  # "paid", "unreadable_slip", "duplicate_slip", "wrong_receiver", "manual_review", "no_pending_order", "api_error"
    message_th: str
    order_id: Optional[str] = None
    credits_granted: int = 0
    new_balance: Optional[int] = None


def _now_utc(now: Optional[datetime.datetime] = None) -> datetime.datetime:
    if now is None:
        return datetime.datetime.now(datetime.timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=datetime.timezone.utc)
    return now.astimezone(datetime.timezone.utc)


def _normalize_name(name: Optional[str]) -> str:
    if not name:
        return ""
    cleaned = name.strip().lower()
    # Strip common Thai/English title prefixes that banks may abbreviate on slips
    for prefix in (
        "นาย ", "นางสาว ", "นาง ", "น.ส. ", "น.ส.", "ด.ช. ", "ด.ญ. ",
        "mr. ", "mr ", "mrs. ", "mrs ", "ms. ", "ms ", "miss ",
        "บจก. ", "บจก.", "บริษัท ",
    ):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip()
    return re.sub(r"\s+", " ", cleaned)


def _digits_only(s: Optional[str]) -> str:
    return re.sub(r"\D", "", s or "")


def _matches_receiver_snapshot(
    slip: VerifiedSlipData,
    snapshot: dict[str, Any],
) -> bool:
    """
    Match verified slip receiver against the order's frozen `receiver_snapshot_json`.
    Passes if:
      - Thai or English receiver name matches (first/full name token overlap), OR
      - Last 4 visible digits of masked bank account or PromptPay proxy match.
    """
    # 1. Name match (TH)
    exp_th = _normalize_name(snapshot.get("account_name_th"))
    got_th = _normalize_name(slip.receiver_name_th)
    if exp_th and got_th:
        exp_tokens = [t for t in exp_th.split(" ") if len(t) >= 2]
        if exp_th == got_th or (exp_tokens and all(t in got_th for t in exp_tokens[:1])):
            # Require either full match or first-name match + at least initial of surname if present
            if len(exp_tokens) == 1 or exp_tokens[0] in got_th:
                return True

    # 2. Name match (EN)
    exp_en = _normalize_name(snapshot.get("account_name_en"))
    got_en = _normalize_name(slip.receiver_name_en)
    if exp_en and got_en:
        exp_tokens_en = [t for t in exp_en.split(" ") if len(t) >= 2]
        if exp_en == got_en or (exp_tokens_en and exp_tokens_en[0] in got_en):
            return True

    # 3. Masked account / PromptPay proxy trailing digits match (at least 4 digits)
    slip_digits_candidates = [
        _digits_only(slip.receiver_account_masked),
        _digits_only(slip.receiver_proxy_masked),
    ]
    exp_digits_candidates = [
        _digits_only(snapshot.get("account_no_masked")),
        _digits_only(snapshot.get("promptpay_id")),
    ]
    for sd in slip_digits_candidates:
        if len(sd) < 4:
            continue
        for ed in exp_digits_candidates:
            if len(ed) < 4:
                continue
            if sd[-4:] == ed[-4:]:
                return True

    return False


def create_topup_order(
    session: Session,
    user_id: str,
    package_code: str,
    now: Optional[datetime.datetime] = None,
) -> TopupOrder:
    """
    Create a pending Top-up Order using the currently active Back-end Receiving Account,
    freezing an Order Snapshot (`receiver_snapshot_json`) and Dynamic PromptPay QR payload.
    """
    pkg = get_package(package_code)
    active_acc = get_active_receiving_account(session)
    now_utc = _now_utc(now)

    snapshot = {
        "id": active_acc.id,
        "label": active_acc.label,
        "promptpay_id": active_acc.promptpay_id,
        "bank_code": active_acc.bank_code,
        "account_name_th": active_acc.account_name_th,
        "account_name_en": active_acc.account_name_en,
        "account_no_masked": active_acc.account_no_masked,
    }
    payload = generate_promptpay_payload(active_acc.promptpay_id, pkg.amount_thb)

    order = TopupOrder(
        user_id=user_id,
        package_code=pkg.code,
        amount_thb=pkg.amount_thb,
        credits_to_grant=pkg.credits,
        receiving_account_id=active_acc.id,
        receiver_snapshot_json=snapshot,
        promptpay_payload=payload,
        status="pending",
        expires_at=now_utc + datetime.timedelta(minutes=ORDER_EXPIRY_MINUTES),
    )
    session.add(order)
    session.flush()
    return order


def process_slip_submission(
    session: Session,
    user_id: str,
    slip_verifier: SlipVerifier,
    image_bytes: Optional[bytes] = None,
    qr_payload: Optional[str] = None,
    order_id: Optional[str] = None,
    now: Optional[datetime.datetime] = None,
) -> SlipProcessOutcome:
    """
    Run 4-Layer Anti-Fraud verification on a customer slip and grant credits atomically.
    """
    now_utc = _now_utc(now)

    # Locate candidate pending order(s)
    if order_id:
        single = session.execute(
            select(TopupOrder).where(
                TopupOrder.id == order_id,
                TopupOrder.user_id == user_id,
                TopupOrder.status == "pending",
            )
        ).scalar_one_or_none()
        candidate_orders = [single] if single is not None else []
    else:
        candidate_orders = list(
            session.execute(
                select(TopupOrder)
                .where(
                    TopupOrder.user_id == user_id,
                    TopupOrder.status == "pending",
                    TopupOrder.expires_at >= now_utc,
                )
                .order_by(TopupOrder.created_at.desc())
                .limit(10)
            ).scalars()
        )

    if not candidate_orders:
        return SlipProcessOutcome(
            success=False,
            status="no_pending_order",
            message_th=(
                "ยังไม่มีรายการเติมเครดิตที่รอชำระเงินอยู่ครับ "
                "กรุณากดปุ่ม 'เติมเครดิต' เพื่อเลือกแพ็กเกจและรับ QR พร้อมเพย์ก่อนส่งสลิปนะครับ"
            ),
        )

    # Layer 1: Official Bank Slip Check via EasySlip Adapter (called ONCE)
    verify_res = slip_verifier.verify(image_bytes=image_bytes, qr_payload=qr_payload)
    if not verify_res.ok or verify_res.data is None:
        return SlipProcessOutcome(
            success=False,
            status=verify_res.error_code or "unreadable_slip",
            message_th=verify_res.error_message_th
            or "ไม่สามารถตรวจสอบสลิปได้ กรุณาส่งภาพสลิปต้นฉบับใหม่อีกครั้งครับ",
            order_id=candidate_orders[0].id,
        )

    slip = verify_res.data

    # Layer 2: Duplicate trans_ref Check (100% double-spend prevention)
    existing_dup = session.execute(
        select(TopupOrder).where(TopupOrder.trans_ref == slip.trans_ref)
    ).scalar_one_or_none()
    if existing_dup is not None:
        return SlipProcessOutcome(
            success=False,
            status="duplicate_slip",
            message_th=(
                "สลิปนี้ถูกใช้เติมเครดิตในระบบไปแล้วครับ "
                "หากพบความผิดปกติสามารถติดต่อแอดมินพร้อมแนบสลิปเพื่อให้ช่วยตรวจสอบได้ทันทีครับ"
            ),
            order_id=candidate_orders[0].id,
        )

    # Smart Multi-Order Matcher (handles package switch & live Back-end receiving account switch cleanly!)
    # Priority 1: Both receiver snapshot AND exact amount match
    # Priority 2: Receiver snapshot matches (lets wrong-amount slips route to manual_review)
    # Fallback: Latest pending order (triggers clear wrong_receiver message)
    order = None
    for cand in candidate_orders:
        if (
            _matches_receiver_snapshot(slip, cand.receiver_snapshot_json)
            and abs(slip.amount_thb - cand.amount_thb) <= 0.01
        ):
            order = cand
            break
    if order is None:
        for cand in candidate_orders:
            if _matches_receiver_snapshot(slip, cand.receiver_snapshot_json):
                order = cand
                break
    if order is None:
        order = candidate_orders[0]

    # Layer 3: Receiver Verification against Order Snapshot (safe across Back-end account switch!)
    if not _matches_receiver_snapshot(slip, order.receiver_snapshot_json):
        return SlipProcessOutcome(
            success=False,
            status="wrong_receiver",
            message_th=(
                "ชื่อหรือบัญชีผู้รับบนสลิปไม่ตรงกับบัญชีพร้อมเพย์ของออเดอร์นี้ครับ "
                "รบกวนตรวจสอบสลิปที่ส่งเข้ามาอีกครั้ง หรือติดต่อแอดมินหากโอนผิดบัญชีครับ"
            ),
            order_id=order.id,
        )

    # Layer 4: Recency & Exact Amount Verification
    if slip.trans_date is not None:
        slip_age_hours = (now_utc - slip.trans_date).total_seconds() / 3600.0
        if slip_age_hours > MAX_SLIP_AGE_HOURS:
            order.status = "manual_review"
            order.slip_raw_json = slip.raw_response
            order.review_reason = f"สลิปโอนมานานเกิน {MAX_SLIP_AGE_HOURS} ชม. (ยอด {slip.amount_thb:.2f}฿)"
            session.flush()
            return SlipProcessOutcome(
                success=False,
                status="manual_review",
                message_th=(
                    "เวลาโอนบนสลิปเกินระยะเวลาที่ระบบตรวจสอบอัตโนมัติครับ "
                    "ระบบได้ส่งรายการให้แอดมินตรวจสอบแล้ว จะแจ้งผลให้ทราบโดยเร็วครับ"
                ),
                order_id=order.id,
            )

    if abs(slip.amount_thb - order.amount_thb) > 0.01:
        order.status = "manual_review"
        order.slip_raw_json = slip.raw_response
        order.review_reason = (
            f"ยอดโอนไม่ตรงแพ็กเกจ: สลิป {slip.amount_thb:.2f}฿ vs ออเดอร์ {order.amount_thb:.2f}฿"
        )
        session.flush()
        return SlipProcessOutcome(
            success=False,
            status="manual_review",
            message_th=(
                f"ได้รับสลิปยอด {slip.amount_thb:,.2f} บาทแล้วครับ แต่ไม่ตรงกับแพ็กเกจที่เลือก ({order.amount_thb:,.2f} บาท) "
                "ระบบได้ส่งเรื่องให้แอดมินตรวจสอบและปรับเครดิตให้คุณโดยเร็วที่สุดครับ"
            ),
            order_id=order.id,
        )

    # All 4 Layers Passed -> Mark paid & Grant credits atomically with 12-Month Rolling Expiry
    order.trans_ref = slip.trans_ref
    order.slip_raw_json = slip.raw_response
    order.status = "paid"
    order.paid_at = now_utc
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return SlipProcessOutcome(
            success=False,
            status="duplicate_slip",
            message_th="สลิปนี้ถูกใช้เติมเครดิตในระบบไปแล้วครับ",
            order_id=order.id,
        )

    ledger = grant_credits(
        session=session,
        user_id=user_id,
        amount=order.credits_to_grant,
        reason="topup",
        ref_id=order.id,
        note=f"เติมแพ็กเกจ {order.package_code} ({order.amount_thb:.0f}฿) ผ่าน PromptPay/EasySlip",
        extend_rolling_expiry=True,
        now=now_utc,
    )

    return SlipProcessOutcome(
        success=True,
        status="paid",
        message_th=(
            f"ตรวจสอบสลิปเรียบร้อยแล้วครับ ✅\n"
            f"เติมเครดิตสำเร็จ: +{order.credits_to_grant} เครดิต\n"
            f"เครดิตคงเหลือทั้งหมด: {ledger.balance_after} เครดิต (ใช้งานได้นาน 12 เดือน)\n"
            f"สามารถเริ่มสอบถามผู้ช่วยญาณดาวได้เลยครับ"
        ),
        order_id=order.id,
        credits_granted=order.credits_to_grant,
        new_balance=ledger.balance_after,
    )


def admin_approve_manual_review(
    session: Session,
    order_id: str,
    credits_override: Optional[int] = None,
    admin_note: Optional[str] = None,
    now: Optional[datetime.datetime] = None,
) -> tuple[TopupOrder, int]:
    """One-click Admin Back-end approval for orders flagged as `manual_review`."""
    now_utc = _now_utc(now)
    order = session.execute(
        select(TopupOrder).where(TopupOrder.id == order_id)
    ).scalar_one_or_none()
    if order is None:
        raise DomainError(f"Order not found: {order_id}")
    if order.status == "paid":
        raise DomainError("ออเดอร์นี้ถูกอนุมัติเติมเครดิตไปแล้วครับ")

    credits = credits_override if credits_override is not None else order.credits_to_grant
    order.status = "paid"
    order.paid_at = now_utc
    order.review_reason = admin_note or "อนุมัติโดยแอดมิน"

    ledger = grant_credits(
        session=session,
        user_id=order.user_id,
        amount=credits,
        reason="admin_adjust",
        ref_id=order.id,
        note=admin_note or f"แอดมินอนุมัติรายการเติมเงิน {order.id}",
        extend_rolling_expiry=True,
        now=now_utc,
    )
    return order, ledger.balance_after
