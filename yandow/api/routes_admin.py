"""Admin Back-end REST APIs (`/api/admin/*`) for YANDOW AI (ญาณดาว)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from yandow.api.deps import AppContainer, get_container, require_admin
from yandow.db import (
    ChatMessage,
    TopupOrder,
    User,
    session_scope,
)
from yandow.db.repository import (
    DomainError,
    create_receiving_account,
    find_users_expiring_within,
    list_receiving_accounts,
    set_active_receiving_account,
)
from yandow.payment import admin_approve_manual_review

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin Back-end"],
    dependencies=[Depends(require_admin)],
)


class CreateReceivingAccountRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=100)
    promptpay_id: str = Field(..., min_length=10, max_length=32)
    bank_code: str = Field(..., min_length=2, max_length=16)
    account_name_th: str = Field(..., min_length=2, max_length=140)
    account_name_en: Optional[str] = None
    account_no_masked: Optional[str] = None
    activate: bool = True


class ApproveOrderRequest(BaseModel):
    credits_override: Optional[int] = Field(default=None, ge=1)
    admin_note: Optional[str] = None


@router.get("/overview")
def admin_overview(container: AppContainer = Depends(get_container)):
    with session_scope(container.session_factory) as s:
        total_users = s.execute(select(func.count(User.id))).scalar() or 0
        paid_revenue = (
            s.execute(
                select(func.coalesce(func.sum(TopupOrder.amount_thb), 0.0)).where(
                    TopupOrder.status == "paid"
                )
            ).scalar()
            or 0.0
        )
        paid_orders_count = (
            s.execute(
                select(func.count(TopupOrder.id)).where(TopupOrder.status == "paid")
            ).scalar()
            or 0
        )
        manual_review_count = (
            s.execute(
                select(func.count(TopupOrder.id)).where(
                    TopupOrder.status == "manual_review"
                )
            ).scalar()
            or 0
        )
        tokens_in = (
            s.execute(
                select(func.coalesce(func.sum(ChatMessage.tokens_in), 0))
            ).scalar()
            or 0
        )
        tokens_out = (
            s.execute(
                select(func.coalesce(func.sum(ChatMessage.tokens_out), 0))
            ).scalar()
            or 0
        )

        return {
            "total_users": int(total_users),
            "paid_orders_count": int(paid_orders_count),
            "paid_revenue_thb": float(paid_revenue),
            "manual_review_count": int(manual_review_count),
            "ai_tokens_in": int(tokens_in),
            "ai_tokens_out": int(tokens_out),
        }


@router.get("/receiving-accounts")
def admin_list_receiving_accounts(container: AppContainer = Depends(get_container)):
    with session_scope(container.session_factory) as s:
        accs = list_receiving_accounts(s)
        return {
            "accounts": [
                {
                    "id": a.id,
                    "label": a.label,
                    "promptpay_id": a.promptpay_id,
                    "bank_code": a.bank_code,
                    "account_name_th": a.account_name_th,
                    "account_name_en": a.account_name_en,
                    "account_no_masked": a.account_no_masked,
                    "is_active": a.is_active,
                    "updated_at": a.updated_at.isoformat(),
                }
                for a in accs
            ]
        }


@router.post("/receiving-accounts")
def admin_create_receiving_account(
    body: CreateReceivingAccountRequest,
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        acc = create_receiving_account(
            session=s,
            label=body.label,
            promptpay_id=body.promptpay_id,
            bank_code=body.bank_code,
            account_name_th=body.account_name_th,
            account_name_en=body.account_name_en,
            account_no_masked=body.account_no_masked,
            activate=body.activate,
        )
        return {
            "id": acc.id,
            "label": acc.label,
            "is_active": acc.is_active,
        }


@router.post("/receiving-accounts/{account_id}/activate")
def admin_activate_receiving_account(
    account_id: str,
    container: AppContainer = Depends(get_container),
):
    """Switch active receiving bank/PromptPay account live without code redeploy."""
    with session_scope(container.session_factory) as s:
        try:
            acc = set_active_receiving_account(s, account_id)
        except DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {
            "id": acc.id,
            "label": acc.label,
            "promptpay_id": acc.promptpay_id,
            "is_active": acc.is_active,
        }


@router.get("/orders/manual-review")
def admin_list_manual_review_orders(container: AppContainer = Depends(get_container)):
    with session_scope(container.session_factory) as s:
        orders = list(
            s.execute(
                select(TopupOrder)
                .where(TopupOrder.status == "manual_review")
                .order_by(TopupOrder.created_at.desc())
                .limit(50)
            ).scalars()
        )
        return {
            "orders": [
                {
                    "order_id": o.id,
                    "user_id": o.user_id,
                    "package_code": o.package_code,
                    "amount_thb": o.amount_thb,
                    "credits_to_grant": o.credits_to_grant,
                    "review_reason": o.review_reason,
                    "receiver_snapshot": o.receiver_snapshot_json,
                    "created_at": o.created_at.isoformat(),
                }
                for o in orders
            ]
        }


@router.post("/orders/{order_id}/approve")
def admin_approve_order(
    order_id: str,
    body: ApproveOrderRequest,
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        try:
            order, new_balance = admin_approve_manual_review(
                session=s,
                order_id=order_id,
                credits_override=body.credits_override,
                admin_note=body.admin_note,
            )
        except DomainError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {
            "order_id": order.id,
            "status": order.status,
            "new_balance": new_balance,
        }


@router.get("/credits/expiring")
def admin_list_expiring_credits(
    days: int = Query(default=30, ge=1, le=90),
    container: AppContainer = Depends(get_container),
):
    with session_scope(container.session_factory) as s:
        users = find_users_expiring_within(s, days_ahead=days)
        return {
            "days_ahead": days,
            "users": [
                {
                    "user_id": u.id,
                    "line_user_id": u.line_user_id,
                    "display_name": u.display_name,
                    "credit_balance": u.credit_balance,
                    "credit_expires_at": u.credit_expires_at.isoformat()
                    if u.credit_expires_at
                    else None,
                }
                for u in users
            ],
        }
