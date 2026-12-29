"""
Verification Tests for Step 2:
Cleanroom Knowledge Base, Pre-Deduction Safety Guardrails,
"ผู้ช่วยญาณดาว" Prompt Builder, Gemini Model Tiering, and 2-Layer Memory.
"""

import datetime
import json

from yandow.ai import GeminiService, update_profile_memory
from yandow.engine import BirthProfileInput, build_full_reading_context, build_natal_chart
from yandow.knowledge.guardrails import evaluate_user_input
from yandow.knowledge.loader import extract_relevant_kb
from yandow.knowledge.prompts import build_reading_prompt


def _sample_context(birth_time_known: bool = True, include_good_days: bool = False):
    profile = BirthProfileInput(
        label="คุณบี (แฟน)",
        birth_date=datetime.date(2004, 5, 15),
        birth_time=datetime.time(10, 30) if birth_time_known else None,
        birth_time_known=birth_time_known,
        gender="female",
        birth_province="พระนครศรีอยุธยา",
    )
    natal = build_natal_chart(profile)
    return build_full_reading_context(
        natal,
        target_date=datetime.date(2026, 12, 28),
        include_good_days=include_good_days,
        good_days_span=7,
    )


def test_unknown_birth_time_transit_convergence_enriched():
    """Verify Step 2 refinement: Saturn-on-Moon & Jupiter Return surface even without Lagna."""
    ctx = _sample_context(birth_time_known=False)
    conv = ctx["convergence_signals"]
    sup_joined = " ".join(conv["supportive_signals"])
    cau_joined = " ".join(conv["caution_signals"])
    assert "ทับพฤหัสบดีเดิม" in sup_joined
    assert "ทับจันทร์เดิม" in cau_joined


def test_guardrails_block_without_credit_deduction():
    # 1. Crisis self-harm -> 1323 hotline & no credit deducted
    r_crisis = evaluate_user_input("ช่วงนี้เหนื่อยมาก ไม่อยากอยู่แล้ว อยากตาย")
    assert r_crisis.allowed is False
    assert r_crisis.category == "crisis_self_harm"
    assert r_crisis.should_deduct_credit is False
    assert "1323" in (r_crisis.polite_response or "")

    # 2. Major ceremonial / C-section timing -> polite refusal & no credit deducted
    r_timing = evaluate_user_input("ช่วยหาฤกษ์ผ่าคลอดเดือนหน้าให้หน่อยครับ")
    assert r_timing.allowed is False
    assert r_timing.category == "major_ceremonial_timing"
    assert r_timing.should_deduct_credit is False

    # 3. Lottery / gambling in dream -> polite refusal & no credit deducted
    r_lotto = evaluate_user_input("ฝันเห็นพญานาค ช่วยตีเลขเด็ดงวดนี้หน่อย", service_type="dream_29")
    assert r_lotto.allowed is False
    assert r_lotto.category == "gambling_lottery"
    assert r_lotto.should_deduct_credit is False

    # 4. Medical diagnosis / stopping medication
    r_med = evaluate_user_input("ดวงช่วงนี้ดีขึ้นแล้ว หยุดยาหมอได้ไหม")
    assert r_med.allowed is False
    assert r_med.category == "medical_diagnosis"
    assert r_med.should_deduct_credit is False

    # 5. Investment question -> allowed with soft ethical guidance note
    r_inv = evaluate_user_input("ปีนี้จังหวะการเงินเหมาะจะลงทุนหุ้นไหมครับ")
    assert r_inv.allowed is True
    assert r_inv.should_deduct_credit is True
    assert r_inv.soft_guidance_note is not None


def test_selective_kb_retrieval_is_compact_and_chart_grounded():
    ctx = _sample_context(birth_time_known=False)
    kb = extract_relevant_kb(ctx, service_type="quick_29")
    assert "seven_numbers_kb" in kb
    assert "phrommachat_kb" in kb
    assert "zodiac_kb" in kb
    # Should only retrieve active station ("คอขาด" for female age_yang 23) rather than all 12 stations
    assert list(kb["phrommachat_kb"]["active_station"].keys()) == ["คอขาด"]


def test_prompt_builder_enforces_profile_owner_and_memory_injection():
    ctx = _sample_context(birth_time_known=False)
    bundle = build_reading_prompt(
        full_context=ctx,
        service_type="deep_49",
        user_question="ช่วงปีหน้าเรื่องงานและการเรียนต่อเป็นอย่างไรบ้างครับ",
        client_context_summary="- [2026-11-10] กำลังเรียนปีสุดท้ายและสนใจงานสายวิเคราะห์ข้อมูล",
        recent_messages=[
            {"role": "user", "content": "เดือนก่อนเคยถามเรื่องฝึกงาน"},
            {"role": "assistant", "content": "📌 ผลการวิเคราะห์สำหรับ: คุณบี (แฟน)\nแนะนำให้ส่งเรซูเม่ช่วงต้นเดือนครับ"},
        ],
    )
    assert "ผู้ช่วยญาณดาว" in bundle["system_instruction"]
    assert "คุณบี (แฟน)" in bundle["system_instruction"]
    assert "ประเด็นที่อาจอยากลองถามต่อ" in bundle["system_instruction"]
    assert "ห้ามเสนอคำถามเรื่องหวย" in bundle["system_instruction"]
    assert "สายวิเคราะห์ข้อมูล" in bundle["user_prompt"]
    assert "เดือนก่อนเคยถามเรื่องฝึกงาน" in bundle["user_prompt"]


def test_gemini_service_tiering_guardrails_and_header_enforcement():
    calls: list[tuple[str, bool]] = []

    def fake_caller(model_name: str, sys_inst: str, user_prompt: str, expect_json: bool):
        calls.append((model_name, expect_json))
        if expect_json:
            payload = {
                "header": "📌 ผลการวิเคราะห์สำหรับ: คุณบี (แฟน)",
                "executive_summary": "ภาพรวมปีนี้เป็นจังหวะฝึกฝนและเติบโตอย่างรอบคอบครับ",
                "three_systems_profile": {
                    "seven_numbers_insight": "รหัสดวง 7-6-2 มีฐานราชาโชครองรับ",
                    "phrommachat_taksa_insight": "พระเสวยอายุพฤหัสบดีเป็นศรีจร",
                    "thai_zodiac_insight": "ดาวพฤหัสจรกลับราศีสิงห์ช่วยประคับประคอง",
                },
                "life_pillars": {
                    "career": "ค่อยๆ สร้างผลงาน",
                    "finance": "วางแผนสำรอง",
                    "love_relationships": "สื่อสารด้วยความใจเย็น",
                    "health_cautions": "พักผ่อนให้เพียงพอ",
                },
                "yearly_roadmap_quarters": [
                    {"period": "ไตรมาส 1", "focus": "วางแผน", "advice": "ตั้งเป้าหมาย"},
                    {"period": "ไตรมาส 2", "focus": "ลงมือ", "advice": "รอบคอบ"},
                    {"period": "ไตรมาส 3", "focus": "ปรับจังหวะ", "advice": "ดูแลใจ"},
                    {"period": "ไตรมาส 4", "focus": "เก็บเกี่ยว", "advice": "ต่อยอด"},
                ],
                "actionable_checklist": ["วางแผนเงินสำรอง", "พัฒนาทักษะ", "พักผ่อนสม่ำเสมอ"],
                "line_chat_teaser": "📌 ผลการวิเคราะห์สำหรับ: คุณบี (แฟน)\nรายงานเจาะลึกฉบับเต็มพร้อมให้อ่านแล้วครับ",
            }
            return json.dumps(payload, ensure_ascii=False), 900, 650
        # Intentionally omit header to verify automatic enforcement
        return "จากผังดวง 3 ศาสตร์ ช่วงนี้แนะนำให้วางแผนอย่างรอบคอบครับ", 500, 180

    service = GeminiService(
        flash_model="gemini-2.5-flash",
        pro_model="gemini-2.5-pro",
        custom_caller=fake_caller,
    )
    ctx = _sample_context(birth_time_known=False)

    # 1. Blocked input should NEVER invoke LLM and should NOT deduct credit
    blocked = service.generate_reading(ctx, "quick_29", "ขอเลขเด็ดงวดนี้หน่อย")
    assert blocked.guardrail_blocked is True
    assert blocked.should_deduct_credit is False
    assert len(calls) == 0

    # 2. Quick 29 -> Flash model + enforced profile header
    res_quick = service.generate_reading(ctx, "quick_29", "ช่วงนี้ควรย้ายงานไหมครับ")
    assert res_quick.model_used == "gemini-2.5-flash"
    assert res_quick.should_deduct_credit is True
    assert res_quick.text.startswith("📌 ผลการวิเคราะห์สำหรับ: คุณบี (แฟน)")

    # 3. Deep 49 -> Pro model
    res_deep = service.generate_reading(ctx, "deep_49", "ช่วยวิเคราะห์การงานและการเงินปีหน้าให้ละเอียดหน่อย")
    assert res_deep.model_used == "gemini-2.5-pro"

    # 4. Report 199 -> Pro model + structured JSON parsed
    res_report = service.generate_reading(ctx, "report_199")
    assert res_report.model_used == "gemini-2.5-pro"
    assert res_report.parsed_json is not None
    assert len(res_report.parsed_json["yearly_roadmap_quarters"]) == 4


def test_two_layer_memory_updater_and_fallback():
    # Offline / fallback mode
    mem1 = update_profile_memory(
        ai_service=None,
        profile_label="คุณบี (แฟน)",
        existing_summary=None,
        latest_user_question="ปีหน้าอยากเรียนต่อปริญญาโทด้านการตลาด",
        latest_assistant_answer="แนะนำเตรียมพอร์ตช่วงต้นปีครับ",
        interaction_date="2026-12-28",
    )
    assert "2026-12-28" in mem1
    assert "ปริญญาโท" in mem1

    # Mock LLM Flash mode
    def fake_flash(model_name: str, sys_inst: str, user_prompt: str, expect_json: bool):
        assert "flash" in model_name
        return "- [2026-12-28] วางแผนเรียนต่อ ป.โท การตลาดในปีหน้า", 200, 40

    svc = GeminiService(flash_model="gemini-3.5-flash-lite", custom_caller=fake_flash)
    mem2 = update_profile_memory(
        ai_service=svc,
        profile_label="คุณบี (แฟน)",
        existing_summary=mem1,
        latest_user_question="สนใจเรียนต่อในไทยหรือต่างประเทศดี",
        latest_assistant_answer="ช่วงครึ่งปีหลังเด่นเรื่องการศึกษาต่อครับ",
        interaction_date="2026-12-28",
    )
    assert "ป.โท การตลาด" in mem2


def test_pro_tier_graceful_fallback_to_flash_on_503():
    attempted = []

    def flaky_caller(model_name: str, sys_inst: str, user_prompt: str, expect_json: bool):
        attempted.append(model_name)
        if model_name == "gemini-3.6-flash":
            raise RuntimeError("503 UNAVAILABLE: high demand")
        return "คำตอบสำรองจากรุ่น Flash ที่ยังแม่นยำและสุภาพครับ", 400, 120

    svc = GeminiService(
        flash_model="gemini-3.5-flash-lite",
        pro_model="gemini-3.6-flash",
        custom_caller=flaky_caller,
    )
    ctx = _sample_context(birth_time_known=False)
    res = svc.generate_reading(ctx, "deep_49", "ปีหน้าเรื่องการงานเป็นอย่างไรบ้างครับ")
    assert attempted == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]
    assert res.model_used == "gemini-3.5-flash-lite"
    assert res.text.startswith("📌 ผลการวิเคราะห์สำหรับ: คุณบี (แฟน)")
