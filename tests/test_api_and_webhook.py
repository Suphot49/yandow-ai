"""
End-to-End Integration Tests for Step 5:
  - FastAPI App (/health, /liff, /admin, /assets/*)
  - Admin Back-end Auth + Live Receiving Account Switch + Overview
  - LINE LIFF Profile Creation (with Free Hook Card PNG) + Top-up + Slip Upload + History + PDPA
  - LINE OA Webhook HMAC-SHA256 Signature + Guardrail (0 deduction) + 49฿ Deep Q&A + Free Follow-up + 199฿ PDF Report
"""

import base64
import datetime
import hashlib
import hmac
import json
from typing import Optional

import pytest
from fastapi.testclient import TestClient

from tests.test_renderer import SAMPLE_REPORT_CONTENT
from yandow.ai import GeminiService
from yandow.api.app import create_app
from yandow.payment import SlipVerificationResult, SlipVerifier, VerifiedSlipData
from yandow.storage import LocalAssetStorage, SupabaseAssetStorage, build_asset_storage

LINE_SECRET = "test_line_channel_secret_123"
ADMIN_KEY = "test_admin_secret_456"


class MockEasySlip(SlipVerifier):
    def __init__(self) -> None:
        self.counter = 0
        self.next_amount = 199.0
        self.next_receiver = "บจก. ญาณดาว เอไอ"

    def verify(
        self,
        image_bytes: Optional[bytes] = None,
        qr_payload: Optional[str] = None,
        filename: str = "slip.jpg",
    ) -> SlipVerificationResult:
        self.counter += 1
        return SlipVerificationResult(
            ok=True,
            data=VerifiedSlipData(
                trans_ref=f"EASYSLIP_TEST_REF_{self.counter}",
                amount_thb=self.next_amount,
                trans_date=datetime.datetime.now(datetime.timezone.utc),
                receiver_name_th=self.next_receiver,
                receiver_account_masked="xxx-x-x9999-x",
            ),
        )


def _sign_line_body(body_bytes: bytes, secret: str = LINE_SECRET) -> str:
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


@pytest.fixture()
def e2e_env(tmp_path):
    def fake_gemini(model_name: str, sys_inst: str, user_prompt: str, expect_json: bool):
        if expect_json:
            return json.dumps(SAMPLE_REPORT_CONTENT, ensure_ascii=False), 800, 500
        if "สรุปแฟ้มบริบทลูกค้าภายใน" in sys_inst:
            return "- [2026-12-28] ปรึกษาเรื่องทิศทางอาชีพและการเติบโตในปีหน้า", 120, 35
        return "จากผังดวง 3 ศาสตร์ ช่วงนี้เป็นจังหวะดีในการวางรากฐานงานและรับแรงสนับสนุนจากผู้ใหญ่ครับ", 450, 150

    slip_mock = MockEasySlip()
    assets_dir = tmp_path / "assets"
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'e2e.sqlite'}",
        ai_service=GeminiService(custom_caller=fake_gemini),
        slip_verifier=slip_mock,
        line_client=None,
        assets_dir=assets_dir,
        asset_storage=LocalAssetStorage(assets_dir, "http://testserver"),
        public_base_url="http://testserver",
        admin_api_key=ADMIN_KEY,
        line_channel_secret=LINE_SECRET,
        liff_id="123456-testliff",
    )
    client = TestClient(app)
    yield client, slip_mock
    app.state.db_engine.dispose()


def test_full_e2e_admin_liff_and_line_webhook_flow(e2e_env):
    client, slip_mock = e2e_env
    admin_hdr = {"X-Admin-Key": ADMIN_KEY}
    liff_hdr = {"X-Line-User-Id": "U_E2E_USER_01"}

    # 1. Health & Static Web Pages
    assert client.get("/health").status_code == 200
    assert client.get("/liff").status_code == 200
    assert client.get("/admin").status_code == 200

    # 2. Admin Auth Protection + Live Receiving Account Switch
    assert client.get("/api/admin/overview").status_code == 401
    r_a = client.post(
        "/api/admin/receiving-accounts",
        headers=admin_hdr,
        json={
            "label": "บัญชีส่วนตัว A",
            "promptpay_id": "0812345678",
            "bank_code": "KBANK",
            "account_name_th": "นาย สมชาย ญาณดาว",
            "activate": True,
        },
    )
    assert r_a.status_code == 200

    r_b = client.post(
        "/api/admin/receiving-accounts",
        headers=admin_hdr,
        json={
            "label": "บัญชีบริษัท B",
            "promptpay_id": "0105569001234",
            "bank_code": "SCB",
            "account_name_th": "บจก. ญาณดาว เอไอ",
            "account_no_masked": "xxx-x-x9999-x",
            "activate": False,
        },
    )
    acc_b_id = r_b.json()["id"]
    # Switch live to Account B!
    r_sw = client.post(f"/api/admin/receiving-accounts/{acc_b_id}/activate", headers=admin_hdr)
    assert r_sw.status_code == 200
    assert r_sw.json()["is_active"] is True

    # 3. LIFF Config + Create Primary Profile (Auto-generates Free Hook Card PNG!)
    cfg = client.get("/api/liff/config").json()
    assert len(cfg["provinces"]) == 77
    assert len(cfg["packages"]) == 4

    r_prof = client.post(
        "/api/liff/profiles",
        headers=liff_hdr,
        json={
            "label": "ดวงของฉัน",
            "birth_date": "2004-05-15",
            "birth_time": "14:03",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "พระนครศรีอยุธยา",
            "pdpa_consent": True,
        },
    )
    assert r_prof.status_code == 200
    prof_data = r_prof.json()
    profile_id = prof_data["profile_id"]
    assert prof_data["claimed_free_hook"] is True
    assert prof_data["free_card_url"] is not None
    assert prof_data["free_summary_text"] is not None
    assert prof_data["free_summary_text"].startswith("📌 ผลการวิเคราะห์สำหรับ: ดวงของฉัน")

    # Verify Free Hook Card PNG is served cleanly via /assets/cards/...
    card_path = prof_data["free_card_url"].replace("http://testserver", "")
    r_card = client.get(card_path)
    assert r_card.status_code == 200
    assert r_card.content[:8] == b"\x89PNG\r\n\x1a\n"

    # 4. LIFF Top-up Order (Uses Active Account B!) + Upload Slip via EasySlip
    r_ord = client.post(
        "/api/liff/topup/orders",
        headers=liff_hdr,
        json={"package_code": "deep_199"},
    )
    assert r_ord.status_code == 200
    ord_data = r_ord.json()
    assert ord_data["receiver_name_th"] == "บจก. ญาณดาว เอไอ"
    qr_path = ord_data["qr_image_url"].replace("http://testserver", "")
    assert client.get(qr_path).status_code == 200

    slip_mock.next_amount = 199.0
    slip_mock.next_receiver = "บจก. ญาณดาว เอไอ"
    r_slip = client.post(
        f"/api/liff/topup/orders/{ord_data['order_id']}/slip",
        headers=liff_hdr,
        files={"file": ("slip.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert r_slip.status_code == 200
    assert r_slip.json()["success"] is True
    assert r_slip.json()["new_balance"] == 215

    # 5. LINE Webhook Signature Verification
    def post_line_events(events: list[dict]):
        raw = json.dumps({"events": events}).encode("utf-8")
        sig = _sign_line_body(raw)
        return client.post(
            "/webhook/line",
            content=raw,
            headers={"Content-Type": "application/json", "X-Line-Signature": sig},
        )

    # Bad signature must fail with 401
    bad_resp = client.post(
        "/webhook/line",
        content=b'{"events":[]}',
        headers={"Content-Type": "application/json", "X-Line-Signature": "bad_sig"},
    )
    assert bad_resp.status_code == 401

    # 5b. Follow event returns opening greeting text + updated Welcome Flex Card (no "100%", clear birth-date prompt)
    r_follow = post_line_events([
        {"type": "follow", "source": {"userId": "U_NEW_FRIEND_99"}}
    ])
    assert r_follow.status_code == 200
    follow_msgs = r_follow.json()["replies"][0]
    assert len(follow_msgs) == 2
    assert follow_msgs[0]["type"] == "text"
    assert "ใส่ข้อมูลวันเกิดสำหรับผูกดวง" in follow_msgs[0]["text"]
    assert follow_msgs[1]["type"] == "flex"
    flex_json_str = json.dumps(follow_msgs[1], ensure_ascii=False)
    assert "100%" not in flex_json_str
    assert "กดตรงนี้ ใส่วันเกิดฟรี" in flex_json_str
    assert "#06C755" in flex_json_str

    # 5c. Select topup returns 2 bubbles: QR Flex Card + Slip Reminder Text with native cameraRoll Quick Reply
    r_qr = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": "action=select_topup&package=starter_49"}}
    ])
    assert r_qr.status_code == 200
    qr_msgs = r_qr.json()["replies"][0]
    assert len(qr_msgs) == 2
    assert qr_msgs[0]["type"] == "flex"
    assert qr_msgs[1]["type"] == "text"
    assert "ภาพสลิปต้นฉบับ" in qr_msgs[1]["text"]
    assert "24 ชม." in qr_msgs[1]["text"]
    assert qr_msgs[1]["quickReply"]["items"][0]["action"]["type"] == "cameraRoll"

    # 6. LINE Webhook: Start 49฿ Deep Q&A -> Send Blocked Lottery Question -> 0 credits deducted!
    r1 = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": "action=start_service&service=deep_49"}}
    ])
    assert r1.status_code == 200

    r_blocked = post_line_events([
        {"type": "message", "source": {"userId": "U_E2E_USER_01"}, "message": {"type": "text", "text": "ช่วยใบ้หวยงวดนี้หน่อยครับ"}}
    ])
    assert r_blocked.status_code == 200
    assert "ไม่สามารถใบ้หวย" in r_blocked.json()["replies"][0][0]["text"]
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 215

    # 7. LINE Webhook: Start 49฿ Deep Q&A -> Type Question -> Confirm-Before-Charge Flex Card (0 deducted yet!)
    post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": "action=start_service&service=deep_49"}}
    ])
    r_draft = post_line_events([
        {"type": "message", "source": {"userId": "U_E2E_USER_01"}, "message": {"type": "text", "text": "ทักทายครับ แอดมินอยู่ไหม"}}
    ])
    draft_flex = r_draft.json()["replies"][0][0]
    assert draft_flex["type"] == "flex"
    assert "ยืนยันคำถามก่อนทำนาย" in draft_flex["altText"]
    # Balance MUST remain untouched (215) before clicking Confirm!
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 215

    # 7b. User clicks "✏️ พิมพ์คำถามใหม่" -> types real question -> gets new Confirm Flex Card
    edit_data = draft_flex["contents"]["footer"]["contents"][1]["action"]["data"]
    assert edit_data.startswith("action=edit_draft&draft_id=")
    r_edit = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": edit_data}}
    ])
    assert "พิมพ์คำถามใหม่" in r_edit.json()["replies"][0][0]["text"]

    r_draft2 = post_line_events([
        {"type": "message", "source": {"userId": "U_E2E_USER_01"}, "message": {"type": "text", "text": "ปีหน้าเรื่องการงานจะเป็นอย่างไรบ้างครับ"}}
    ])
    draft_flex2 = r_draft2.json()["replies"][0][0]
    assert draft_flex2["type"] == "flex"
    confirm_data = draft_flex2["contents"]["footer"]["contents"][0]["action"]["data"]
    assert confirm_data.startswith("action=confirm_draft&draft_id=")
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 215

    # 7c. User clicks "✨ ยืนยันทำนาย (49 เครดิต)" -> Deducts 49 (bal=166) + Grants Follow-up Quick Reply!
    r_deep = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": confirm_data}}
    ])
    reply_msg = r_deep.json()["replies"][0][0]
    assert reply_msg["text"].startswith("📌 ผลการวิเคราะห์สำหรับ: ดวงของฉัน")
    followup_data = reply_msg["quickReply"]["items"][0]["action"]["data"]
    assert followup_data.startswith("action=start_followup&consultation_id=")
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 166

    # 7d. Double-Tap Guard: clicking the exact same Confirm button again MUST NOT deduct again!
    r_double = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": confirm_data}}
    ])
    assert "ไม่ได้หักเครดิตซ้ำ" in r_double.json()["replies"][0][0]["text"]
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 166

    # 8. Consume 1x Free Follow-up (also Confirm-Before-Charge) -> Balance stays 166!
    post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": followup_data}}
    ])
    r_fu_draft = post_line_events([
        {"type": "message", "source": {"userId": "U_E2E_USER_01"}, "message": {"type": "text", "text": "แล้วควรเริ่มสมัครงานเดือนไหนดีครับ"}}
    ])
    fu_confirm_data = r_fu_draft.json()["replies"][0][0]["contents"]["footer"]["contents"][0]["action"]["data"]
    assert fu_confirm_data.startswith("action=confirm_draft&draft_id=")
    r_fu = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": fu_confirm_data}}
    ])
    assert "ผลการวิเคราะห์สำหรับ: ดวงของฉัน" in r_fu.json()["replies"][0][0]["text"]
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 166

    # 9. Top-up another 49฿ (bal=215) -> Order 199฿ Deep Report PDF -> Balance becomes 16!
    r_ord2 = client.post("/api/liff/topup/orders", headers=liff_hdr, json={"package_code": "starter_49"}).json()
    slip_mock.next_amount = 49.0
    client.post(
        f"/api/liff/topup/orders/{r_ord2['order_id']}/slip",
        headers=liff_hdr,
        files={"file": ("slip2.jpg", b"fake-jpeg-bytes-2", "image/jpeg")},
    )
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 215

    r_rep = post_line_events([
        {"type": "postback", "source": {"userId": "U_E2E_USER_01"}, "postback": {"data": "action=confirm_report_199"}}
    ])
    rep_flex = r_rep.json()["replies"][0][0]
    assert rep_flex["type"] == "flex"
    pdf_url = rep_flex["contents"]["footer"]["contents"][0]["action"]["uri"]
    pdf_resp = client.get(pdf_url.replace("http://testserver", ""))
    assert pdf_resp.status_code == 200
    assert pdf_resp.content[:4] == b"%PDF"
    assert client.get("/api/liff/me", headers=liff_hdr).json()["credits"]["credit_balance"] == 16

    # 10. Verify History, Ledger, Admin Overview & PDPA History Deletion
    hist = client.get(f"/api/liff/history?profile_id={profile_id}", headers=liff_hdr).json()
    assert len(hist["messages"]) == 8  # free_hook + deep + followup + report (4 turns = 8 msgs)
    assert len(hist["reports"]) == 1

    ov = client.get("/api/admin/overview", headers=admin_hdr).json()
    assert ov["paid_orders_count"] == 2
    assert ov["paid_revenue_thb"] == 248.0
    assert ov["ai_tokens_in"] > 0

    del_resp = client.delete(f"/api/liff/profiles/{profile_id}/history", headers=liff_hdr)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_messages"] == 8


def test_asset_storage_factory_and_supabase_url_format(tmp_path):
    local_st = build_asset_storage(
        assets_dir=tmp_path / "local_assets",
        public_base_url="http://localhost:8000",
        supabase_url="",
        supabase_service_key="",
    )
    assert isinstance(local_st, LocalAssetStorage)
    url = local_st.save_bytes("cards/test.png", b"png-data", "image/png")
    assert url == "http://localhost:8000/assets/cards/test.png"
    assert local_st.exists("cards/test.png") is True
    local_st.delete("cards/test.png")
    assert local_st.exists("cards/test.png") is False

    sb_st = build_asset_storage(
        assets_dir=tmp_path / "local_assets",
        public_base_url="http://localhost:8000",
        supabase_url="https://qqgvjssowtayqapxnufp.supabase.co",
        supabase_service_key="sb_secret_dummy",
        bucket="yandow-assets",
    )
    assert isinstance(sb_st, SupabaseAssetStorage)
    assert (
        sb_st.get_url("reports/abc.pdf")
        == "https://qqgvjssowtayqapxnufp.supabase.co/storage/v1/object/public/yandow-assets/reports/abc.pdf"
    )


def test_draft_state_auto_timeout_and_cancel():
    from types import SimpleNamespace
    from yandow.line_bot.handler import _expire_stale_state_if_needed

    now = datetime.datetime(2026, 12, 30, 12, 0, tzinfo=datetime.timezone.utc)
    user = SimpleNamespace(
        conversation_state="awaiting_question",
        pending_service_type="deep_49",
        pending_consultation_id=None,
        pending_question_text=None,
        pending_draft_id="abc123",
        state_updated_at=now - datetime.timedelta(minutes=5),
    )
    # 5 minutes old -> still active
    assert _expire_stale_state_if_needed(user, now=now) is False
    assert user.conversation_state == "awaiting_question"

    # 20 minutes old -> auto-expired cleanly back to idle
    user.state_updated_at = now - datetime.timedelta(minutes=20)
    assert _expire_stale_state_if_needed(user, now=now) is True
    assert user.conversation_state == "idle"
    assert user.pending_service_type is None
    assert user.pending_draft_id is None


def test_profile_edit_2_free_then_29_credits_and_free_label_rename(e2e_env):
    client, slip_mock = e2e_env
    admin_hdr = {"X-Admin-Key": ADMIN_KEY}
    liff_hdr = {"X-Line-User-Id": "U_EDIT_USER_01"}

    # Setup receiving account for later topup
    client.post(
        "/api/admin/receiving-accounts",
        headers=admin_hdr,
        json={
            "label": "บัญชีหลัก",
            "promptpay_id": "0812345678",
            "bank_code": "KBANK",
            "account_name_th": "บจก. ญาณดาว เอไอ",
            "activate": True,
        },
    )

    # Create primary profile (0 credits initially)
    r_create = client.post(
        "/api/liff/profiles",
        headers=liff_hdr,
        json={
            "label": "ดวงของฉัน",
            "birth_date": "2004-05-15",
            "birth_time": "14:03",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "พระนครศรีอยุธยา",
            "pdpa_consent": True,
        },
    )
    assert r_create.status_code == 200
    pid = r_create.json()["profile_id"]
    orig_seven_code = r_create.json()["seven_code"]

    # 1. Label-only rename -> ALWAYS free & does NOT consume birth_edit_count
    r_rename = client.put(
        f"/api/liff/profiles/{pid}",
        headers=liff_hdr,
        json={
            "label": "พจน์",
            "birth_date": "2004-05-15",
            "birth_time": "14:03",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "พระนครศรีอยุธยา",
        },
    )
    assert r_rename.status_code == 200
    assert r_rename.json()["birth_changed"] is False
    assert r_rename.json()["credits_charged"] == 0
    assert r_rename.json()["birth_edit_count"] == 0
    assert r_rename.json()["free_edits_remaining"] == 2

    # 2. Birth edit #1 -> FREE (recalculates 3-system chart & updates primary card)
    r_ed1 = client.put(
        f"/api/liff/profiles/{pid}",
        headers=liff_hdr,
        json={
            "label": "พจน์",
            "birth_date": "2004-05-16",
            "birth_time": "14:03",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "พระนครศรีอยุธยา",
        },
    )
    assert r_ed1.status_code == 200
    assert r_ed1.json()["birth_changed"] is True
    assert r_ed1.json()["credits_charged"] == 0
    assert r_ed1.json()["birth_edit_count"] == 1
    assert r_ed1.json()["free_edits_remaining"] == 1
    assert r_ed1.json()["seven_code"] != orig_seven_code

    # 3. Birth edit #2 -> FREE (exhausts free quota)
    r_ed2 = client.put(
        f"/api/liff/profiles/{pid}",
        headers=liff_hdr,
        json={
            "label": "พจน์",
            "birth_date": "2004-05-17",
            "birth_time": "09:30",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "กรุงเทพมหานคร",
        },
    )
    assert r_ed2.status_code == 200
    assert r_ed2.json()["credits_charged"] == 0
    assert r_ed2.json()["birth_edit_count"] == 2
    assert r_ed2.json()["free_edits_remaining"] == 0

    # 4. Birth edit #3 with 0 credits -> HTTP 402 Insufficient Credits!
    r_ed3_fail = client.put(
        f"/api/liff/profiles/{pid}",
        headers=liff_hdr,
        json={
            "label": "พจน์",
            "birth_date": "2004-05-18",
            "birth_time": "09:30",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "กรุงเทพมหานคร",
        },
    )
    assert r_ed3_fail.status_code == 402

    # 5. Top-up 49 credits, then Birth edit #3 succeeds and deducts exactly 29 credits (bal=20)!
    ord_id = client.post("/api/liff/topup/orders", headers=liff_hdr, json={"package_code": "starter_49"}).json()["order_id"]
    slip_mock.next_amount = 49.0
    client.post(f"/api/liff/topup/orders/{ord_id}/slip", headers=liff_hdr, files={"file": ("s.jpg", b"jpg", "image/jpeg")})

    r_ed3_ok = client.put(
        f"/api/liff/profiles/{pid}",
        headers=liff_hdr,
        json={
            "label": "พจน์",
            "birth_date": "2004-05-18",
            "birth_time": "09:30",
            "birth_time_known": True,
            "gender": "male",
            "birth_province": "กรุงเทพมหานคร",
        },
    )
    assert r_ed3_ok.status_code == 200
    assert r_ed3_ok.json()["credits_charged"] == 29
    assert r_ed3_ok.json()["credit_balance"] == 20
    assert r_ed3_ok.json()["birth_edit_count"] == 3
    assert r_ed3_ok.json()["free_edits_remaining"] == 0


def test_3_layer_receptionist_faq_ai_and_admin_handoff_pause(tmp_path):
    ai_calls: list[str] = []

    def fake_gemini(model_name: str, sys_inst: str, user_prompt: str, expect_json: bool):
        ai_calls.append(user_prompt)
        if "แผนกต้อนรับ" in sys_inst:
            if "ความรัก" in user_prompt:
                return (
                    json.dumps(
                        {
                            "intent": "fortune_question",
                            "reply_th": "ยินดีวิเคราะห์เรื่องความรักจากผังดวง 3 ศาสตร์ให้ครับ รบกวนกดเลือกโหมดด้านล่างได้เลยครับ",
                        },
                        ensure_ascii=False,
                    ),
                    200,
                    40,
                )
            return (
                json.dumps(
                    {
                        "intent": "support",
                        "reply_th": "เพิ่มดวงแฟนหรือคนในครอบครัวได้ฟรีสูงสุด 5 ดวงต่อบัญชี LINE ครับ เสียเครดิตเฉพาะตอนถามคำถามครับ",
                    },
                    ensure_ascii=False,
                ),
                200,
                40,
            )
        return "คำตอบปกติ", 100, 30

    assets_dir = tmp_path / "assets_rec"
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'rec.sqlite'}",
        ai_service=GeminiService(custom_caller=fake_gemini),
        slip_verifier=MockEasySlip(),
        line_client=None,
        assets_dir=assets_dir,
        asset_storage=LocalAssetStorage(assets_dir, "http://testserver"),
        public_base_url="http://testserver",
        admin_api_key=ADMIN_KEY,
        line_channel_secret=LINE_SECRET,
        liff_id="123456-testliff",
    )
    client = TestClient(app)

    def send_ev(ev: dict):
        raw = json.dumps({"events": [ev]}).encode("utf-8")
        return client.post(
            "/webhook/line",
            content=raw,
            headers={"Content-Type": "application/json", "X-Line-Signature": _sign_line_body(raw)},
        )

    uid = "U_REC_USER_01"
    # Bind profile first so fortune redirect shows service_confirm_flex
    client.post(
        "/api/liff/profiles",
        headers={"X-Line-User-Id": uid},
        json={
            "label": "ดวงของฉัน",
            "birth_date": "1995-05-15",
            "birth_time_known": False,
            "gender": "female",
            "birth_province": "กรุงเทพมหานคร",
            "pdpa_consent": True,
        },
    )
    ai_calls.clear()

    # Layer 1: Instant Zero-Token FAQ (0 AI calls!)
    r_faq = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ไม่รู้เวลาเกิดดูดวงได้ไหมครับ"}})
    assert r_faq.status_code == 200
    assert "ไม่ทราบเวลาเกิดก็ดูดวงได้" in r_faq.json()["replies"][0][0]["text"]
    assert len(ai_calls) == 0  # Zero AI tokens spent!

    # Layer 2a: Natural-language support question -> Receptionist AI answers free!
    r_sup = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ถ้าผูกดวงให้แฟนด้วยต้องเสียเงินเพิ่มไหม"}})
    assert r_sup.status_code == 200
    assert "สูงสุด 5 ดวง" in r_sup.json()["replies"][0][0]["text"]
    assert len(ai_calls) == 1

    # Layer 2b: Free-fortune attempt in idle chat -> Receptionist refuses free reading & attaches paid Flex Card!
    r_for = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ปีนี้ความรักของฉันจะสมหวังไหม"}})
    assert r_for.status_code == 200
    msgs_for = r_for.json()["replies"][0]
    assert len(msgs_for) == 2
    assert msgs_for[0]["type"] == "text"
    assert msgs_for[1]["type"] == "flex"
    assert "เลือกโหมดถามคำถาม" in msgs_for[1]["altText"]

    # Layer 3: Admin Human Handoff -> pauses bot 30 mins -> next casual message gets [] (silent)!
    r_adm = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ขอติดต่อแอดมินครับ"}})
    assert r_adm.status_code == 200
    assert "พักการตอบอัตโนมัติ" in r_adm.json()["replies"][0][0]["text"]
    resume_data = r_adm.json()["replies"][0][0]["quickReply"]["items"][0]["action"]["data"]
    assert resume_data == "action=resume_bot"

    # While paused, casual customer messages to human admin receive ZERO bot interruptions!
    r_quiet = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ส่งรายละเอียดให้แอดมินเพิ่มเติมครับ"}})
    assert r_quiet.status_code == 200
    assert r_quiet.json()["replies"][0] == []

    # Tapping "🤖 กลับมาใช้ AI ต่อ" resumes bot immediately!
    r_res = send_ev({"type": "postback", "source": {"userId": uid}, "postback": {"data": "action=resume_bot"}})
    assert r_res.status_code == 200
    assert "เปิดใช้งานผู้ช่วยญาณดาว AI" in r_res.json()["replies"][0][0]["text"]

    # FAQ works again right after resume
    r_faq2 = send_ev({"type": "message", "source": {"userId": uid}, "message": {"type": "text", "text": "ราคาเท่าไรครับ"}})
    assert "29 เครดิต" in r_faq2.json()["replies"][0][0]["text"]

    app.state.db_engine.dispose()
