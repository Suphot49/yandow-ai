"""
Verification Tests for Step 3:
Original SVG Charts, Free Hook Card (PNG), and Deep Report (PDF 199฿).
"""

import datetime
from pathlib import Path

from yandow.engine import BirthProfileInput, build_full_reading_context, build_natal_chart
from yandow.renderer import (
    export_deep_report_pdf,
    export_free_hook_card_png,
    render_thai_zodiac_wheel_svg,
)

SAMPLE_REPORT_CONTENT = {
    "header": "📌 ผลการวิเคราะห์สำหรับ: คุณเอ (ตัวอย่าง)",
    "executive_summary": (
        "ภาพรวมดวงชะตาในรอบปีอายุย่าง 23 ปีนี้ เป็นจังหวะสำคัญแห่งการวางรากฐานและฝึกความรอบคอบ "
        "โดยมีพลังจากพระเสวยอายุพฤหัสบดีที่เป็นศรีจรและดาวพฤหัสบดีจรกลับราศีเดิมคอยประคับประคอง "
        "แม้จะมีบททดสอบด้านอารมณ์และความรับผิดชอบจากดาวเสาร์จรทับจันทร์เดิม แต่หากวางแผนเป็นขั้นตอน "
        "คุณจะสามารถเปลี่ยนความท้าทายให้กลายเป็นความมั่นคงในระยะยาวได้อย่างงดงามครับ"
    ),
    "three_systems_profile": {
        "seven_numbers_insight": (
            "จากรหัสดวง 7-6-2 พื้นดวงมีความอดทนและรับผิดชอบสูง โดยมีฐานกำลังเด่นถึง 3 ตำแหน่ง "
            "ได้แก่ ราชาโชค (ฐาน 11), มหาอุจจ์ (ฐาน 13) และโสฬสมงคล (ฐาน 16) ในปีนี้อายุย่างตกช่องที่ 2 "
            "เชื่อมภพหินะ-กดุมภะ-สุภะ แม้จะมีจุดให้ต้องปรับปรุงรายละเอียด แต่มีฐานราชาโชครองรับทำให้ผ่านพ้นได้ด้วยดี"
        ),
        "phrommachat_taksa_insight": (
            "ปีวอกธาตุเหล็กมีไหวพริบแก้ปัญหาเก่ง ในรอบปีนี้พระเสวยอายุคือดาวพฤหัสบดีซึ่งเป็นศรีจร "
            "ช่วยเปิดโอกาสทางความรู้และการสนับสนุนจากผู้ใหญ่ ส่วนพระแทรกคือดาวจันทร์ที่เป็นกาลกิณีจร "
            "จึงควรใส่ใจเรื่องอารมณ์และความชัดเจนในการสื่อสารกับคนใกล้ชิดเป็นพิเศษ"
        ),
        "thai_zodiac_insight": (
            "ดาวอาทิตย์สถิตราศีพฤษภและดาวจันทร์สถิตราศีมีน พร้อมกลุ่มดาวอังคาร ศุกร์ เสาร์ชุมนุมในราศีเมถุน "
            "สะท้อนศักยภาพด้านการสื่อสารและการคิดวิเคราะห์ ในปีนี้ดาวพฤหัสบดีจรกลับราศีสิงห์ทับพฤหัสบดีเดิม "
            "ช่วยเสริมการเรียนรู้ ขณะที่ดาวเสาร์จรทับจันทร์เดิมชวนให้ฝึกความสงบและจัดลำดับความสำคัญให้ชัดเจน"
        ),
    },
    "life_pillars": {
        "career": (
            "เป็นปีที่เหมาะกับการสะสมผลงาน พัฒนาทักษะเฉพาะทาง และเรียนรู้ระบบงานอย่างลึกซึ้ง "
            "ผู้ใหญ่มีแนวโน้มเห็นความตั้งใจของคุณ หลีกเลี่ยงการรีบตัดสินใจเปลี่ยนเส้นทางด้วยอารมณ์ชั่ววูบ"
        ),
        "finance": (
            "ฐานกดุมภะมีราชาโชครองรับ ทำให้ยังมีช่องทางรายรับหรือแรงสนับสนุนเข้ามาเรื่อยๆ "
            "แต่ควรแบ่งสัดส่วนเงินออมและเงินสำรองให้ชัดเจนเพื่อรองรับค่าใช้จ่ายจุกจิกเฉพาะหน้า"
        ),
        "love_relationships": (
            "ความสัมพันธ์ต้องอาศัยความใจเย็นและการรับฟังอย่างเปิดใจ เนื่องจากดาวจันทร์ได้รับแรงกดดันจากดาวเสาร์จร "
            "หากสื่อสารด้วยความตรงไปตรงมาและอ่อนโยนจะช่วยลดความเข้าใจคลาดเคลื่อนได้มาก"
        ),
        "health_cautions": (
            "เน้นการพักผ่อนให้เพียงพอ จัดตารางนอนให้เป็นเวลา และผ่อนคลายความเครียดสะสมจากการคิดมาก "
            "หากมีอาการเหนื่อยล้าต่อเนื่องควรตรวจสุขภาพประจำปีและดูแลตามคำแนะนำแพทย์ครับ"
        ),
    },
    "yearly_roadmap_quarters": [
        {
            "period": "ไตรมาส 1 (เดือนที่ 1–3)",
            "focus": "จัดระเบียบเป้าหมายและวางแผนสำรอง",
            "advice": "ทบทวนภาระงานและแผนการเงินให้เป็นระบบ เริ่มพัฒนาทักษะหลักที่จะใช้ต่อยอดตลอดทั้งปี",
        },
        {
            "period": "ไตรมาส 2 (เดือนที่ 4–6)",
            "focus": "ลงมือสร้างผลงานและบริหารความสัมพันธ์",
            "advice": "สื่อสารกับทีมงานและคนรอบข้างอย่างชัดเจน รอบคอบเรื่องเอกสารและข้อตกลงต่างๆ",
        },
        {
            "period": "ไตรมาส 3 (เดือนที่ 7–9)",
            "focus": "จังหวะขยับขยายและรับแรงหนุนจากผู้ใหญ่",
            "advice": "นำเสนอไอเดียหรือผลงานที่เตรียมไว้ มีโอกาสได้รับคำแนะนำดีๆ หรือโอกาสใหม่ที่น่าสนใจ",
        },
        {
            "period": "ไตรมาส 4 (เดือนที่ 10–12)",
            "focus": "เก็บเกี่ยวผลลัพธ์และเตรียมก้าวสู่รอบปีใหม่",
            "advice": "สรุปบทเรียนตลอดปี จัดสมดุลการเงินและให้รางวัลตัวเองด้วยการพักผ่อนอย่างเต็มที่",
        },
    ],
    "actionable_checklist": [
        "วางแผนการเงินแบบแบ่งบัญชีออมแยกต่างหากตั้งแต่ต้นเดือน เพื่อเสริมพลังฐานกดุมภะ-ราชาโชค",
        "ใช้จังหวะพฤหัสบดีจรกลับราศีเดิมในการลงคอร์สเรียน อ่านหนังสือ หรืออัปเดตทักษะอาชีพ",
        "จัดเวลาพักผ่อนและฝึกสติวันละ 10–15 นาที เพื่อลดแรงกดดันจากดาวเสาร์จรทับจันทร์เดิม",
        "สื่อสารเรื่องสำคัญเป็นลายลักษณ์อักษรและตรวจสอบรายละเอียดก่อนตกลงทุกครั้ง",
    ],
    "line_chat_teaser": "📌 ผลการวิเคราะห์สำหรับ: คุณเอ (ตัวอย่าง)\nรายงานเจาะลึกฉบับสมบูรณ์พร้อมให้อ่านแล้วครับ",
}


def test_svg_wheel_both_themes_and_lagna_modes():
    p_known = BirthProfileInput(
        label="คุณเอ (มีเวลาเกิด)",
        birth_date=datetime.date(1994, 11, 8),
        birth_time=datetime.time(4, 15),
        birth_time_known=True,
        gender="female",
        birth_province="กรุงเทพมหานคร",
    )
    n_known = build_natal_chart(p_known)
    svg_dark = render_thai_zodiac_wheel_svg(n_known["thai_zodiac"], theme="dark")
    assert "<svg" in svg_dark and "ลั" in svg_dark and "ญาณดาว" in svg_dark

    p_unknown = BirthProfileInput(
        label="คุณเอ (ไม่รู้เวลา)",
        birth_date=datetime.date(2004, 5, 15),
        birth_time=None,
        birth_time_known=False,
        gender="female",
        birth_province="พระนครศรีอยุธยา",
    )
    n_unknown = build_natal_chart(p_unknown)
    svg_light = render_thai_zodiac_wheel_svg(n_unknown["thai_zodiac"], theme="light")
    assert "<svg" in svg_light and "จักราศีลาหิรี" in svg_light


def test_export_free_card_png_and_deep_report_pdf(tmp_path: Path):
    profile = BirthProfileInput(
        label="คุณเอ (ตัวอย่าง)",
        birth_date=datetime.date(2004, 5, 15),
        birth_time=None,
        birth_time_known=False,
        gender="female",
        birth_province="พระนครศรีอยุธยา",
    )
    natal = build_natal_chart(profile)
    full_ctx = build_full_reading_context(natal, target_date=datetime.date(2026, 12, 28))

    png_out = tmp_path / "free_card.png"
    pdf_out = tmp_path / "deep_report.pdf"

    export_free_hook_card_png(full_ctx, png_out)
    export_deep_report_pdf(full_ctx, SAMPLE_REPORT_CONTENT, pdf_out)

    assert png_out.exists()
    assert png_out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert png_out.stat().st_size > 20_000

    assert pdf_out.exists()
    assert pdf_out.read_bytes()[:4] == b"%PDF"
    assert pdf_out.stat().st_size > 20_000
