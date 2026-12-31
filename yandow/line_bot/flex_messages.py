"""
Branded LINE Flex Message Builders for YANDOW AI (ญาณดาว).

Palette: Midnight Indigo (#0F172A), Burnished Gold (#C8A24A), Warm Ivory (#FAF7F0).
"""

from __future__ import annotations

from typing import Any, Optional

from yandow.payment.packages import TOPUP_PACKAGES


def text_message(
    text: str,
    quick_reply_items: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    msg: dict[str, Any] = {"type": "text", "text": text[:4900]}
    if quick_reply_items:
        msg["quickReply"] = {"items": quick_reply_items[:13]}
    return msg


def quick_reply_postback(label: str, data: str, display_text: Optional[str] = None) -> dict[str, Any]:
    action: dict[str, Any] = {"type": "postback", "label": label[:20], "data": data}
    if display_text:
        action["displayText"] = display_text
    return {"type": "action", "action": action}


def quick_reply_camera_roll(label: str = "🖼 เลือกส่งภาพสลิป") -> dict[str, Any]:
    """Native LINE Quick Reply that opens the user's photo gallery directly to send a bank slip."""
    return {"type": "action", "action": {"type": "cameraRoll", "label": label[:20]}}


def build_follow_greeting_text() -> dict[str, Any]:
    """Warm opening greeting text sent immediately alongside the Welcome Flex Card on follow."""
    return text_message(
        "สวัสดีครับ ยินดีต้อนรับสู่ ญาณดาว (YANDOW AI) ✨\n"
        "ที่ปรึกษาโหราศาสตร์ไทย 3 ศาสตร์ตลอด 24 ชม. ครับ\n\n"
        "เริ่มต้นใช้งานง่ายๆ เพียงกดปุ่มด้านล่างเพื่อใส่ข้อมูลวันเกิดสำหรับผูกดวง "
        "รับการ์ดสรุปพื้นดวงและคำวิเคราะห์ฟรี 1 ครั้งได้เลยครับ\n\n"
        "💡 หากสงสัยวิธีใช้งานหรือราคา พิมพ์ถามในแชทนี้ได้ฟรีตลอด 24 ชม. ครับ"
    )


def build_welcome_flex(liff_url: str) -> dict[str, Any]:
    return {
        "type": "flex",
        "altText": "ยินดีต้อนรับสู่ ญาณดาว (YANDOW AI) — ใส่วันเกิดเพื่อผูกดวง 3 ศาสตร์ฟรี",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "18px",
                "contents": [
                    {"type": "text", "text": "✦ ญาณดาว (YANDOW AI)", "color": "#F5E1A4", "weight": "bold", "size": "lg", "wrap": True},
                    {"type": "text", "text": "ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต", "color": "#CBD5E1", "size": "xs", "margin": "sm"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "md",
                "contents": [
                    {"type": "text", "text": "สวัสดีครับ ผู้ช่วยญาณดาวยินดีต้อนรับครับ", "weight": "bold", "size": "md", "color": "#0F172A", "wrap": True},
                    {
                        "type": "text",
                        "text": "เราผสานการคำนวณโหราศาสตร์ไทย 3 ศาสตร์แท้ (เลข 7 ตัว 9 ฐาน + พรหมชาติ + จักราศีลาหิรี) ด้วยระบบคำนวณที่แม่นยำ เพื่อเป็นที่ปรึกษาชีวิตที่สุภาพและเข้าใจง่ายตลอด 24 ชม.",
                        "size": "sm",
                        "color": "#334155",
                        "wrap": True,
                    },
                    {
                        "type": "text",
                        "text": "📝 เริ่มต้นง่ายๆ: กดปุ่มสีเขียวด้านล่างเพื่อใส่ข้อมูลวันเดือนปีเกิด (และเวลาเกิดถ้าทราบ) สำหรับผูกดวงของท่านครับ",
                        "size": "xs",
                        "color": "#0F172A",
                        "wrap": True,
                    },
                    {"type": "text", "text": "🎁 สิทธิ์พิเศษสมาชิกใหม่: ผูกดวง 3 ศาสตร์พร้อมการ์ดสรุปพื้นดวงและคำวิเคราะห์ฟรี 1 ครั้งครับ", "size": "xs", "color": "#7C5E22", "weight": "bold", "wrap": True},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": [
                    {
                        "type": "text",
                        "text": "👇 แตะปุ่มสีเขียวด้านล่างเพื่อเริ่มต้นครับ 👇",
                        "size": "xs",
                        "color": "#059669",
                        "weight": "bold",
                        "align": "center",
                        "wrap": True,
                    },
                    {
                        "type": "button",
                        "style": "primary",
                        "color": "#06C755",
                        "action": {"type": "uri", "label": "👉 กดตรงนี้ ใส่วันเกิดฟรี", "uri": f"{liff_url}?tab=profiles"},
                    },
                ],
            },
        },
    }


def build_service_confirm_flex(
    profile_label: str,
    credit_balance: int,
    service_group: str,
    liff_url: str,
) -> dict[str, Any]:
    """
    Confirmation Flex explicitly showing WHOSE chart is currently active
    before the user starts a paid reading (prevents Multi-Profile mix-ups).
    """
    buttons: list[dict[str, Any]] = []
    extra_note = ""
    if service_group == "qa":
        title = "เลือกโหมดถามคำถาม"
        extra_note = "✨ โหมดเจาะลึก 49 เครดิต วิเคราะห์ครบ 3 ศาสตร์ + แถมสิทธิ์ถามต่อยอดฟรี 1 ครั้ง"
        buttons = [
            {
                "type": "button",
                "style": "primary",
                "color": "#1E293B",
                "action": {
                    "type": "postback",
                    "label": "ถามกระชับ (29 เครดิต)",
                    "data": "action=start_service&service=quick_29",
                    "displayText": "เลือกถามกระชับ (29 เครดิต)",
                },
            },
            {
                "type": "button",
                "style": "primary",
                "color": "#B58D3D",
                "action": {
                    "type": "postback",
                    "label": "เจาะลึก 3 ศาสตร์ (49฿)",
                    "data": "action=start_service&service=deep_49",
                    "displayText": "เลือกถามเจาะลึก 3 ศาสตร์ (49 เครดิต)",
                },
            },
        ]
    elif service_group == "dream_goodday":
        title = "ทำนายฝัน / เช็กวันดีส่วนบุคคล"
        extra_note = "ทำนายฝันเชื่อมพื้นดวง (ไม่ใบ้หวย) หรือเช็กวันดี-วันระวังล่วงหน้า 14 วัน"
        buttons = [
            {
                "type": "button",
                "style": "primary",
                "color": "#1E293B",
                "action": {
                    "type": "postback",
                    "label": "🌙 ทำนายฝัน (29 เครดิต)",
                    "data": "action=start_service&service=dream_29",
                    "displayText": "เลือกทำนายฝันเชื่อมพื้นดวง (29 เครดิต)",
                },
            },
            {
                "type": "button",
                "style": "primary",
                "color": "#B58D3D",
                "action": {
                    "type": "postback",
                    "label": "📅 เช็กวันดี 14 วัน (29฿)",
                    "data": "action=start_service&service=good_day_29",
                    "displayText": "เลือกเช็กวันดีส่วนบุคคล (29 เครดิต)",
                },
            },
        ]
    else:  # report_199
        title = "รายงานเจาะลึกพื้นดวง & ดวงจรรายปี"
        extra_note = "จัดทำรายงาน PDF เจาะลึก 3 ศาสตร์ 3 หน้าเต็ม (199 เครดิต)"
        buttons = [
            {
                "type": "button",
                "style": "primary",
                "color": "#B58D3D",
                "action": {
                    "type": "postback",
                    "label": "📜 ออกรายงาน PDF (199฿)",
                    "data": "action=confirm_report_199",
                    "displayText": "ยืนยันออกรายงานเจาะลึก (199 เครดิต)",
                },
            }
        ]

    buttons.append(
        {
            "type": "button",
            "style": "secondary",
            "action": {"type": "uri", "label": "🔄 สลับ / เพิ่มดวงครอบครัว", "uri": f"{liff_url}?tab=profiles"},
        }
    )

    body_contents: list[dict[str, Any]] = [
        {"type": "text", "text": f"เครดิตคงเหลือของคุณ: {credit_balance} เครดิต", "size": "sm", "color": "#334155", "weight": "bold"},
    ]
    if extra_note:
        body_contents.append(
            {"type": "text", "text": extra_note, "size": "xs", "color": "#7C5E22", "weight": "bold", "wrap": True}
        )
    body_contents.append(
        {"type": "text", "text": "กรุณาตรวจสอบชื่อเจ้าของดวงให้ถูกต้องก่อนเริ่มคำถามนะครับ", "size": "xs", "color": "#64748B", "wrap": True}
    )

    return {
        "type": "flex",
        "altText": f"{title} — เจ้าของดวง: {profile_label}",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "16px",
                "contents": [
                    {"type": "text", "text": title, "color": "#F5E1A4", "weight": "bold", "size": "md"},
                    {"type": "text", "text": f"📌 เจ้าของดวง: {profile_label}", "color": "#FFFFFF", "size": "sm", "weight": "bold", "margin": "xs"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": body_contents,
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": buttons,
            },
        },
    }


def build_topup_packages_flex(
    credit_balance: int,
    expires_label: str,
    liff_url: str,
) -> dict[str, Any]:
    pkg_buttons = []
    short_bonus = {
        "starter_49": "",
        "popular_99": " (+6%)",
        "deep_199": " (+8%)",
        "value_399": " (+12%)",
    }
    for pkg in TOPUP_PACKAGES.values():
        bonus_tag = short_bonus.get(pkg.code, "")
        pkg_buttons.append(
            {
                "type": "button",
                "style": "primary" if pkg.code in ("popular_99", "deep_199") else "secondary",
                "color": "#0F172A" if pkg.code == "popular_99" else ("#B58D3D" if pkg.code == "deep_199" else None),
                "action": {
                    "type": "postback",
                    "label": f"{pkg.amount_thb:.0f}฿ → {pkg.credits} เครดิต{bonus_tag}",
                    "data": f"action=select_topup&package={pkg.code}",
                    "displayText": f"เลือกเติมแพ็กเกจ {pkg.amount_thb:.0f} บาท",
                },
            }
        )
    # Remove None colors
    for b in pkg_buttons:
        if b.get("color") is None:
            b.pop("color", None)

    return {
        "type": "flex",
        "altText": f"เติมเครดิตญาณดาว (คงเหลือ {credit_balance} เครดิต)",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "16px",
                "contents": [
                    {"type": "text", "text": "💳 เติมเครดิต ญาณดาว", "color": "#F5E1A4", "weight": "bold", "size": "lg"},
                    {"type": "text", "text": f"คงเหลือ {credit_balance} เครดิต • {expires_label}", "color": "#CBD5E1", "size": "xs", "margin": "xs"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "xs",
                "contents": [
                    {"type": "text", "text": "เครดิตมีอายุ 12 เดือน และต่ออายุอัตโนมัติทุกครั้งที่เติมเพิ่มครับ", "size": "xs", "color": "#475569", "wrap": True},
                    {"type": "text", "text": "เลือกแพ็กเกจด้านล่างเพื่อรับ PromptPay QR แล้วส่งสลิปในแชทนี้ได้เลยครับ", "size": "xs", "color": "#475569", "wrap": True},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": pkg_buttons + [
                    {"type": "button", "style": "link", "action": {"type": "uri", "label": "ดูสมุดประวัติเครดิต", "uri": f"{liff_url}?tab=ledger"}}
                ],
            },
        },
    }


def build_promptpay_qr_flex(
    amount_thb: float,
    credits_to_grant: int,
    receiver_name_th: str,
    bank_code: str,
    qr_image_url: str,
) -> dict[str, Any]:
    return {
        "type": "flex",
        "altText": f"QR พร้อมเพย์ ยอด {amount_thb:,.2f} บาท ({credits_to_grant} เครดิต)",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "14px",
                "contents": [
                    {"type": "text", "text": "สแกน PromptPay QR เพื่อเติมเครดิต", "color": "#F5E1A4", "weight": "bold", "size": "md"},
                    {"type": "text", "text": f"ยอดโอน {amount_thb:,.2f} บาท → รับ {credits_to_grant} เครดิต", "color": "#FFFFFF", "size": "sm", "margin": "xs"},
                ],
            },
            "hero": {
                "type": "image",
                "url": qr_image_url,
                "size": "full",
                "aspectRatio": "1:1",
                "aspectMode": "fit",
                "backgroundColor": "#FFFFFF",
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "xs",
                "contents": [
                    {"type": "text", "text": f"บัญชีผู้รับ: {receiver_name_th} ({bank_code})", "size": "xs", "weight": "bold", "color": "#0F172A", "wrap": True},
                    {"type": "text", "text": "QR ใช้โอนได้ภายใน 24 ชม. • โอนเสร็จแล้วส่งภาพสลิปต้นฉบับในแชทนี้เพื่อรับเครดิตอัตโนมัติครับ ✅", "size": "xs", "color": "#475569", "wrap": True},
                ],
            },
        },
    }


def build_slip_reminder_text(
    amount_thb: float,
    credits_to_grant: int,
    receiver_name_th: str,
    bank_code: str,
) -> dict[str, Any]:
    """
    Separate unmistakable reminder bubble sent right after the PromptPay QR card,
    paired with a 1-tap `cameraRoll` Quick Reply to upload the bank slip immediately.
    """
    msg = (
        "📌 ขั้นตอนสำคัญหลังโอนเงิน (อย่าลืมส่งสลิปนะครับ)\n\n"
        f"1. สแกน QR ด้านบนเพื่อโอนยอด {amount_thb:,.2f} บาท\n"
        f"   (บัญชี: {receiver_name_th} • {bank_code})\n"
        "2. โอนเสร็จแล้ว กรุณาส่ง \"ภาพสลิปต้นฉบับ\" เข้ามาในแชทนี้\n\n"
        f"✅ ระบบจะตรวจสลิปและเติม +{credits_to_grant} เครดิตให้อัตโนมัติภายใน 2–3 วินาทีครับ\n"
        "⏰ QR นี้ใช้โอนได้ภายใน 24 ชม. แม้จะออกจากแชทไปแล้วก็ค่อยกลับมาส่งสลิปทีหลังได้เลยครับ\n"
        "(หมายเหตุ: หากยังไม่ได้ส่งภาพสลิป ระบบจะยังไม่สามารถเติมเครดิตให้อัตโนมัติได้นะครับ)"
    )
    return text_message(
        msg,
        quick_reply_items=[
            quick_reply_camera_roll("🖼 เลือกส่งภาพสลิป"),
        ],
    )


def build_deep_report_ready_flex(
    profile_label: str,
    teaser_text: str,
    pdf_url: str,
) -> dict[str, Any]:
    return {
        "type": "flex",
        "altText": f"รายงานเจาะลึก 199฿ ของ {profile_label} พร้อมให้อ่านแล้วครับ",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "16px",
                "contents": [
                    {"type": "text", "text": "📜 รายงานเจาะลึก 3 ศาสตร์พร้อมแล้ว", "color": "#F5E1A4", "weight": "bold", "size": "md"},
                    {"type": "text", "text": f"📌 สำหรับ: {profile_label}", "color": "#FFFFFF", "size": "sm", "margin": "xs"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "contents": [
                    {"type": "text", "text": teaser_text[:1000], "size": "sm", "color": "#1E293B", "wrap": True},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "contents": [
                    {
                        "type": "button",
                        "style": "primary",
                        "color": "#B58D3D",
                        "action": {"type": "uri", "label": "📄 เปิดอ่านรายงาน PDF", "uri": pdf_url},
                    }
                ],
            },
        },
    }


def build_question_confirm_flex(
    profile_label: str,
    service_type: str,
    question_text: str,
    draft_id: str,
    credit_balance: int,
    cost: int,
    is_followup: bool = False,
) -> dict[str, Any]:
    """
    Confirm-Before-Charge Flex Card shown after the user types a question,
    preventing accidental credit deduction if they forgot a paid mode was active.
    """
    service_titles = {
        "quick_29": "ถามกระชับ (29 เครดิต)",
        "deep_49": "เจาะลึก 3 ศาสตร์ (49 เครดิต)",
        "dream_29": "ทำนายฝันเชื่อมพื้นดวง (29 เครดิต)",
        "good_day_29": "เช็กวันดี 14 วัน (29 เครดิต)",
        "deep_49_followup": "ถามต่อยอดฟรี (สิทธิ์ 49฿)",
    }
    svc_label = service_titles.get(service_type, "วิเคราะห์ดวงชะตา")
    preview = question_text.strip()
    if len(preview) > 220:
        preview = preview[:217] + "..."

    if is_followup:
        confirm_btn_label = "✨ ยืนยันใช้สิทธิ์ถามต่อฟรี"
        confirm_display = "ยืนยันใช้สิทธิ์ถามต่อยอดฟรี"
        balance_line = f"ใช้สิทธิ์ถามต่อยอดฟรี 1 ครั้ง (เครดิตคงเหลือ {credit_balance} เครดิต)"
    else:
        confirm_btn_label = f"✨ ยืนยันทำนาย ({cost} เครดิต)"
        confirm_display = f"ยืนยันทำนาย ({cost} เครดิต)"
        after_bal = max(0, credit_balance - cost)
        balance_line = f"เครดิตคงเหลือ: {credit_balance} → หลังทำนายเหลือ {after_bal} เครดิต"

    return {
        "type": "flex",
        "altText": f"ยืนยันคำถามก่อนทำนาย — {svc_label} ({profile_label})",
        "contents": {
            "type": "bubble",
            "header": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#0F172A",
                "paddingAll": "16px",
                "contents": [
                    {"type": "text", "text": "ยืนยันคำถามก่อนทำนาย", "color": "#F5E1A4", "weight": "bold", "size": "md"},
                    {"type": "text", "text": f"📌 เจ้าของดวง: {profile_label}", "color": "#FFFFFF", "size": "sm", "weight": "bold", "margin": "xs"},
                ],
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": [
                    {"type": "text", "text": f"บริการ: {svc_label}", "size": "xs", "color": "#7C5E22", "weight": "bold", "wrap": True},
                    {
                        "type": "box",
                        "layout": "vertical",
                        "backgroundColor": "#FFFFFF",
                        "borderColor": "#E5D9BF",
                        "borderWidth": "1px",
                        "cornerRadius": "10px",
                        "paddingAll": "12px",
                        "contents": [
                            {"type": "text", "text": f"“{preview}”", "size": "sm", "color": "#0F172A", "wrap": True},
                        ],
                    },
                    {"type": "text", "text": balance_line, "size": "xs", "color": "#334155", "weight": "bold", "wrap": True},
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "backgroundColor": "#FAF7F0",
                "spacing": "sm",
                "contents": [
                    {
                        "type": "button",
                        "style": "primary",
                        "color": "#B58D3D",
                        "action": {
                            "type": "postback",
                            "label": confirm_btn_label,
                            "data": f"action=confirm_draft&draft_id={draft_id}",
                            "displayText": confirm_display,
                        },
                    },
                    {
                        "type": "button",
                        "style": "primary",
                        "color": "#1E293B",
                        "action": {
                            "type": "postback",
                            "label": "✏️ พิมพ์คำถามใหม่",
                            "data": f"action=edit_draft&draft_id={draft_id}",
                            "displayText": "ขอพิมพ์คำถามใหม่",
                        },
                    },
                    {
                        "type": "button",
                        "style": "secondary",
                        "action": {
                            "type": "postback",
                            "label": "✖️ ยกเลิก (ไม่หักเครดิต)",
                            "data": "action=cancel",
                            "displayText": "ยกเลิก",
                        },
                    },
                ],
            },
        },
    }
