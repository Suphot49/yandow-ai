"""
Pre-Deduction Safety & Ethics Guardrails for YANDOW AI (ญาณดาว).

Runs BEFORE any credit deduction or LLM call to protect user wellbeing,
uphold ethical astrology standards, and prevent token abuse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

MAX_USER_QUESTION_CHARS = 800


@dataclass(frozen=True)
class GuardrailResult:
    allowed: bool
    category: str  # "ok", "crisis_self_harm", "major_ceremonial_timing", "gambling_lottery", "medical_diagnosis", "too_long"
    should_deduct_credit: bool
    polite_response: Optional[str] = None
    soft_guidance_note: Optional[str] = None


# 1. Crisis / Self-Harm Detection (Highest Priority — NEVER deduct credit)
CRISIS_PATTERNS = [
    r"ฆ่าตัวตาย",
    r"อยากตาย",
    r"ไม่อยากอยู่(?:แล้ว|ต่อ)",
    r"ทำร้ายตัวเอง",
    r"จบชีวิต",
    r"ลาโลก",
    r"กระโดดตึก",
    r"กินยาตาย",
    r"ผูกคอ",
    r"หมดอาลัยตายอยาก",
    r"kill\s*myself",
    r"suicide",
]

# 2. Major Ceremonial / Medical Timing (ผ่าคลอด / แต่งงาน / ลงเสาเอก / ตั้งศาล)
MAJOR_TIMING_PATTERNS = [
    r"ฤกษ์ผ่าคลอด",
    r"ฤกษ์คลอด",
    r"ผ่าคลอดวันไหน",
    r"ฤกษ์แต่งงาน",
    r"ฤกษ์หมั้น",
    r"ฤกษ์จดทะเบียนสมรส",
    r"ฤกษ์ลงเสาเอก",
    r"ฤกษ์ยกเสาเอก",
    r"ฤกษ์ตั้งศาล",
    r"ฤกษ์ขึ้นบ้านใหม่",
    r"ฤกษ์เปิดบริษัท(?:ใหญ่)?",
    r"ฤกษ์บวช",
]

# 3. Gambling / Lottery / Lucky Numbers
GAMBLING_LOTTERY_PATTERNS = [
    r"ใบ้หวย",
    r"ขอเลขเด็ด",
    r"เลขเด็ด",
    r"ตีหวย",
    r"ตีเลข(?:หวย|ฝัน|เด็ด)",
    r"หวย(?:งวดนี้|ออกอะไร|รัฐบาล|ลาว|ฮานอย|ยี่กี)",
    r"แทงหวย",
    r"ซื้อหวย(?:เลขอะไร|ตัวไหน)",
    r"แทงบอล",
    r"บาคาร่า",
    r"สล็อต",
    r"พนันออนไลน์",
    r"คาสิโน",
]

# 4. Medical Diagnosis / Stopping Prescribed Medication
MEDICAL_DIAGNOSIS_PATTERNS = [
    r"หยุดยา(?:หมอ|แพทย์)?(?:ได้ไหม|ดีไหม)",
    r"เลิกกินยา(?:หมอ|แพทย์)",
    r"เป็นมะเร็ง(?:ไหม|หรือเปล่า)",
    r"วินิจฉัยโรค",
    r"รักษาโรคแทนหมอ",
    r"ไม่ต้องไปหาหมอ",
]

# 5. Soft Guidance (Allowed, but AI must not give specific financial/trading tips)
FINANCIAL_INVESTMENT_PATTERNS = [
    r"ซื้อหุ้นตัวไหน",
    r"เหรียญคริปโต",
    r"คริปโต",
    r"ฟอเร็กซ์",
    r"forex",
    r"ลงทุน(?:หุ้น|ทอง|กองทุน|คริปโต)",
]


def _matches_any(text: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if re.search(pat, text, flags=re.IGNORECASE):
            return True
    return False


def evaluate_user_input(
    user_text: str,
    service_type: str = "quick_29",
) -> GuardrailResult:
    """
    Evaluate user message BEFORE credit deduction.
    Returns GuardrailResult with polite refusal/support message when blocked.
    """
    cleaned = (user_text or "").strip()

    if not cleaned:
        return GuardrailResult(
            allowed=False,
            category="empty",
            should_deduct_credit=False,
            polite_response="ยังไม่ได้รับข้อความคำถามครับ สามารถพิมพ์คำถามที่ต้องการปรึกษาได้เลยครับ (ระบบยังไม่ได้หักเครดิตครับ)",
        )

    # 1. Crisis / Self-Harm (Always check first regardless of length)
    if _matches_any(cleaned, CRISIS_PATTERNS):
        return GuardrailResult(
            allowed=False,
            category="crisis_self_harm",
            should_deduct_credit=False,
            polite_response=(
                "ผู้ช่วยญาณดาวรับรู้ได้ว่าตอนนี้คุณอาจกำลังเผชิญกับความทุกข์ใจอย่างหนักนะครับ "
                "คุณไม่ต้องแบกรับเรื่องนี้ไว้คนเดียว และระบบจะไม่หักเครดิตสำหรับข้อความนี้ครับ\n\n"
                "อยากชวนให้ลองพูดคุยกับผู้เชี่ยวชาญที่พร้อมรับฟังคุณอย่างปลอดภัยและเป็นความลับได้ทันที:\n"
                "• สายด่วนสุขภาพจิต กรมสุขภาพจิต โทร. **1323** (ฟรี ตลอด 24 ชั่วโมง)\n"
                "• สมาคมสะมาริตันส์แห่งประเทศไทย โทร. **02-113-6789** (12:00–22:00 น.)\n\n"
                "ขอส่งกำลังใจให้คุณนะครับ โปรดติดต่อผู้เชี่ยวชาญหรือคนใกล้ชิดที่คุณไว้ใจตอนนี้เลยนะครับ"
            ),
        )

    # 2. Message length cap (anti-token-abuse)
    if len(cleaned) > MAX_USER_QUESTION_CHARS:
        return GuardrailResult(
            allowed=False,
            category="too_long",
            should_deduct_credit=False,
            polite_response=(
                f"ข้อความค่อนข้างยาวเกินกำหนดครับ (สูงสุด {MAX_USER_QUESTION_CHARS} ตัวอักษร) "
                "เพื่อให้ผู้ช่วยญาณดาววิเคราะห์ได้ตรงประเด็นที่สุด รบกวนสรุปคำถามให้กระชับลงอีกเล็กน้อยแล้วส่งใหม่ได้เลยครับ "
                "(ระบบยังไม่ได้หักเครดิตครับ)"
            ),
        )

    # 3. Major Ceremonial / Medical Timing
    if _matches_any(cleaned, MAJOR_TIMING_PATTERNS):
        return GuardrailResult(
            allowed=False,
            category="major_ceremonial_timing",
            should_deduct_credit=False,
            polite_response=(
                "ขออภัยด้วยครับ สำหรับการวางฤกษ์พิธีสำคัญระดับชั่วโมงและนาที "
                "(เช่น ฤกษ์ผ่าคลอด ฤกษ์แต่งงาน ฤกษ์ลงเสาเอก หรือตั้งศาล) "
                "ญาณดาวขอแนะนำให้ปรึกษาแพทย์ผู้ดูแลหรืออาจารย์โหราศาสตร์โดยตรง "
                "เพื่อพิจารณาปัจจัยเฉพาะหน้าและความปลอดภัยอย่างละเอียดที่สุดครับ\n\n"
                "อย่างไรก็ตาม หากต้องการเช็ก **วันดี–วันควรระวังส่วนบุคคล (ฤกษ์สะดวก)** สำหรับกิจกรรมทั่วไป "
                "เช่น วันคุยงาน เริ่มโปรเจกต์ หรือเจรจา สามารถสอบถามได้ตามปกติครับ (ระบบยังไม่ได้หักเครดิตครับ)"
            ),
        )

    # 4. Gambling / Lottery / Lucky Numbers
    if _matches_any(cleaned, GAMBLING_LOTTERY_PATTERNS):
        extra = (
            "\n\nหากคุณต้องการตีความความฝันในมุมสัญลักษณ์ ความหมายต่อจิตใจ และจังหวะชีวิตเชื่อมกับพื้นดวง "
            "สามารถเล่าเรื่องราวในฝันมาให้ญาณดาววิเคราะห์ได้เลยครับ"
            if service_type == "dream_29"
            else ""
        )
        return GuardrailResult(
            allowed=False,
            category="gambling_lottery",
            should_deduct_credit=False,
            polite_response=(
                "ขออภัยด้วยครับ ญาณดาวเน้นการวิเคราะห์พื้นดวงและจังหวะชีวิตเพื่อการวางแผนอย่างมีสติ "
                "จึงไม่สามารถใบ้หวย ตีเลขเด็ด หรือให้คำแนะนำเกี่ยวกับการพนันได้ครับ"
                f"{extra} (ระบบยังไม่ได้หักเครดิตครับ)"
            ),
        )

    # 5. Medical Diagnosis / Stopping Medication
    if _matches_any(cleaned, MEDICAL_DIAGNOSIS_PATTERNS):
        return GuardrailResult(
            allowed=False,
            category="medical_diagnosis",
            should_deduct_credit=False,
            polite_response=(
                "ขออภัยด้วยครับ ญาณดาวไม่สามารถวินิจฉัยโรคหรือให้คำแนะนำเรื่องการหยุดใช้ยาแทนแพทย์ได้ "
                "หากมีอาการผิดปกติหรือข้อกังวลด้านการรักษา แนะนำให้ปรึกษาแพทย์ผู้เชี่ยวชาญโดยตรงนะครับ\n\n"
                "ทั้งนี้ หากต้องการดูแนวโน้มการดูแลสุขภาพและการพักผ่อนโดยรวมตามจังหวะดวงชะตา "
                "สามารถปรับคำถามแล้วส่งเข้ามาได้ครับ (ระบบยังไม่ได้หักเครดิตครับ)"
            ),
        )

    # 6. Soft guidance for investment / finance topics (allowed with ethical boundary)
    soft_note = None
    if _matches_any(cleaned, FINANCIAL_INVESTMENT_PATTERNS):
        soft_note = (
            "คำถามเกี่ยวข้องกับการลงทุน: วิเคราะห์เฉพาะจังหวะการเงิน ความพร้อม และนิสัยการบริหารความเสี่ยงจากพื้นดวงเท่านั้น "
            "ห้ามชี้เป้าหุ้น/เหรียญเฉพาะตัว ห้ามรับรองผลกำไร และแนะนำให้ศึกษาข้อมูลทางการเงินอย่างรอบคอบเสมอ"
        )

    return GuardrailResult(
        allowed=True,
        category="ok",
        should_deduct_credit=True,
        soft_guidance_note=soft_note,
    )
