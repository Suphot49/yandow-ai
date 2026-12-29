"""
EMVCo Standard Thailand PromptPay Dynamic QR Generator for YANDOW AI (ญาณดาว).

Pure Python implementation of BOT / EMVCo Merchant-Presented QR payload
with CRC-16/CCITT-FALSE checksum (no external payment gateway fees).
Supports Thai mobile numbers (10 digits), National/Tax IDs (13 digits),
and e-Wallet IDs (15 digits) with exact embedded THB amount.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Optional

import qrcode

PROMPTPAY_AID = "A000000677010111"


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt_false(payload: str) -> str:
    """Compute EMVCo CRC-16/CCITT-FALSE (poly=0x1021, init=0xFFFF) as 4-char uppercase hex."""
    crc = 0xFFFF
    for byte in payload.encode("ascii"):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def normalize_promptpay_target(promptpay_id: str) -> tuple[str, str]:
    """
    Normalize PromptPay target into `(sub_tag, formatted_value)`:
      - Mobile (10 digits starting with 0, or 11 digits starting with 66) -> ('01', '0066xxxxxxxxx')
      - National ID / Tax ID (13 digits) -> ('02', 'xxxxxxxxxxxxx')
      - e-Wallet ID (15 digits) -> ('03', 'xxxxxxxxxxxxxxx')
    """
    digits = re.sub(r"\D", "", promptpay_id)
    if len(digits) == 10 and digits.startswith("0"):
        return "01", f"0066{digits[1:]}"
    if len(digits) == 11 and digits.startswith("66"):
        return "01", f"00{digits}"
    if len(digits) == 13:
        return "02", digits
    if len(digits) == 15:
        return "03", digits
    raise ValueError(
        f"Invalid PromptPay ID '{promptpay_id}': expected 10-digit mobile, "
        "13-digit National/Tax ID, or 15-digit e-Wallet ID."
    )


def generate_promptpay_payload(
    promptpay_id: str,
    amount_thb: Optional[float] = None,
) -> str:
    """Build complete EMVCo PromptPay QR string with CRC-16 checksum."""
    sub_tag, target_val = normalize_promptpay_target(promptpay_id)
    merchant_info = _tlv("00", PROMPTPAY_AID) + _tlv(sub_tag, target_val)

    is_dynamic = amount_thb is not None and amount_thb > 0
    parts = [
        _tlv("00", "01"),  # Payload Format Indicator
        _tlv("01", "12" if is_dynamic else "11"),  # 12=Dynamic, 11=Static
        _tlv("29", merchant_info),  # PromptPay Merchant Account Info
        _tlv("53", "764"),  # Currency: THB (ISO 4217 = 764)
    ]
    if is_dynamic:
        parts.append(_tlv("54", f"{amount_thb:.2f}"))
    parts.append(_tlv("58", "TH"))  # Country Code

    body_without_crc = "".join(parts) + "6304"
    checksum = crc16_ccitt_false(body_without_crc)
    return body_without_crc + checksum


def render_promptpay_qr_png_bytes(
    payload: str,
    box_size: int = 10,
    border: int = 3,
) -> bytes:
    """Render PromptPay EMVCo payload to PNG bytes."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def save_promptpay_qr_png(payload: str, output_path: Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(render_promptpay_qr_png_bytes(payload))
    return output_path
