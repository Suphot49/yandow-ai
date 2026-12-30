"""
Repository & Domain Operations for YANDOW AI (ญาณดาว).

Enforces core business invariants at the database transaction layer:
  - Max 5 profiles per LINE user (Multi-Profile)
  - 12-Month Rolling Credit Expiry (365 days from latest top-up)
  - Atomic credit deduction & append-only CreditLedger audit log
  - Dynamic Back-end Receiving Account switcher (single active account)
  - Profile-scoped chat history & PDPA deletion rights
"""

from __future__ import annotations

import datetime
from typing import Any, Optional

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from yandow.db.models import (
    ChatMessage,
    Consultation,
    CreditLedger,
    Profile,
    ReceivingAccount,
    Report,
    User,
)
from yandow.engine import BirthProfileInput, build_natal_chart

MAX_PROFILES_PER_USER = 5
FREE_BIRTH_EDITS_PER_PROFILE = 2
PAID_BIRTH_EDIT_COST = 29
CREDIT_ROLLING_DAYS = 365
FOLLOWUP_VALID_HOURS = 24


class DomainError(Exception):
    """Base business rule violation."""


class InsufficientCreditsError(DomainError):
    pass


class ProfileLimitExceededError(DomainError):
    pass


class NoActiveReceivingAccountError(DomainError):
    pass


def _ensure_utc(dt: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def _now_utc(now: Optional[datetime.datetime] = None) -> datetime.datetime:
    return _ensure_utc(now) or datetime.datetime.now(datetime.timezone.utc)


def _lock_user(session: Session, user_id: str) -> User:
    stmt = select(User).where(User.id == user_id)
    # Row-level locking on PostgreSQL (SQLite handles serialization at DB level)
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    user = session.execute(stmt).scalar_one_or_none()
    if user is None:
        raise DomainError(f"User not found: {user_id}")
    return user


# ---------------------------------------------------------------------------
# Users & Multi-Profile (Max 5 per LINE user)
# ---------------------------------------------------------------------------


def get_or_create_user(
    session: Session,
    line_user_id: str,
    display_name: Optional[str] = None,
) -> User:
    user = session.execute(
        select(User).where(User.line_user_id == line_user_id)
    ).scalar_one_or_none()
    if user is None:
        user = User(line_user_id=line_user_id, display_name=display_name)
        session.add(user)
        session.flush()
    elif display_name and user.display_name != display_name:
        user.display_name = display_name
    return user


def record_pdpa_consent(
    session: Session,
    user_id: str,
    now: Optional[datetime.datetime] = None,
) -> User:
    user = _lock_user(session, user_id)
    if user.pdpa_consent_at is None:
        user.pdpa_consent_at = _now_utc(now)
    return user


def list_profiles(session: Session, user_id: str) -> list[Profile]:
    return list(
        session.execute(
            select(Profile)
            .where(Profile.user_id == user_id)
            .order_by(Profile.is_primary.desc(), Profile.created_at.asc())
        ).scalars()
    )


def create_profile(
    session: Session,
    user_id: str,
    birth_input: BirthProfileInput,
    set_as_active: bool = True,
) -> Profile:
    user = _lock_user(session, user_id)
    existing = list_profiles(session, user_id)
    if len(existing) >= MAX_PROFILES_PER_USER:
        raise ProfileLimitExceededError(
            f"บันทึกโปรไฟล์ดวงได้สูงสุด {MAX_PROFILES_PER_USER} โปรไฟล์ต่อบัญชี LINE ครับ"
        )

    natal_chart = build_natal_chart(birth_input)
    loc = natal_chart["thai_zodiac"]["birth_location"]
    is_primary = len(existing) == 0

    profile = Profile(
        user_id=user.id,
        label=birth_input.label.strip(),
        is_primary=is_primary,
        gender=natal_chart["birth_input"]["gender"],
        birth_date=birth_input.birth_date,
        birth_time=birth_input.birth_time if birth_input.birth_time_known else None,
        birth_time_known=birth_input.birth_time_known,
        birth_province=loc["province_th"],
        lat=loc["lat"],
        lng=loc["lng"],
        natal_chart_json=natal_chart,
    )
    session.add(profile)
    session.flush()

    if set_as_active or user.active_profile_id is None:
        user.active_profile_id = profile.id

    return profile


def update_profile(
    session: Session,
    user_id: str,
    profile_id: str,
    birth_input: BirthProfileInput,
    now: Optional[datetime.datetime] = None,
) -> tuple[Profile, bool, int]:
    """
    Update an existing profile's label and/or birth data.
      - Label-only change: ALWAYS free (0 credits, does not consume edit quota).
      - Birth-data change (date, time, time_known, gender, province):
        * First 2 edits per profile: FREE (0 credits).
        * 3rd edit onward: deducts PAID_BIRTH_EDIT_COST (29 credits) atomically.
    Returns `(profile, birth_changed, credits_charged)`.
    """
    _lock_user(session, user_id)
    profile = session.execute(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user_id)
    ).scalar_one_or_none()
    if profile is None:
        raise DomainError("ไม่พบโปรไฟล์ดวงที่ต้องการแก้ไขครับ")

    new_label = birth_input.label.strip()
    new_time = birth_input.birth_time if birth_input.birth_time_known else None
    new_time_known = bool(birth_input.birth_time_known and new_time is not None)
    new_gender = (birth_input.gender or "").strip().lower() or None
    old_gender = (profile.gender or "").strip().lower() or None
    new_province = birth_input.birth_province.strip()

    birth_changed = (
        profile.birth_date != birth_input.birth_date
        or profile.birth_time != new_time
        or bool(profile.birth_time_known) != new_time_known
        or old_gender != new_gender
        or profile.birth_province != new_province
    )

    if not birth_changed:
        profile.label = new_label
        chart_copy = dict(profile.natal_chart_json or {})
        if "birth_input" in chart_copy and isinstance(chart_copy["birth_input"], dict):
            bi_copy = dict(chart_copy["birth_input"])
            bi_copy["label"] = new_label
            chart_copy["birth_input"] = bi_copy
            profile.natal_chart_json = chart_copy
        session.flush()
        return profile, False, 0

    # Validate & compute new 3-system natal chart BEFORE charging credits!
    natal_chart = build_natal_chart(
        BirthProfileInput(
            label=new_label,
            birth_date=birth_input.birth_date,
            birth_time=new_time,
            birth_time_known=new_time_known,
            gender=new_gender,
            birth_province=new_province,
        )
    )
    loc = natal_chart["thai_zodiac"]["birth_location"]

    credits_charged = 0
    if int(profile.birth_edit_count or 0) >= FREE_BIRTH_EDITS_PER_PROFILE:
        deduct_credits(
            session,
            user_id,
            PAID_BIRTH_EDIT_COST,
            reason="profile_edit_29",
            note=f"แก้ไขข้อมูลดวงชะตา {new_label} (ครั้งที่ {int(profile.birth_edit_count or 0) + 1})",
            now=now,
        )
        credits_charged = PAID_BIRTH_EDIT_COST

    profile.label = new_label
    profile.gender = natal_chart["birth_input"]["gender"]
    profile.birth_date = birth_input.birth_date
    profile.birth_time = new_time
    profile.birth_time_known = new_time_known
    profile.birth_province = loc["province_th"]
    profile.lat = loc["lat"]
    profile.lng = loc["lng"]
    profile.natal_chart_json = natal_chart
    profile.birth_edit_count = int(profile.birth_edit_count or 0) + 1
    session.flush()
    return profile, True, credits_charged


def switch_active_profile(session: Session, user_id: str, profile_id: str) -> Profile:
    user = _lock_user(session, user_id)
    profile = session.execute(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user_id)
    ).scalar_one_or_none()
    if profile is None:
        raise DomainError("ไม่พบโปรไฟล์ดวงที่เลือกครับ")
    user.active_profile_id = profile.id
    return profile


def get_active_profile(session: Session, user_id: str) -> Optional[Profile]:
    user = session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or not user.active_profile_id:
        return None
    return session.execute(
        select(Profile).where(
            Profile.id == user.active_profile_id, Profile.user_id == user_id
        )
    ).scalar_one_or_none()


def can_claim_free_hook(session: Session, user_id: str, profile_id: str) -> bool:
    """Free Hook card is strictly limited to 1x on the user's PRIMARY profile."""
    user = session.execute(select(User).where(User.id == user_id)).scalar_one_or_none()
    if user is None or user.free_hook_used:
        return False
    profile = session.execute(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user_id)
    ).scalar_one_or_none()
    return bool(profile and profile.is_primary)


def mark_free_hook_used(session: Session, user_id: str) -> None:
    user = _lock_user(session, user_id)
    user.free_hook_used = True


# ---------------------------------------------------------------------------
# PDPA Deletion Controls
# ---------------------------------------------------------------------------


def delete_profile_chat_history(session: Session, user_id: str, profile_id: str) -> int:
    """PDPA right: erase all chat history & Layer B context summary for a profile."""
    profile = session.execute(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user_id)
    ).scalar_one_or_none()
    if profile is None:
        raise DomainError("ไม่พบโปรไฟล์ดวงที่ต้องการลบประวัติครับ")

    res = session.execute(
        delete(ChatMessage).where(
            ChatMessage.user_id == user_id,
            ChatMessage.profile_id == profile_id,
        )
    )
    profile.context_summary = None
    return int(res.rowcount or 0)


def delete_profile(session: Session, user_id: str, profile_id: str) -> None:
    """PDPA right: permanently delete a profile and its cascaded consultations/chats/reports."""
    user = _lock_user(session, user_id)
    profile = session.execute(
        select(Profile).where(Profile.id == profile_id, Profile.user_id == user_id)
    ).scalar_one_or_none()
    if profile is None:
        raise DomainError("ไม่พบโปรไฟล์ดวงที่ต้องการลบครับ")

    session.delete(profile)
    session.flush()

    if user.active_profile_id == profile_id:
        remaining = list_profiles(session, user_id)
        user.active_profile_id = remaining[0].id if remaining else None


# ---------------------------------------------------------------------------
# Credit Ledger & 12-Month Rolling Expiry
# ---------------------------------------------------------------------------


def _apply_lazy_expiry_if_needed(
    session: Session,
    user: User,
    now_utc: datetime.datetime,
) -> bool:
    """If user has positive balance past credit_expires_at, expire it cleanly in ledger."""
    exp = _ensure_utc(user.credit_expires_at)
    if user.credit_balance > 0 and exp is not None and now_utc >= exp:
        expired_amount = user.credit_balance
        user.credit_balance = 0
        session.add(
            CreditLedger(
                user_id=user.id,
                delta=-expired_amount,
                balance_after=0,
                reason="expiry",
                note="เครดิตหมดอายุครบ 12 เดือน",
            )
        )
        return True
    return False


def get_effective_credit_status(
    session: Session,
    user_id: str,
    now: Optional[datetime.datetime] = None,
) -> dict[str, Any]:
    now_utc = _now_utc(now)
    user = _lock_user(session, user_id)
    expired_now = _apply_lazy_expiry_if_needed(session, user, now_utc)
    exp = _ensure_utc(user.credit_expires_at)
    days_left = max(0, (exp - now_utc).days) if (exp and user.credit_balance > 0) else 0
    return {
        "credit_balance": user.credit_balance,
        "credit_expires_at": exp.isoformat() if exp else None,
        "days_until_expiry": days_left,
        "expired_on_check": expired_now,
    }


def grant_credits(
    session: Session,
    user_id: str,
    amount: int,
    reason: str = "topup",
    ref_id: Optional[str] = None,
    note: Optional[str] = None,
    extend_rolling_expiry: bool = True,
    now: Optional[datetime.datetime] = None,
) -> CreditLedger:
    """
    Atomically add credits and extend `credit_expires_at` by 365 days (Rolling Expiry).
    """
    if amount <= 0:
        raise ValueError("Credit grant amount must be positive.")

    now_utc = _now_utc(now)
    user = _lock_user(session, user_id)
    _apply_lazy_expiry_if_needed(session, user, now_utc)

    user.credit_balance += amount
    if extend_rolling_expiry or user.credit_expires_at is None:
        user.credit_expires_at = now_utc + datetime.timedelta(days=CREDIT_ROLLING_DAYS)

    entry = CreditLedger(
        user_id=user.id,
        delta=amount,
        balance_after=user.credit_balance,
        reason=reason,
        ref_id=ref_id,
        note=note,
    )
    session.add(entry)
    session.flush()
    return entry


def deduct_credits(
    session: Session,
    user_id: str,
    cost: int,
    reason: str,
    ref_id: Optional[str] = None,
    note: Optional[str] = None,
    now: Optional[datetime.datetime] = None,
) -> CreditLedger:
    """
    Atomically deduct credits after verifying balance & 12-month expiry.
    """
    if cost < 0:
        raise ValueError("Cost cannot be negative.")

    now_utc = _now_utc(now)
    user = _lock_user(session, user_id)
    _apply_lazy_expiry_if_needed(session, user, now_utc)

    if user.credit_balance < cost:
        raise InsufficientCreditsError(
            f"เครดิตคงเหลือไม่เพียงพอ (คงเหลือ {user.credit_balance} เครดิต ต้องการ {cost} เครดิต)"
        )

    user.credit_balance -= cost
    entry = CreditLedger(
        user_id=user.id,
        delta=-cost,
        balance_after=user.credit_balance,
        reason=reason,
        ref_id=ref_id,
        note=note,
    )
    session.add(entry)
    session.flush()
    return entry


def find_users_expiring_within(
    session: Session,
    days_ahead: int,
    now: Optional[datetime.datetime] = None,
) -> list[User]:
    """Find users with active credits expiring within `days_ahead` (e.g., 30 or 7 days)."""
    now_utc = _now_utc(now)
    cutoff = now_utc + datetime.timedelta(days=days_ahead)
    return list(
        session.execute(
            select(User).where(
                User.credit_balance > 0,
                User.credit_expires_at.is_not(None),
                User.credit_expires_at > now_utc,
                User.credit_expires_at <= cutoff,
            )
        ).scalars()
    )


# ---------------------------------------------------------------------------
# Dynamic Back-End Receiving Account Management
# ---------------------------------------------------------------------------


def create_receiving_account(
    session: Session,
    label: str,
    promptpay_id: str,
    bank_code: str,
    account_name_th: str,
    account_name_en: Optional[str] = None,
    account_no_masked: Optional[str] = None,
    activate: bool = False,
) -> ReceivingAccount:
    if activate:
        session.execute(update(ReceivingAccount).values(is_active=False))

    acc = ReceivingAccount(
        label=label.strip(),
        promptpay_id=promptpay_id.strip(),
        bank_code=bank_code.strip().upper(),
        account_name_th=account_name_th.strip(),
        account_name_en=account_name_en.strip() if account_name_en else None,
        account_no_masked=account_no_masked.strip() if account_no_masked else None,
        is_active=activate,
    )
    session.add(acc)
    session.flush()
    return acc


def set_active_receiving_account(session: Session, account_id: str) -> ReceivingAccount:
    """Switch the active receiving account live from the Back-end without redeploying."""
    target = session.execute(
        select(ReceivingAccount).where(ReceivingAccount.id == account_id)
    ).scalar_one_or_none()
    if target is None:
        raise DomainError(f"Receiving account not found: {account_id}")

    session.execute(update(ReceivingAccount).values(is_active=False))
    target.is_active = True
    session.flush()
    return target


def get_active_receiving_account(session: Session) -> ReceivingAccount:
    acc = session.execute(
        select(ReceivingAccount).where(ReceivingAccount.is_active.is_(True))
    ).scalar_one_or_none()
    if acc is None:
        raise NoActiveReceivingAccountError(
            "ยังไม่ได้ตั้งค่าบัญชีรับโอนหลักในระบบ Back-end ครับ"
        )
    return acc


def list_receiving_accounts(session: Session) -> list[ReceivingAccount]:
    return list(
        session.execute(
            select(ReceivingAccount).order_by(
                ReceivingAccount.is_active.desc(), ReceivingAccount.created_at.desc()
            )
        ).scalars()
    )


# ---------------------------------------------------------------------------
# Consultations, 49 THB Follow-Up & Profile-Scoped Chat History
# ---------------------------------------------------------------------------


def create_consultation(
    session: Session,
    user_id: str,
    profile_id: str,
    service_type: str,
    credits_charged: int,
    now: Optional[datetime.datetime] = None,
) -> Consultation:
    now_utc = _now_utc(now)
    followups = 1 if service_type == "deep_49" else 0
    followup_exp = (
        now_utc + datetime.timedelta(hours=FOLLOWUP_VALID_HOURS)
        if followups > 0
        else None
    )
    c = Consultation(
        user_id=user_id,
        profile_id=profile_id,
        service_type=service_type,
        credits_charged=credits_charged,
        followups_remaining=followups,
        followup_expires_at=followup_exp,
    )
    session.add(c)
    session.flush()
    return c


def consume_followup_entitlement(
    session: Session,
    user_id: str,
    consultation_id: str,
    now: Optional[datetime.datetime] = None,
) -> Consultation:
    now_utc = _now_utc(now)
    c = session.execute(
        select(Consultation).where(
            Consultation.id == consultation_id,
            Consultation.user_id == user_id,
        )
    ).scalar_one_or_none()
    if c is None:
        raise DomainError("ไม่พบรายการคำปรึกษาเดิมครับ")
    if c.followups_remaining <= 0:
        raise DomainError("ใช้สิทธิ์ถามต่อยอดครบแล้วครับ")
    exp = _ensure_utc(c.followup_expires_at)
    if exp is not None and now_utc > exp:
        raise DomainError("สิทธิ์ถามต่อยอดเกินระยะเวลา 24 ชั่วโมงแล้วครับ")

    c.followups_remaining -= 1
    session.flush()
    return c


def log_chat_turn(
    session: Session,
    user_id: str,
    profile_id: str,
    consultation_id: Optional[str],
    user_text: str,
    assistant_text: str,
    model_used: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
) -> tuple[ChatMessage, ChatMessage]:
    m_user = ChatMessage(
        user_id=user_id,
        profile_id=profile_id,
        consultation_id=consultation_id,
        role="user",
        content=user_text,
    )
    m_asst = ChatMessage(
        user_id=user_id,
        profile_id=profile_id,
        consultation_id=consultation_id,
        role="assistant",
        content=assistant_text,
        model_used=model_used,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
    )
    session.add_all([m_user, m_asst])
    session.flush()
    return m_user, m_asst


def get_recent_profile_messages(
    session: Session,
    profile_id: str,
    limit: int = 6,
) -> list[dict[str, str]]:
    """Return strictly profile-scoped recent messages in chronological order."""
    rows = list(
        session.execute(
            select(ChatMessage)
            .where(ChatMessage.profile_id == profile_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        ).scalars()
    )
    rows.reverse()
    return [{"role": r.role, "content": r.content} for r in rows]


def save_report_record(
    session: Session,
    user_id: str,
    profile_id: str,
    consultation_id: Optional[str],
    target_year_be: int,
    pdf_storage_path: str,
    report_json: Optional[dict[str, Any]] = None,
) -> Report:
    rep = Report(
        user_id=user_id,
        profile_id=profile_id,
        consultation_id=consultation_id,
        target_year_be=target_year_be,
        pdf_storage_path=pdf_storage_path,
        report_json=report_json,
    )
    session.add(rep)
    session.flush()
    return rep
