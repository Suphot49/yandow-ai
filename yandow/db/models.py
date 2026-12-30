"""
SQLAlchemy 2.0 ORM Models for YANDOW AI (ญาณดาว).

Designed to run seamlessly on Supabase PostgreSQL in production and SQLite
in local development / pytest without schema drift.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    line_user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    active_profile_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    credit_balance: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    credit_expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    free_hook_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pdpa_consent_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Lightweight LINE conversation state machine
    conversation_state: Mapped[str] = mapped_column(String(40), default="idle", nullable=False)
    pending_service_type: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    pending_consultation_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    pending_question_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pending_draft_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    state_updated_at: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    bot_paused_until: Mapped[Optional[datetime.datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    profiles: Mapped[list["Profile"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    ledger_entries: Mapped[list["CreditLedger"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    topup_orders: Mapped[list["TopupOrder"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    gender: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    birth_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    birth_time: Mapped[Optional[datetime.time]] = mapped_column(Time, nullable=True)
    birth_time_known: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    birth_province: Mapped[str] = mapped_column(String(80), default="กรุงเทพมหานคร", nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)

    # Cached 3-system Natal Chart JSON
    natal_chart_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    birth_edit_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Layer B: Rolling Client Context Summary (~150-250 words)
    context_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )

    user: Mapped["User"] = relationship(back_populates="profiles")
    consultations: Mapped[list["Consultation"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    chat_messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )
    reports: Mapped[list["Report"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class CreditLedger(Base):
    """Append-only immutable ledger of all credit additions & deductions."""

    __tablename__ = "credit_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    delta: Mapped[int] = mapped_column(Integer, nullable=False)  # +topup / -deduct
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(40), nullable=False)
    ref_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="ledger_entries")


class ReceivingAccount(Base):
    """
    Back-end configurable receiving bank / PromptPay account.
    Allows switching the active receiving account live without redeploying code.
    """

    __tablename__ = "receiving_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    promptpay_id: Mapped[str] = mapped_column(String(32), nullable=False)  # mobile / tax_id / ewallet
    bank_code: Mapped[str] = mapped_column(String(16), nullable=False)  # e.g. KBANK, SCB, BBL, KTB
    account_name_th: Mapped[str] = mapped_column(String(140), nullable=False)
    account_name_en: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    account_no_masked: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # e.g. xxx-x-x1234-x
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True, nullable=False)

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False
    )


class TopupOrder(Base):
    """
    Top-up order with an immutable snapshot of the receiving account assigned
    at QR generation time (`receiver_snapshot_json`) and UNIQUE `trans_ref`
    for 100% duplicate-slip prevention.
    """

    __tablename__ = "topup_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    package_code: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_thb: Mapped[float] = mapped_column(Float, nullable=False)
    credits_to_grant: Mapped[int] = mapped_column(Integer, nullable=False)

    receiving_account_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("receiving_accounts.id", ondelete="SET NULL"), nullable=True
    )
    receiver_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    promptpay_payload: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str] = mapped_column(
        String(24), default="pending", index=True, nullable=False
    )  # pending, paid, manual_review, expired, cancelled
    trans_ref: Mapped[Optional[str]] = mapped_column(String(128), unique=True, nullable=True)
    slip_raw_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    review_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    paid_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="topup_orders")


class Consultation(Base):
    """Tracks each paid reading session and 49฿ follow-up entitlement."""

    __tablename__ = "consultations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    service_type: Mapped[str] = mapped_column(String(32), nullable=False)
    credits_charged: Mapped[int] = mapped_column(Integer, nullable=False)
    followups_remaining: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    followup_expires_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    profile: Mapped["Profile"] = relationship(back_populates="consultations")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="consultation", cascade="all, delete-orphan"
    )


class ChatMessage(Base):
    """Layer A: Full profile-scoped conversation log for history & continuity."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_messages_profile_created", "profile_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    consultation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("consultations.id", ondelete="SET NULL"), nullable=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # "user" / "assistant"
    content: Mapped[str] = mapped_column(Text, nullable=False)
    model_used: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    profile: Mapped["Profile"] = relationship(back_populates="chat_messages")
    consultation: Mapped[Optional["Consultation"]] = relationship(back_populates="messages")


class Report(Base):
    """Stores generated 199฿ Deep Report PDF metadata & storage reference."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("profiles.id", ondelete="CASCADE"), index=True, nullable=False
    )
    consultation_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("consultations.id", ondelete="SET NULL"), nullable=True
    )
    target_year_be: Mapped[int] = mapped_column(Integer, nullable=False)
    pdf_storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    report_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    profile: Mapped["Profile"] = relationship(back_populates="reports")
