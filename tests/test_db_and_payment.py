"""
Verification Tests for Step 4:
  - EMVCo Dynamic PromptPay QR Payload (CRC-16) & PNG rendering
  - Multi-Profile (max 5), Free Hook restriction, and PDPA deletion
  - 12-Month Rolling Credit Expiry & atomic CreditLedger
  - Live Back-end Receiving Account Switch + Order Snapshot verification
  - 4-Layer Anti-Fraud Slip Processing (EasySlip Adapter, duplicate slip, wrong receiver, manual review)
  - 49 THB 1x Follow-up entitlement
"""

import datetime
from typing import Optional

import pytest

from yandow.db import (
    create_db_engine,
    create_session_factory,
    init_db,
    session_scope,
)
from yandow.db.repository import (
    DomainError,
    InsufficientCreditsError,
    ProfileLimitExceededError,
    can_claim_free_hook,
    consume_followup_entitlement,
    create_consultation,
    create_profile,
    create_receiving_account,
    deduct_credits,
    delete_profile,
    delete_profile_chat_history,
    find_users_expiring_within,
    get_active_profile,
    get_active_receiving_account,
    get_effective_credit_status,
    get_or_create_user,
    get_recent_profile_messages,
    grant_credits,
    log_chat_turn,
    mark_free_hook_used,
    set_active_receiving_account,
    switch_active_profile,
)
from yandow.engine import BirthProfileInput
from yandow.payment import (
    SlipVerificationResult,
    SlipVerifier,
    VerifiedSlipData,
    admin_approve_manual_review,
    crc16_ccitt_false,
    create_topup_order,
    generate_promptpay_payload,
    process_slip_submission,
    render_promptpay_qr_png_bytes,
)


class FakeSlipVerifier(SlipVerifier):
    def __init__(self, result: SlipVerificationResult) -> None:
        self._result = result

    def verify(
        self,
        image_bytes: Optional[bytes] = None,
        qr_payload: Optional[str] = None,
        filename: str = "slip.jpg",
    ) -> SlipVerificationResult:
        return self._result


@pytest.fixture()
def session_factory(tmp_path):
    db_file = tmp_path / "test_yandow.sqlite"
    engine = create_db_engine(f"sqlite:///{db_file}")
    init_db(engine)
    sf = create_session_factory(engine)
    yield sf
    engine.dispose()


def test_emvco_promptpay_dynamic_qr_and_crc16():
    # Mobile PromptPay with exact 199.00 THB
    payload_mobile = generate_promptpay_payload("081-234-5678", 199.0)
    assert payload_mobile.startswith("000201010212")  # Dynamic QR
    assert "01130066812345678" in payload_mobile
    assert "5303764" in payload_mobile  # THB
    assert "5406199.00" in payload_mobile
    assert "5802TH" in payload_mobile
    assert payload_mobile[-4:] == crc16_ccitt_false(payload_mobile[:-4])

    # 13-digit National/Tax ID
    payload_tax = generate_promptpay_payload("1-1014-00123-45-6", 49.0)
    assert "02131101400123456" in payload_tax
    assert payload_tax[-4:] == crc16_ccitt_false(payload_tax[:-4])

    # PNG rendering works cleanly
    png_bytes = render_promptpay_qr_png_bytes(payload_mobile)
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png_bytes) > 500


def test_multi_profile_cap_free_hook_and_pdpa_deletion(session_factory):
    with session_scope(session_factory) as s:
        u = get_or_create_user(s, "U_LINE_001", "คุณเอ")
        profiles = []
        for i in range(5):
            p = create_profile(
                s,
                u.id,
                BirthProfileInput(
                    label=f"ดวงที่ {i + 1}",
                    birth_date=datetime.date(1994, 5, 10 + i),
                    birth_time=datetime.time(9, 0),
                    birth_time_known=True,
                    gender="female",
                    birth_province="กรุงเทพมหานคร",
                ),
            )
            profiles.append(p)

        # 6th profile must be rejected
        with pytest.raises(ProfileLimitExceededError):
            create_profile(
                s,
                u.id,
                BirthProfileInput(
                    label="ดวงที่ 6",
                    birth_date=datetime.date(1998, 1, 1),
                    birth_time_known=False,
                ),
            )

        # Free hook allowed ONLY on primary profile (profiles[0]), NOT secondary
        assert profiles[0].is_primary is True
        assert profiles[1].is_primary is False
        assert can_claim_free_hook(s, u.id, profiles[0].id) is True
        assert can_claim_free_hook(s, u.id, profiles[1].id) is False
        mark_free_hook_used(s, u.id)
        assert can_claim_free_hook(s, u.id, profiles[0].id) is False

        # Profile-scoped chat isolation & PDPA history deletion
        switch_active_profile(s, u.id, profiles[1].id)
        assert get_active_profile(s, u.id).id == profiles[1].id

        log_chat_turn(s, u.id, profiles[0].id, None, "คำถามดวง 1", "คำตอบดวง 1", "flash")
        log_chat_turn(s, u.id, profiles[1].id, None, "คำถามดวง 2", "คำตอบดวง 2", "flash")
        profiles[1].context_summary = "- กำลังวางแผนย้ายงาน"

        assert len(get_recent_profile_messages(s, profiles[0].id)) == 2
        assert len(get_recent_profile_messages(s, profiles[1].id)) == 2

        deleted_count = delete_profile_chat_history(s, u.id, profiles[1].id)
        assert deleted_count == 2
        assert get_recent_profile_messages(s, profiles[1].id) == []
        assert profiles[1].context_summary is None
        # Primary profile chat remains untouched
        assert len(get_recent_profile_messages(s, profiles[0].id)) == 2

        # PDPA profile deletion reassigns active_profile_id cleanly
        delete_profile(s, u.id, profiles[1].id)
        assert get_active_profile(s, u.id).id == profiles[0].id


def test_rolling_12_month_credit_expiry_and_atomic_deduction(session_factory):
    t0 = datetime.datetime(2026, 1, 1, 10, 0, tzinfo=datetime.timezone.utc)
    t_day200 = t0 + datetime.timedelta(days=200)
    t_day550 = t_day200 + datetime.timedelta(days=350)  # 15 days before rolling expiry
    t_expired = t_day200 + datetime.timedelta(days=366)

    with session_scope(session_factory) as s:
        u = get_or_create_user(s, "U_LINE_002", "คุณบี")

        # Grant 105 credits at t0 -> expires t0 + 365 days
        grant_credits(s, u.id, 105, reason="topup", now=t0)
        deduct_credits(s, u.id, 49, reason="qa_deep", now=t0 + datetime.timedelta(days=5))
        assert get_effective_credit_status(s, u.id, now=t0 + datetime.timedelta(days=10))["credit_balance"] == 56

        # Insufficient credit check
        with pytest.raises(InsufficientCreditsError):
            deduct_credits(s, u.id, 199, reason="report_199", now=t0 + datetime.timedelta(days=10))

        # Top-up again at day 200 -> Rolling Expiry extends ALL credits to t_day200 + 365d
        grant_credits(s, u.id, 49, reason="topup", now=t_day200)
        status = get_effective_credit_status(s, u.id, now=t_day550)
        assert status["credit_balance"] == 105
        assert status["days_until_expiry"] == 15

        # Reminder query finds user within 30 days of expiry
        expiring_30 = find_users_expiring_within(s, days_ahead=30, now=t_day550)
        assert len(expiring_30) == 1 and expiring_30[0].id == u.id

        # Past 365 days from latest top-up -> balance expires cleanly
        expired_status = get_effective_credit_status(s, u.id, now=t_expired)
        assert expired_status["credit_balance"] == 0
        assert expired_status["expired_on_check"] is True


def test_backend_account_switch_order_snapshot_and_4_layer_antifraud(session_factory):
    now = datetime.datetime(2026, 12, 28, 7, 0, tzinfo=datetime.timezone.utc)

    with session_scope(session_factory) as s:
        u = get_or_create_user(s, "U_LINE_003", "คุณซี")

        # 1. Back-end sets Receiving Account A active
        acc_a = create_receiving_account(
            s,
            label="บัญชีหลัก กสิกร (ส่วนตัว)",
            promptpay_id="0812345678",
            bank_code="KBANK",
            account_name_th="นาย สมชาย ญาณดาว",
            account_name_en="MR SOMCHAI YANDOW",
            account_no_masked="xxx-x-x5678-x",
            activate=True,
        )
        acc_b = create_receiving_account(
            s,
            label="บัญชีบริษัท ไทยพาณิชย์",
            promptpay_id="0105569001234",
            bank_code="SCB",
            account_name_th="บจก. ญาณดาว เอไอ",
            account_name_en="YANDOW AI CO LTD",
            account_no_masked="xxx-x-x9999-x",
            activate=False,
        )
        assert get_active_receiving_account(s).id == acc_a.id

        # 2. Customer opens 199฿ order -> freezes Account A in Order Snapshot!
        order_a = create_topup_order(s, u.id, "deep_199", now=now)
        assert order_a.receiver_snapshot_json["account_name_th"] == "นาย สมชาย ญาณดาว"

        # 3. Admin switches active Back-end account to Account B WHILE customer is mid-transfer!
        set_active_receiving_account(s, acc_b.id)
        assert get_active_receiving_account(s).id == acc_b.id

        # 4. Customer submits valid slip paid to Account A -> MUST PASS via Order Snapshot!
        slip_valid_a = VerifiedSlipData(
            trans_ref="REF_20261228_0001",
            amount_thb=199.0,
            trans_date=now + datetime.timedelta(minutes=2),
            receiver_name_th="นาย สมชาย ญาณดาว",
            receiver_account_masked="xxx-x-x5678-x",
        )
        res_ok = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_valid_a)),
            image_bytes=b"fake_jpg",
            order_id=order_a.id,
            now=now + datetime.timedelta(minutes=3),
        )
        assert res_ok.success is True
        assert res_ok.status == "paid"
        assert res_ok.credits_granted == 215
        assert res_ok.new_balance == 215

        # 5. Next order created AFTER switch automatically uses Account B!
        order_b = create_topup_order(s, u.id, "starter_49", now=now + datetime.timedelta(minutes=5))
        assert order_b.receiver_snapshot_json["account_name_th"] == "บจก. ญาณดาว เอไอ"

        # 6. Anti-Fraud Layer 2: Replay same slip trans_ref -> REJECTED!
        res_dup = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_valid_a)),
            image_bytes=b"fake_jpg",
            order_id=order_b.id,
            now=now + datetime.timedelta(minutes=6),
        )
        assert res_dup.success is False
        assert res_dup.status == "duplicate_slip"

        # 7. Anti-Fraud Layer 3: Wrong receiver -> REJECTED!
        slip_wrong_rec = VerifiedSlipData(
            trans_ref="REF_20261228_0002",
            amount_thb=49.0,
            trans_date=now + datetime.timedelta(minutes=6),
            receiver_name_th="นาย แปลกหน้า ไม่รู้จัก",
            receiver_account_masked="xxx-x-x0000-x",
        )
        res_wrong = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_wrong_rec)),
            image_bytes=b"fake_jpg",
            order_id=order_b.id,
            now=now + datetime.timedelta(minutes=7),
        )
        assert res_wrong.success is False
        assert res_wrong.status == "wrong_receiver"

        # 8. Anti-Fraud Layer 4: Amount mismatch -> Routed to manual_review -> Admin 1-click approves!
        slip_mismatch = VerifiedSlipData(
            trans_ref="REF_20261228_0003",
            amount_thb=50.0,  # Overpaid by 1 THB
            trans_date=now + datetime.timedelta(minutes=7),
            receiver_name_th="บจก. ญาณดาว เอไอ",
            receiver_account_masked="xxx-x-x9999-x",
        )
        res_rev = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_mismatch)),
            image_bytes=b"fake_jpg",
            order_id=order_b.id,
            now=now + datetime.timedelta(minutes=8),
        )
        assert res_rev.success is False
        assert res_rev.status == "manual_review"

        approved_order, new_bal = admin_approve_manual_review(
            s, order_b.id, credits_override=50, admin_note="ลูกค้าโอนเกิน 1 บาท ปรับให้ 50 เครดิต"
        )
        assert approved_order.status == "paid"
        assert new_bal == 265


def test_deep_49_followup_entitlement(session_factory):
    now = datetime.datetime(2026, 12, 28, 7, 0, tzinfo=datetime.timezone.utc)
    with session_scope(session_factory) as s:
        u = get_or_create_user(s, "U_LINE_004", "คุณดี")
        p = create_profile(
            s,
            u.id,
            BirthProfileInput(
                label="ดวงของฉัน",
                birth_date=datetime.date(2004, 5, 15),
                birth_time=datetime.time(14, 3),
                birth_time_known=True,
                gender="male",
                birth_province="พระนครศรีอยุธยา",
            ),
        )
        c = create_consultation(s, u.id, p.id, "deep_49", 49, now=now)
        assert c.followups_remaining == 1

        # Consume 1st follow-up within 24h -> OK
        consume_followup_entitlement(s, u.id, c.id, now=now + datetime.timedelta(hours=2))
        assert c.followups_remaining == 0

        # 2nd follow-up -> rejected
        with pytest.raises(DomainError):
            consume_followup_entitlement(s, u.id, c.id, now=now + datetime.timedelta(hours=3))


def test_24h_qr_expiry_and_smart_multi_order_matcher_across_switch_and_package_change(session_factory):
    """
    Verifies:
      1. Pending QR orders remain valid for 24 hours (paying 12 hours later succeeds automatically).
      2. When a customer requests a 49 THB QR (Account A), admin switches to Account B,
         customer changes mind and requests a 199 THB QR (Account B), then pays EITHER QR
         via LINE chat (no explicit order_id), the smart matcher matches the exact right
         order snapshot & amount automatically!
    """
    t0 = datetime.datetime(2026, 12, 30, 3, 0, tzinfo=datetime.timezone.utc)
    with session_scope(session_factory) as s:
        u = get_or_create_user(s, "U_LINE_SMART_005", "คุณอี")
        acc_a = create_receiving_account(
            s,
            label="บัญชี A",
            promptpay_id="0811111111",
            bank_code="KBANK",
            account_name_th="นาย เอ ญาณดาว",
            activate=True,
        )
        acc_b = create_receiving_account(
            s,
            label="บัญชี B",
            promptpay_id="0822222222",
            bank_code="SCB",
            account_name_th="บจก. บี ญาณดาว",
            activate=False,
        )

        # 1. Customer opens 49 THB QR under Account A
        order_49 = create_topup_order(s, u.id, "starter_49", now=t0)
        assert order_49.receiver_snapshot_json["account_name_th"] == "นาย เอ ญาณดาว"

        # 2. Admin switches active account to B; customer changes mind & opens 199 THB QR under Account B
        set_active_receiving_account(s, acc_b.id)
        order_199 = create_topup_order(s, u.id, "deep_199", now=t0 + datetime.timedelta(hours=1))
        assert order_199.receiver_snapshot_json["account_name_th"] == "บจก. บี ญาณดาว"

        # 3. 12 hours later, customer sends slip paying the OLD 49 THB QR (Account A) in LINE chat (order_id=None)
        slip_old_49 = VerifiedSlipData(
            trans_ref="REF_SMART_OLD_49",
            amount_thb=49.0,
            trans_date=t0 + datetime.timedelta(hours=12),
            receiver_name_th="นาย เอ ญาณดาว",
        )
        res_49 = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_old_49)),
            image_bytes=b"slip_49",
            order_id=None,
            now=t0 + datetime.timedelta(hours=12, minutes=1),
        )
        assert res_49.success is True
        assert res_49.order_id == order_49.id
        assert res_49.credits_granted == 49
        assert res_49.new_balance == 49

        # 4. Customer also pays the 199 THB QR (Account B) -> matches Order #2 and grants +215!
        slip_new_199 = VerifiedSlipData(
            trans_ref="REF_SMART_NEW_199",
            amount_thb=199.0,
            trans_date=t0 + datetime.timedelta(hours=12, minutes=5),
            receiver_name_th="บจก. บี ญาณดาว",
        )
        res_199 = process_slip_submission(
            s,
            u.id,
            FakeSlipVerifier(SlipVerificationResult(ok=True, data=slip_new_199)),
            image_bytes=b"slip_199",
            order_id=None,
            now=t0 + datetime.timedelta(hours=12, minutes=6),
        )
        assert res_199.success is True
        assert res_199.order_id == order_199.id
        assert res_199.credits_granted == 215
        assert res_199.new_balance == 264
