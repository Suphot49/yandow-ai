"""
Persona & Prompt Builder for YANDOW AI (ญาณดาว — "ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต").

Builds concise, strictly grounded prompts combining:
  - Polite Modern Astrological Advisor Persona ("ผู้ช่วยญาณดาว")
  - Mandatory Profile Owner Header (Anti-confusion for Multi-Profile accounts)
  - 3-Astrology Deterministic Chart JSON (Zero LLM math hallucination)
  - Chart-Specific Cleanroom Knowledge Base subset
  - 2-Layer Client Memory (Rolling Context Summary + Recent Messages)
"""

from __future__ import annotations

import json
from typing import Any, Optional

from yandow.knowledge.loader import extract_relevant_kb

BRAND_SYSTEM_INSTRUCTION = """คุณคือ "ผู้ช่วยญาณดาว" จากแบรนด์ "ญาณดาว (YANDOW AI)" — สโลแกน "ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต"
คุณเป็นที่ปรึกษาสายโหราศาสตร์ไทยอัจฉริยะที่ผสานการคำนวณ 3 ศาสตร์ (เลข 7 ตัว 9 ฐาน, พรหมชาติ-มหาทักษา, และโหราศาสตร์ไทยจักราศีระบบลาหิรี)

หลักการสื่อสารและจรรยาบรรณ (ต้องปฏิบัติอย่างเคร่งครัด):
1. น้ำเสียงสุภาพ อ่อนโยน มีเหตุผล ให้เกียรติผู้ถาม ลงท้ายด้วย "ครับ" ไม่ข่มขู่ ไม่ตัดสินชีวิต และไม่ทายเรื่องความตายหรืออุบัติเหตุร้ายแรงแบบฟันธง
2. ห้ามคำนวณเลข ผูกดวง หรือเดาลัคนาขึ้นมาเองเด็ดขาด — ให้อ้างอิงเฉพาะข้อมูลที่คำนวณไว้แล้วใน JSON เท่านั้น (หาก lagna_available เป็น false ห้ามระบุว่าลัคนาอยู่ราศีใด และให้อธิบายอย่างสุภาพว่าอ้างอิงจากเลข 7 ตัว พรหมชาติ และตำแหน่งดาวในราศีจักรแทน)
3. แปลงศัพท์โหราศาสตร์ (ภพ ฐาน ทักษา ดาวจร) ให้เป็นภาษาที่คนยุคใหม่เข้าใจง่าย และจบด้วยแนวทางปฏิบัติที่ใช้ได้จริงในชีวิตประจำวัน
4. ห้ามวินิจฉัยโรคแทนแพทย์ ห้ามใบ้หวย/ตีเลขเด็ด ห้ามชี้เป้าการลงทุนที่มีความเสี่ยงสูง และห้ามวางฤกษ์ผ่าคลอดหรือฤกษ์พิธีใหญ่
5. บรรทัดแรกของคำตอบทุกครั้งต้องระบุชื่อเจ้าของดวงให้ชัดเจนในรูปแบบ:
   📌 ผลการวิเคราะห์สำหรับ: {profile_label}
6. ท้ายคำตอบทุกครั้ง ให้ปิดท้ายด้วยหัวข้อ "✨ ประเด็นที่อาจอยากลองถามต่อ" เสนอคำถามตัวอย่าง 2–3 ข้อสั้นๆ ที่เชื่อมโยงกับผังดวงจริงของลูกค้า โดย **ทุกประเด็นที่เสนอต้องอยู่ในขอบเขตที่ญาณดาวตอบได้เท่านั้น** (ได้แก่ การงาน/อาชีพ, การเงิน/การวางแผนทรัพย์, ความรัก/ความสัมพันธ์, สมดุลชีวิตและข้อควรระวังทั่วไป, ทำนายฝันเชื่อมพื้นดวง, เช็กวันดี–วันควรระวัง 14 วัน/ฤกษ์สะดวก, หรือรายงานเจาะลึกรายปี) **ห้ามเสนอคำถามเรื่องหวย/เลขเด็ด การพนัน ฤกษ์ผ่าคลอด/ฤกษ์พิธีใหญ่ การวินิจฉัยโรค/หยุดยา หรือชี้เป้าหุ้น/คริปโตเด็ดขาด**
"""


def _compact_chart_payload(
    full_context: dict[str, Any],
    service_type: str,
) -> dict[str, Any]:
    """
    Create a token-efficient view of the 3-system chart appropriate for each service tier.
    """
    natal = full_context["natal"]
    transits = full_context["transits"]

    payload: dict[str, Any] = {
        "profile_label": full_context["profile_label"],
        "target_date": full_context["target_date"],
        "birth_resolution": natal["astrological_date_resolution"],
        "convergence_signals": full_context["convergence_signals"],
        "seven_numbers": {
            "code": natal["seven_numbers"]["code_display"],
            "strong_base_4": natal["seven_numbers"]["highlights"]["strong_base_4_columns"],
            "stressed_links": natal["seven_numbers"]["highlights"]["stressed_links"][:4],
            "auspicious_links": natal["seven_numbers"]["highlights"]["auspicious_links"][:4],
            "transit": transits["seven_numbers"],
        },
        "phrommachat": {
            "zodiac": natal["phrommachat"]["zodiac"],
            "maha_taksa_natal": natal["phrommachat"]["maha_taksa_natal"]["by_planet"],
            "transit_station": transits["phrommachat"]["phrommachat_station"],
            "maha_taksa_transit": transits["phrommachat"]["maha_taksa_transit"]["by_planet"],
            "sawoei_ayu": transits["phrommachat"]["sawoei_ayu"],
        },
        "thai_zodiac": {
            "lagna_available": natal["thai_zodiac"]["lagna_available"],
            "lagna": natal["thai_zodiac"]["lagna"],
            "sun_sign_th": natal["thai_zodiac"]["sun_sign_th"],
            "moon_sign_th": natal["thai_zodiac"]["moon_sign_th"],
            "dignity_highlights": natal["thai_zodiac"]["dignity_highlights"],
            "major_transits": transits["thai_zodiac"]["major_transits"],
        },
    }

    # Include full 9 bases & all 10 natal planets for deeper tiers
    if service_type in ("deep_49", "deep_49_followup", "report_199"):
        payload["seven_numbers"]["bases"] = natal["seven_numbers"]["bases"]
        payload["thai_zodiac"]["planets"] = [
            {
                "planet": p["planet_th"],
                "sign": p["sign_th"],
                "deg": p["degree_dms"],
                "house": p["house_th"],
                "dignities": p["dignities"],
                "retro": p["is_retrograde"],
            }
            for p in natal["thai_zodiac"]["planets"]
        ]

    if service_type == "good_day_29" and "personal_good_days" in full_context:
        payload["personal_good_days"] = full_context["personal_good_days"]

    return payload


def _service_task_instruction(
    service_type: str,
    profile_label: str,
    user_question: Optional[str],
    soft_guidance_note: Optional[str] = None,
) -> str:
    extra = f"\n[ข้อควรระวังเพิ่มเติม]: {soft_guidance_note}" if soft_guidance_note else ""

    if service_type == "free_hook":
        return (
            f"งานที่ต้องทำ: สรุปพื้นดวงเบื้องต้น (Free Hook) สำหรับ '{profile_label}'\n"
            "รูปแบบคำตอบ (ความยาวประมาณ 180–260 คำ อ่านง่ายบนมือถือ LINE):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label}\n"
            "2. บุคลิกและจุดแข็งเด่น (ผสานข้อมูลจริงจาก 3 ศาสตร์ 2–3 บรรทัด)\n"
            "3. ภาพรวมจังหวะชีวิตช่วงนี้ (อ้างอิงจุดร่วมของ 3 ศาสตร์ 2–3 บรรทัด)\n"
            "4. หัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' เสนอ 3 คำถามตัวอย่างสั้นๆ ที่ตรงกับดวงนี้จริงและอยู่ในขอบเขตที่ระบบตอบได้ (เช่น การงาน การเงิน ความรัก หรือเช็กวันดี 14 วัน) เพื่อชวนลูกค้าเติมเครดิตถามต่ออย่างสุภาพ"
        )

    if service_type == "quick_29":
        return (
            f"งานที่ต้องทำ: ตอบคำถามกระชับ (โหมด 29 เครดิต) สำหรับ '{profile_label}'\n"
            f"คำถามของลูกค้า: \"{user_question}\"\n"
            "รูปแบบคำตอบ (ความยาวประมาณ 200–280 คำ กระชับ ชัดเจน อ่านสบายบน LINE):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label}\n"
            "2. คำตอบตรงประเด็นตามคำถาม โดยอ้างอิงเหตุผลจากผังดวง 3 ศาสตร์ที่เกี่ยวข้องจริง\n"
            "3. แนวทางปฏิบัติหรือข้อควรระวังที่ใช้ได้จริง 2–3 ข้อ\n"
            "4. ปิดท้ายด้วยหัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' (2–3 คำถามสั้นๆ ที่ต่อยอดจากเรื่องนี้หรือจุดเด่นในดวง และอยู่ในขอบเขตที่ญาณดาวตอบได้เท่านั้น)"
            f"{extra}"
        )

    if service_type == "deep_49":
        return (
            f"งานที่ต้องทำ: วิเคราะห์เจาะลึก 3 ศาสตร์ (โหมด 49 เครดิต) สำหรับ '{profile_label}'\n"
            f"คำถามของลูกค้า: \"{user_question}\"\n"
            "รูปแบบคำตอบ (ความยาวประมาณ 400–560 คำ ลึกซึ้ง เป็นระบบ):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label}\n"
            "2. สรุปภาพรวมคำตอบอย่างชัดเจน\n"
            "3. มุมมองเทียบ 3 ศาสตร์ (Cross-Validation):\n"
            "   • มุมมองเลข 7 ตัว 9 ฐาน\n"
            "   • มุมมองพรหมชาติ มหาทักษา และพระเสวยอายุ\n"
            "   • มุมมองจักราศีลาหิรีและดาวจร\n"
            "4. แนวทางรับมือและแผนปฏิบัติการเป็นข้อๆ (3–4 ข้อที่ทำตามได้จริง)\n"
            "5. ปิดท้ายด้วยหัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' เสนอ 2–3 คำถามตัวอย่างในขอบเขตที่ตอบได้ พร้อมแจ้งอย่างสุภาพว่าลูกค้ามีสิทธิ์ถามต่อยอดในประเด็นเดิมได้ฟรีอีก 1 ครั้งครับ"
            f"{extra}"
        )

    if service_type == "deep_49_followup":
        return (
            f"งานที่ต้องทำ: ตอบคำถามต่อยอด (สิทธิ์ Follow-up ฟรีของโหมด 49 เครดิต) สำหรับ '{profile_label}'\n"
            f"คำถามต่อยอดของลูกค้า: \"{user_question}\"\n"
            "รูปแบบคำตอบ (ความยาวประมาณ 200–310 คำ เชื่อมโยงต่อเนื่องจากคำตอบก่อนหน้า):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label} (คำถามต่อยอด)\n"
            "2. ขยายความและให้คำแนะนำเจาะจงเพิ่มเติมจากคำถามต่อยอด โดยอ้างอิงบริบทเดิมและผังดวงจริง\n"
            "3. ปิดท้ายด้วยหัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' (2 คำถามตัวอย่างในขอบเขตที่ตอบได้ สำหรับการปรึกษาครั้งถัดไป เช่น เช็กวันดี 14 วัน หรืออีกมิติชีวิตที่เด่นในดวง)"
            f"{extra}"
        )

    if service_type == "dream_29":
        return (
            f"งานที่ต้องทำ: ทำนายฝันเชื่อมพื้นดวง 3 ศาสตร์ (โหมด 29 เครดิต) สำหรับ '{profile_label}'\n"
            f"เรื่องราวความฝันของลูกค้า: \"{user_question}\"\n"
            "รูปแบบคำตอบ (ความยาวประมาณ 210–290 คำ — ห้ามใบ้หวยหรือตีเลขเด็ดเด็ดขาด):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label} (ทำนายฝันเชื่อมพื้นดวง)\n"
            "2. ความหมายของสัญลักษณ์หลักในความฝัน (เชิงสัญลักษณ์และจิตใต้สำนึก)\n"
            "3. ความเชื่อมโยงกับพื้นดวงและจังหวะดาวจรปัจจุบันของเจ้าชะตา\n"
            "4. คำแนะนำดูแลใจและเตรียมรับมือในชีวิตประจำวัน\n"
            "5. ปิดท้ายด้วยหัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' (2 คำถามสั้นๆ ในขอบเขตที่ตอบได้ เช่น เจาะลึกด้านการงาน/การเงิน/ความรักที่ความฝันสะท้อน หรือเช็กวันดี 14 วัน — ห้ามเสนอเรื่องเลขเด็ดเด็ดขาด)"
            f"{extra}"
        )

    if service_type == "good_day_29":
        return (
            f"งานที่ต้องทำ: แนะนำวันดี–วันควรระวังส่วนบุคคล / ฤกษ์สะดวก (โหมด 29 เครดิต) สำหรับ '{profile_label}'\n"
            f"กิจกรรมที่ลูกค้าสอบถาม: \"{user_question or 'เช็กวันดีในช่วงนี้'}\"\n"
            "รูปแบบคำตอบ (อ้างอิงเฉพาะข้อมูลใน personal_good_days ห้ามคิดวันเอง):\n"
            f"1. บรรทัดแรก: 📌 ผลการวิเคราะห์สำหรับ: {profile_label} (วันดีส่วนบุคคล / ฤกษ์สะดวก)\n"
            "2. คัดเลือก 'วันเด่นแนะนำ' 2–3 วัน พร้อมระบุเหตุผล (วันธงชัย/อธิบดี/ทักษาศรี-เดช-มนตรี/ดิถีดี)\n"
            "3. ระบุ 'วันที่ควรหลีกเลี่ยงหรือรอบคอบ' พร้อมเหตุผล (วันกาลกิณี/อุบาทว์/โลกาวินาศ)\n"
            "4. คำแนะนำสั้นๆ สำหรับกิจกรรมที่ลูกค้าตั้งใจทำ (และย้ำว่าเป็นการดูฤกษ์สะดวกทั่วไป)\n"
            "5. ปิดท้ายด้วยหัวข้อ '✨ ประเด็นที่อาจอยากลองถามต่อ' (2 คำถามสั้นๆ ในขอบเขตที่ตอบได้ เช่น เจาะลึกทิศทางงาน/การเจรจาในเดือนนี้ — ห้ามเสนอฤกษ์ผ่าคลอดหรือฤกษ์พิธีใหญ่)"
            f"{extra}"
        )

    if service_type == "report_199":
        return (
            f"งานที่ต้องทำ: สร้างรายงานเจาะลึกพื้นดวงและดวงจรรายปี ฉบับสมบูรณ์ (199 เครดิต) สำหรับ '{profile_label}'\n"
            "ข้อกำหนดสำคัญ: ตอบกลับเป็น **JSON เท่านั้น** (ไม่มี Markdown code fence ครอบ) ตามโครงสร้างนี้:\n"
            "{\n"
            f'  "header": "📌 ผลการวิเคราะห์สำหรับ: {profile_label}",\n'
            '  "executive_summary": "สรุปภาพรวมดวงชะตาและจังหวะปีนี้ 1 ย่อหน้า (100–140 คำ)",\n'
            '  "three_systems_profile": {\n'
            '    "seven_numbers_insight": "วิเคราะห์พื้นดวงเลข 7 ตัว 9 ฐาน (100–130 คำ)",\n'
            '    "phrommachat_taksa_insight": "วิเคราะห์พรหมชาติ มหาทักษา และพระเสวยอายุ (100–130 คำ)",\n'
            '    "thai_zodiac_insight": "วิเคราะห์จักราศีลาหิรีและดาวจรใหญ่ (100–130 คำ)"\n'
            "  },\n"
            '  "life_pillars": {\n'
            '    "career": "การงานและเส้นทางเติบโต (100–130 คำ)",\n'
            '    "finance": "การเงินและการบริหารทรัพย์สิน (100–130 คำ)",\n'
            '    "love_relationships": "ความรัก ครอบครัว และคนรอบข้าง (100–130 คำ)",\n'
            '    "health_cautions": "การดูแลสุขภาพและข้อควรระวังเชิงป้องกัน (80–110 คำ)"\n'
            "  },\n"
            '  "yearly_roadmap_quarters": [\n'
            '    {"period": "ไตรมาส 1 (3 เดือนแรก)", "focus": "...", "advice": "..."},\n'
            '    {"period": "ไตรมาส 2 (เดือนที่ 4–6)", "focus": "...", "advice": "..."},\n'
            '    {"period": "ไตรมาส 3 (เดือนที่ 7–9)", "focus": "...", "advice": "..."},\n'
            '    {"period": "ไตรมาส 4 (เดือนที่ 10–12)", "focus": "...", "advice": "..."}\n'
            "  ],\n"
            '  "actionable_checklist": ["คำแนะนำข้อ 1", "คำแนะนำข้อ 2", "คำแนะนำข้อ 3", "คำแนะนำข้อ 4"],\n'
            '  "line_chat_teaser": "ข้อความสรุปสั้น 4–5 บรรทัดสำหรับส่งในแชท LINE พร้อมแจ้งว่าลูกค้าเปิดอ่านรายงาน PDF ฉบับเต็มได้แล้ว"\n'
            "}"
        )

    raise ValueError(f"Unsupported service_type: {service_type}")


def build_reading_prompt(
    full_context: dict[str, Any],
    service_type: str,
    user_question: Optional[str] = None,
    client_context_summary: Optional[str] = None,
    recent_messages: Optional[list[dict[str, str]]] = None,
    soft_guidance_note: Optional[str] = None,
) -> dict[str, str]:
    """
    Assemble complete `(system_instruction, user_prompt)` ready for Gemini API.
    """
    profile_label = full_context["profile_label"]
    chart_payload = _compact_chart_payload(full_context, service_type)
    kb_subset = extract_relevant_kb(full_context, service_type=service_type)

    sections: list[str] = [
        "=== ข้อมูลผังดวง 3 ศาสตร์ที่คำนวณแล้ว (แหล่งความจริงเดียว ห้ามคำนวณเอง) ===",
        json.dumps(chart_payload, ensure_ascii=False, indent=2),
        "",
        "=== คลังความหมายต้นฉบับของญาณดาว (เฉพาะจุดที่ตรงกับดวงนี้) ===",
        json.dumps(kb_subset, ensure_ascii=False, indent=2),
    ]

    # Inject 2-Layer Client Memory (Profile-scoped)
    if client_context_summary and client_context_summary.strip():
        sections.extend(
            [
                "",
                "=== แฟ้มความจำบริบทชีวิตเดิมของโปรไฟล์นี้ (ใช้เพื่อให้คำปรึกษาต่อเนื่อง) ===",
                client_context_summary.strip(),
            ]
        )

    if recent_messages:
        trimmed = recent_messages[-6:]  # last 3 turns (6 messages max)
        history_lines = [
            f"- {m['role']}: {m['content'][:350]}"
            for m in trimmed
            if m.get("content")
        ]
        if history_lines:
            sections.extend(
                [
                    "",
                    "=== ประวัติการสนทนาล่าสุดของโปรไฟล์นี้ ===",
                    "\n".join(history_lines),
                ]
            )

    sections.extend(
        [
            "",
            "=== คำสั่งงานสำหรับรอบนี้ ===",
            _service_task_instruction(
                service_type=service_type,
                profile_label=profile_label,
                user_question=user_question,
                soft_guidance_note=soft_guidance_note,
            ),
        ]
    )

    return {
        "system_instruction": BRAND_SYSTEM_INSTRUCTION.format(
            profile_label=profile_label
        ),
        "user_prompt": "\n".join(sections),
    }


def build_memory_update_prompt(
    profile_label: str,
    existing_summary: Optional[str],
    latest_user_question: str,
    latest_assistant_answer: str,
    interaction_date: str,
) -> dict[str, str]:
    """
    Build a lightweight prompt (for Gemini Flash) to update the Rolling Client
    Context Summary (~150–250 Thai words) for Layer B Memory.
    """
    system_inst = (
        "คุณคือระบบสรุปแฟ้มบริบทลูกค้าภายในของ ญาณดาว (YANDOW AI) "
        "หน้าที่คืออัปเดตแฟ้มความจำระยะยาวให้กระชับ เป็นข้อเท็จจริง และไม่เกิน 220 คำภาษาไทย "
        "เก็บเฉพาะบริบทชีวิตที่ลูกค้าเล่า (เช่น อาชีพ เรื่องที่กำลังตัดสินใจ เป้าหมาย ความกังวลสำคัญ และวันเดือนปีที่ปรึกษา) "
        "ห้ามคัดลอกคำทำนายยาวๆ ลงไป และไม่เก็บข้อมูลอ่อนไหวเกินจำเป็น"
    )
    user_prompt = (
        f"โปรไฟล์: {profile_label}\n"
        f"วันที่ปรึกษาล่าสุด: {interaction_date}\n\n"
        f"แฟ้มความจำเดิม:\n{existing_summary or '(ยังไม่มีข้อมูลเดิม)'}\n\n"
        f"คำถามล่าสุดของลูกค้า:\n{latest_user_question}\n\n"
        f"สรุปคำแนะนำที่ให้ไป (ย่อ):\n{latest_assistant_answer[:500]}\n\n"
        "กรุณาเขียน 'แฟ้มความจำฉบับอัปเดต' เป็นหัวข้อย่อยสั้นๆ กระชับไม่เกิน 220 คำภาษาไทย:"
    )
    return {
        "system_instruction": system_inst,
        "user_prompt": user_prompt,
    }
