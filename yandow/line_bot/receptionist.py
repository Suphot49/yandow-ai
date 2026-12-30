"""
3-Layer Free Receptionist & Customer Support System for YANDOW AI (ญาณดาว).

Layer 1: Zero-Token Instant FAQ Matcher (0 THB cost, instant response)
Layer 2: Receptionist AI (`gemini-3.5-flash-lite`) for natural-language how-to questions
         with a strict NO-FREE-FORTUNE guardrail that converts astrology questions
         seamlessly into the paid service confirmation Flex Card.
Layer 3: Admin Human Handoff — pauses automatic bot replies for 30 minutes per user
         so the human admin can chat cleanly in LINE OA Manager without bot interruptions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Optional

from yandow.ai.gemini_service import GeminiService

ADMIN_PAUSE_MINUTES = 30

# ---------------------------------------------------------------------------
# Layer 3: Human Admin Handoff Triggers
# ---------------------------------------------------------------------------

ADMIN_HANDOFF_PATTERNS = [
    r"ติดต่อแอดมิน",
    r"คุยกับแอดมิน",
    r"ขอคุยกับแอดมิน",
    r"เรียกแอดมิน",
    r"คุยกับคน",
    r"คุยกับเจ้าหน้าที่",
    r"ติดต่อเจ้าหน้าที่",
    r"โอนเงินผิด",
    r"โอนผิดยอด",
    r"โอนผิดบัญชี",
    r"สลิปไม่ผ่าน",
    r"สลิปมีปัญหา",
    r"เครดิตไม่เข้า",
    r"เงินไม่เข้า",
    r"ขอคืนเงิน",
    r"ขอคืนเครดิต",
]


def is_admin_handoff_request(text: str) -> bool:
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return any(re.search(pat, cleaned, flags=re.IGNORECASE) for pat in ADMIN_HANDOFF_PATTERNS)


# ---------------------------------------------------------------------------
# Layer 1: Zero-Token Instant FAQ Matcher
# ---------------------------------------------------------------------------

FAQ_RULES: list[tuple[list[str], str]] = [
    (
        [r"วิธีใช้", r"ใช้งานยังไง", r"เล่นยังไง", r"เริ่มยังไง", r"เริ่มต้นยังไง", r"คู่มือ", r"^help$", r"ช่วยเหลือ"],
        (
            "📘 วิธีใช้งาน ญาณดาว (YANDOW AI) ง่ายๆ ใน 4 ขั้นตอนครับ:\n\n"
            "1️⃣ ผูกดวงฟรี (1 ครั้ง): กดปุ่ม 'จัดการดวงชะตา' ด้านล่าง → ใส่วันเดือนปีเกิด (และเวลาเกิดถ้าทราบ) รับการ์ดพื้นดวง 3 ศาสตร์ + สรุปฟรีทันที\n"
            "2️⃣ เติมเครดิต: กดปุ่ม 'เติมเครดิต' → เลือกแพ็กเกจ → สแกน PromptPay QR แล้วส่งภาพสลิปต้นฉบับในแชท เครดิตเข้าออโต้ใน 2–3 วินาที\n"
            "3️⃣ เลือกบริการ: กด 'ถามดวง AI' (29฿/49฿), 'ฝัน & วันดี' (29฿), หรือ 'รายงานเจาะลึก PDF' (199฿)\n"
            "4️⃣ ยืนยันก่อนหักเครดิต: ทุกคำถามจะมีหน้าต่างทวนคำถามให้กดยืนยันก่อนเสมอ ไม่มีหักพลาดครับ ✅"
        ),
    ),
    (
        [r"ราคา", r"กี่บาท", r"ค่าบริการ", r"แพ็กเกจ", r"ค่าครู", r"โปรโมชั่น"],
        (
            "💎 อัตราค่าบริการ ญาณดาว (1 เครดิต = 1 บาท):\n\n"
            "🎁 ผูกดวง 3 ศาสตร์ + การ์ดพื้นดวง + สรุปเบื้องต้น: ฟรี 1 ครั้ง (ดวงหลัก)\n"
            "• ถามกระชับ 1 ประเด็น: 29 เครดิต\n"
            "• ถามเจาะลึก 3 ศาสตร์ + แถมถามต่อยอดฟรี 1 ครั้ง: 49 เครดิต\n"
            "• ทำนายฝันเชื่อมพื้นดวง (ไม่ใบ้หวย): 29 เครดิต\n"
            "• เช็กวันดี–วันระวังส่วนบุคคล 14 วัน (ฤกษ์สะดวก): 29 เครดิต\n"
            "• รายงานเจาะลึกพื้นดวง & ดวงจรรายปี (PDF 3 หน้า): 199 เครดิต\n\n"
            "💳 แพ็กเกจเติมเครดิต (อายุ 12 เดือน Rolling):\n"
            "49฿ (49 เครดิต) · 99฿ (105 เครดิต) · 199฿ (215 เครดิต) · 399฿ (450 เครดิต)"
        ),
    ),
    (
        [r"ไม่รู้เวลาเกิด", r"ไม่ทราบเวลาเกิด", r"จำเวลาเกิดไม่ได้", r"ไม่มีเวลาเกิด"],
        (
            "🌟 ไม่ทราบเวลาเกิดก็ดูดวงได้ครับ!\n\n"
            "ตอนกรอกข้อมูลในหน้า 'จัดการดวงชะตา' เพียงติ๊กช่อง 'ไม่ทราบเวลาเกิดแน่ชัด' "
            "ระบบจะคำนวณเลข 7 ตัว 9 ฐาน, พรหมชาติ และตำแหน่งดาวราศีจักรลาหิรีให้ครบถ้วน "
            "(โดยเว้นเฉพาะลัคนาที่ต้องใช้เวลาเกิดครับ)\n\n"
            "✨ หากภายหลังไปทราบเวลาเกิดจริง สามารถกลับมากด '✏️ แก้ไข' ได้ฟรี 2 ครั้งโดยไม่เสียประวัติแชทเดิมครับ"
        ),
    ),
    (
        [r"เครดิตหมดอายุ", r"อายุกี่เดือน", r"เครดิตอยู่ได้", r"หมดอายุเมื่อไร", r"หมดอายุวันไหน"],
        (
            "⏳ กติกาอายุเครดิตของญาณดาว (12-Month Rolling):\n\n"
            "• เครดิตมีอายุ 12 เดือน (365 วัน) นับจากวันที่เติมครั้งล่าสุด\n"
            "• ทุกครั้งที่เติมเครดิตเพิ่ม เครดิตคงเหลือทั้งหมดจะถูกต่ออายุเพิ่มเป็น 12 เดือนอัตโนมัติครับ\n"
            "• ตรวจสอบยอดคงเหลือและวันหมดอายุได้ตลอดเวลาที่ปุ่ม 'ประวัติ & สมุด' → แท็บ 'สมุดเครดิต' ครับ"
        ),
    ),
    (
        [r"แก้วันเกิด", r"แก้เวลาเกิด", r"ใส่ข้อมูลผิด", r"ใส่วันเกิดผิด", r"ลบดวง", r"ลบโปรไฟล์", r"ลบประวัติ"],
        (
            "✏️ วิธีแก้ไขหรือลบข้อมูลดวงชะตา:\n\n"
            "กดปุ่ม 'จัดการดวงชะตา' ด้านล่าง จะเห็นปุ่มบนการ์ดของแต่ละดวงโดยตรงครับ:\n"
            "• ✏️ แก้ไขชื่อเรียกโปรไฟล์: ฟรีตลอด ไม่จำกัดครั้ง\n"
            "• ✏️ แก้ไขวัน/เวลา/เพศ/จังหวัดเกิด: ฟรี 2 ครั้งแรกต่อดวง (ครั้งที่ 3 เป็นต้นไป 29 เครดิต) ระบบจะคำนวณผังดวงใหม่และอัปเดตการ์ดหลักให้อัตโนมัติ\n"
            "• 🗑 ลบดวง / ลบประวัติแชท: กดลบได้ทันทีทุกเมื่อตามสิทธิ์ PDPA ครับ"
        ),
    ),
    (
        [r"เติมเงินยังไง", r"เติมเครดิตยังไง", r"โอนยังไง", r"ส่งสลิปยังไง", r"จ่ายเงินยังไง", r"ชำระเงินยังไง"],
        (
            "💳 วิธีเติมเครดิตด้วย PromptPay QR (ตรวจสลิปอัตโนมัติ):\n\n"
            "1. กดปุ่ม 'เติมเครดิต' ด้านล่าง แล้วเลือกแพ็กเกจที่ต้องการ\n"
            "2. สแกน PromptPay QR โอนยอดตามแพ็กเกจ (QR ใช้ได้ภายใน 24 ชม.)\n"
            "3. โอนเสร็จแล้ว กดส่ง 'ภาพสลิปต้นฉบับ' เข้ามาในแชทนี้ (หรืออัปโหลดในหน้า LIFF)\n"
            "✅ ระบบจะตรวจสอบสลิปและเติมเครดิตให้อัตโนมัติใน 2–3 วินาทีครับ"
        ),
    ),
]


def match_instant_faq(text: str) -> Optional[str]:
    """Return an instant zero-token FAQ answer if text matches common support patterns."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    for patterns, answer in FAQ_RULES:
        if any(re.search(pat, cleaned, flags=re.IGNORECASE) for pat in patterns):
            return answer
    return None


# ---------------------------------------------------------------------------
# Layer 2: Receptionist AI (`gemini-3.5-flash-lite`) with Strict Guardrail
# ---------------------------------------------------------------------------

RECEPTIONIST_SYSTEM_PROMPT = """คุณคือ "ผู้ช่วยญาณดาว" แผนกต้อนรับและตอบข้อสงสัยวิธีใช้งานของ LINE OA ญาณดาว (YANDOW AI)

บทบาทและขอบเขตของคุณ (เคร่งครัด):
1. ตอบคำถามเกี่ยวกับ **วิธีใช้งาน บริการ ราคา การเติมเครดิต การผูกดวง/แก้ไข/ลบดวง และขอบเขตบริการ** ของญาณดาวเท่านั้น ด้วยน้ำเสียงสุภาพ กระชับ ชัดเจน (ไม่เกิน 5–7 บรรทัด)
2. **ห้ามดูดวง ห้ามทำนายอนาคต ห้ามตีความฝัน ห้ามบอกฤกษ์ดี ห้ามให้คำปรึกษาชีวิตเชิงโหราศาสตร์** ในโหมดต้อนรับนี้เด็ดขาด!
3. หากลูกค้าพิมพ์คำถามที่ต้องการดูดวง/ทำนายฝัน/เช็กวันดี/ถามเรื่องการงาน-การเงิน-ความรักของตนเองเข้ามา → ให้ตอบ `intent = "fortune_question"` และเขียนข้อความเชิญชวนสุภาพสั้นๆ 1–2 ประโยค ให้ลูกค้ากดเลือกโหมดบริการด้านล่างเพื่อให้ระบบดึงผังดวง 3 ศาสตร์มาวิเคราะห์ให้ครบถ้วน
4. หากลูกค้าแจ้งปัญหาการโอนเงิน สลิปไม่ผ่าน โอนผิดยอด ขอคืนเงิน หรือต้องการคุยกับเจ้าหน้าที่ → ให้ตอบ `intent = "admin_handoff"`

ข้อมูลจริงของญาณดาวสำหรับอ้างอิง (ห้ามแต่งข้อมูลเอง):
- ผูกดวง 3 ศาสตร์ไทย (เลข 7 ตัว 9 ฐาน + พรหมชาติ + โหราศาสตร์ไทยจักราศีลาหิรี) ฟรี 1 ครั้งสำหรับดวงหลัก พร้อมการ์ด PNG และบทวิเคราะห์เบื้องต้น
- เพิ่มดวงคนในครอบครัว/แฟน/เพื่อนได้ฟรี สูงสุด 5 ดวงต่อบัญชี LINE (เสียเครดิตเฉพาะตอนถามคำถามหรือออกรายงาน)
- ไม่ทราบเวลาเกิดก็ผูกดวงและดูดวงได้ (ติ๊ก 'ไม่ทราบเวลาเกิดแน่ชัด')
- แก้ไขโปรไฟล์: แก้ชื่อฟรีตลอด, แก้วัน/เวลา/จังหวัดเกิดฟรี 2 ครั้งแรกต่อดวง (ครั้งที่ 3+ เสีย 29 เครดิต), ลบดวง/ลบประวัติได้เองทุกเมื่อตามสิทธิ์ PDPA
- ราคาบริการ (1 เครดิต = 1 บาท): ถามกระชับ 29 เครดิต, เจาะลึก 3 ศาสตร์ + ถามต่อยอดฟรี 1 ครั้ง 49 เครดิต, ทำนายฝันเชื่อมพื้นดวง 29 เครดิต, เช็กวันดี 14 วัน 29 เครดิต, รายงานเจาะลึก PDF 3 หน้า 199 เครดิต
- แพ็กเกจเติมเครดิต: 49฿ (49 เครดิต), 99฿ (105 เครดิต), 199฿ (215 เครดิต), 399฿ (450 เครดิต) — เครดิตมีอายุ 12 เดือน Rolling ต่ออายุทุกครั้งที่เติมเพิ่ม
- ชำระเงินด้วย PromptPay QR (ใช้ได้ 24 ชม.) โอนแล้วส่งภาพสลิปต้นฉบับในแชท ระบบตรวจอัตโนมัติใน 2–3 วินาที
- ทุกคำถามมีการ์ดทวนคำถามให้กดยืนยันก่อนหักเครดิตเสมอ
- ขอบเขตที่งดให้บริการ: ไม่ใบ้หวย/เลขเด็ด/พนัน, ไม่วางฤกษ์ผ่าคลอด/แต่งงาน/ลงเสาเอก, ไม่วินิจฉัยโรค/แนะนำหยุดยาแพทย์, ไม่ชี้เป้าหุ้น/คริปโต

รูปแบบคำตอบ: ส่งกลับเป็น JSON วัตถุเดียวเท่านั้น:
{"intent": "support" | "fortune_question" | "admin_handoff", "reply_th": "ข้อความตอบกลับภาษาไทยที่สุภาพและกระชับ"}
"""


@dataclass(frozen=True)
class ReceptionistOutcome:
    intent: str  # "support" | "fortune_question" | "admin_handoff"
    reply_th: str
    used_ai: bool = False


def run_receptionist_ai(
    ai_service: GeminiService,
    user_text: str,
    has_profile: bool,
    profile_label: Optional[str] = None,
) -> Optional[ReceptionistOutcome]:
    """
    Ask the low-cost Flash Receptionist AI to classify intent and answer how-to questions.
    Returns None on error so the caller can gracefully fall back to standard menus.
    """
    cleaned = (user_text or "").strip()
    if not cleaned:
        return None

    context_line = (
        f"สถานะลูกค้า: ผูกดวงแล้ว (ดวงที่ใช้งานอยู่: {profile_label})"
        if has_profile and profile_label
        else "สถานะลูกค้า: ยังไม่ได้ผูกดวง"
    )
    user_prompt = f"{context_line}\nข้อความจากลูกค้า: {cleaned[:500]}"

    try:
        raw_text, _in, _out = ai_service.call_model(
            ai_service.flash_model,
            RECEPTIONIST_SYSTEM_PROMPT,
            user_prompt,
            expect_json=True,
        )
        # Strip accidental markdown code fences if present
        body = raw_text.strip()
        if body.startswith("```"):
            body = re.sub(r"^```(?:json)?\s*|\s*```$", "", body, flags=re.DOTALL).strip()
        parsed: dict[str, Any] = json.loads(body)
        intent = str(parsed.get("intent", "support")).strip()
        if intent not in ("support", "fortune_question", "admin_handoff"):
            intent = "support"
        reply_th = str(parsed.get("reply_th", "")).strip()
        if not reply_th:
            return None
        return ReceptionistOutcome(intent=intent, reply_th=reply_th, used_ai=True)
    except Exception:
        return None
