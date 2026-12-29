"""
LINE Messaging API Client & Webhook Signature Verification for YANDOW AI (ญาณดาว).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Any, Optional

import httpx

LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_PUSH_URL = "https://api.line.me/v2/bot/message/push"
LINE_CONTENT_URL = "https://api-data.line.me/v2/bot/message/{message_id}/content"


def verify_line_signature(
    body_bytes: bytes,
    signature_header: Optional[str],
    channel_secret: Optional[str] = None,
) -> bool:
    """Verify X-Line-Signature header using HMAC-SHA256."""
    secret = channel_secret if channel_secret is not None else os.getenv("LINE_CHANNEL_SECRET", "")
    if not secret or not signature_header:
        return False
    digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, signature_header.strip())


class LineMessagingClient:
    """Lightweight httpx client for LINE Messaging API (Reply Token = unlimited free!)."""

    def __init__(self, access_token: Optional[str] = None, timeout: float = 15.0) -> None:
        self.access_token = access_token or os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

    def reply_messages(self, reply_token: str, messages: list[dict[str, Any]]) -> bool:
        if not self.access_token or not reply_token:
            return False
        payload = {"replyToken": reply_token, "messages": messages[:5]}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(LINE_REPLY_URL, headers=self._headers(), json=payload)
            return resp.status_code == 200

    def push_messages(self, line_user_id: str, messages: list[dict[str, Any]]) -> bool:
        if not self.access_token or not line_user_id:
            return False
        payload = {"to": line_user_id, "messages": messages[:5]}
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.post(LINE_PUSH_URL, headers=self._headers(), json=payload)
            return resp.status_code == 200

    def get_message_content(self, message_id: str) -> bytes:
        if not self.access_token:
            raise RuntimeError("LINE_CHANNEL_ACCESS_TOKEN is not configured.")
        url = LINE_CONTENT_URL.format(message_id=message_id)
        with httpx.Client(timeout=self.timeout) as client:
            resp = client.get(url, headers={"Authorization": f"Bearer {self.access_token}"})
            resp.raise_for_status()
            return resp.content
