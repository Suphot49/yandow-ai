"""
Slip Verification API Adapter (EasySlip Primary Implementation)
for YANDOW AI (ญาณดาว).

Uses an Adapter interface (`SlipVerifier`) so EasySlip is the primary backend
while keeping provider switching trivial if ever needed.
"""

from __future__ import annotations

import datetime
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

EASYSLIP_VERIFY_URL = "https://developer.easyslip.com/api/v1/verify"


@dataclass
class VerifiedSlipData:
    trans_ref: str
    amount_thb: float
    trans_date: Optional[datetime.datetime]
    receiver_name_th: Optional[str] = None
    receiver_name_en: Optional[str] = None
    receiver_bank_short: Optional[str] = None
    receiver_account_masked: Optional[str] = None
    receiver_proxy_masked: Optional[str] = None
    sender_name_th: Optional[str] = None
    raw_response: dict[str, Any] = field(default_factory=dict)


@dataclass
class SlipVerificationResult:
    ok: bool
    error_code: Optional[str] = None  # "unreadable_slip", "slip_not_found", "api_error"
    error_message_th: Optional[str] = None
    data: Optional[VerifiedSlipData] = None


class SlipVerifier(ABC):
    """Abstract adapter interface for Thai bank slip verification providers."""

    @abstractmethod
    def verify(
        self,
        image_bytes: Optional[bytes] = None,
        qr_payload: Optional[str] = None,
        filename: str = "slip.jpg",
    ) -> SlipVerificationResult:
        raise NotImplementedError


def _parse_iso_dt(value: Optional[str]) -> Optional[datetime.datetime]:
    if not value:
        return None
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            # Bank slips in Thailand default to UTC+7 if offset omitted
            dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=7)))
        return dt.astimezone(datetime.timezone.utc)
    except ValueError:
        return None


class EasySlipAdapter(SlipVerifier):
    """Official EasySlip v1 API Adapter (`developer.easyslip.com`)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        endpoint: str = EASYSLIP_VERIFY_URL,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.api_key = api_key or os.getenv("EASYSLIP_API_KEY", "")
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds

    def verify(
        self,
        image_bytes: Optional[bytes] = None,
        qr_payload: Optional[str] = None,
        filename: str = "slip.jpg",
    ) -> SlipVerificationResult:
        if not self.api_key:
            return SlipVerificationResult(
                ok=False,
                error_code="api_error",
                error_message_th="ระบบตรวจสลิปยังไม่ได้ตั้งค่าคีย์เชื่อมต่อ (EASYSLIP_API_KEY) ครับ",
            )
        if not image_bytes and not qr_payload:
            return SlipVerificationResult(
                ok=False,
                error_code="unreadable_slip",
                error_message_th="ไม่พบภาพสลิปหรือข้อมูล QR สำหรับตรวจสอบครับ",
            )

        headers = {"Authorization": f"Bearer {self.api_key}"}

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                if qr_payload:
                    resp = client.get(
                        self.endpoint,
                        headers=headers,
                        params={"payload": qr_payload},
                    )
                else:
                    resp = client.post(
                        self.endpoint,
                        headers=headers,
                        files={"file": (filename, image_bytes, "image/jpeg")},
                    )
        except httpx.HTTPError:
            return SlipVerificationResult(
                ok=False,
                error_code="api_error",
                error_message_th="เชื่อมต่อระบบตรวจสลิปขัดข้องชั่วคราว กรุณาส่งสลิปใหม่อีกครั้งในอีกสักครู่ครับ",
            )

        try:
            body = resp.json()
        except ValueError:
            body = {}

        if resp.status_code == 200 and isinstance(body.get("data"), dict):
            return self._parse_success(body["data"], body)

        if resp.status_code in (400, 404):
            return SlipVerificationResult(
                ok=False,
                error_code="unreadable_slip",
                error_message_th=(
                    "ไม่สามารถอ่าน QR บนสลิปได้ครับ รบกวนส่งภาพสลิปต้นฉบับที่แอปธนาคารบันทึกไว้ "
                    "(ไม่ครอบตัดส่วน QR มุมล่าง) อีกครั้งนะครับ"
                ),
            )

        return SlipVerificationResult(
            ok=False,
            error_code="api_error",
            error_message_th="ระบบตรวจสลิปขัดข้องชั่วคราว กรุณาลองใหม่อีกครั้งหรือแจ้งแอดมินครับ",
        )

    @staticmethod
    def _parse_success(data: dict[str, Any], raw: dict[str, Any]) -> SlipVerificationResult:
        trans_ref = str(data.get("transRef") or "").strip()
        amount_obj = data.get("amount") or {}
        amount_val = float(amount_obj.get("amount", 0.0))

        receiver = data.get("receiver") or {}
        rec_bank = receiver.get("bank") or {}
        rec_acc = receiver.get("account") or {}
        rec_name = rec_acc.get("name") or {}
        rec_bank_acc = rec_acc.get("bank") or {}
        rec_proxy = rec_acc.get("proxy") or {}

        sender = data.get("sender") or {}
        sender_name = ((sender.get("account") or {}).get("name") or {}).get("th")

        if not trans_ref or amount_val <= 0:
            return SlipVerificationResult(
                ok=False,
                error_code="unreadable_slip",
                error_message_th="ข้อมูลบนสลิปไม่ครบถ้วน กรุณาส่งภาพสลิปต้นฉบับใหม่อีกครั้งครับ",
            )

        return SlipVerificationResult(
            ok=True,
            data=VerifiedSlipData(
                trans_ref=trans_ref,
                amount_thb=amount_val,
                trans_date=_parse_iso_dt(data.get("date")),
                receiver_name_th=rec_name.get("th"),
                receiver_name_en=rec_name.get("en"),
                receiver_bank_short=rec_bank.get("short"),
                receiver_account_masked=rec_bank_acc.get("account"),
                receiver_proxy_masked=rec_proxy.get("account"),
                sender_name_th=sender_name,
                raw_response=raw,
            ),
        )
