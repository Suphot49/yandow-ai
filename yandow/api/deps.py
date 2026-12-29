"""
Shared Dependencies & Runtime Container for YANDOW AI (ญาณดาว) FastAPI App.
"""

from __future__ import annotations

import hmac
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fastapi import Header, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from yandow.ai import GeminiService
from yandow.line_bot.client import LineMessagingClient
from yandow.payment import EasySlipAdapter, SlipVerifier
from yandow.storage import AssetStorage


@dataclass
class AppContainer:
    session_factory: sessionmaker[Session]
    ai_service: GeminiService
    slip_verifier: SlipVerifier
    line_client: Optional[LineMessagingClient]
    public_base_url: str
    assets_dir: Path
    asset_storage: AssetStorage
    admin_api_key: str
    line_channel_secret: str
    liff_id: str


def get_container(request: Request) -> AppContainer:
    return request.app.state.container


def require_admin(
    request: Request,
    x_admin_key: Optional[str] = Header(default=None, alias="X-Admin-Key"),
) -> None:
    container = get_container(request)
    expected = container.admin_api_key
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_API_KEY is not configured on the server.",
        )
    if not x_admin_key or not hmac.compare_digest(x_admin_key.strip(), expected):
        raise HTTPException(status_code=401, detail="Invalid or missing Admin API Key.")


def require_line_user_id(
    x_line_user_id: Optional[str] = Header(default=None, alias="X-Line-User-Id"),
) -> str:
    if not x_line_user_id or not x_line_user_id.strip():
        raise HTTPException(
            status_code=401,
            detail="Missing X-Line-User-Id header (open via LINE LIFF or set Dev User ID).",
        )
    return x_line_user_id.strip()


def build_default_slip_verifier() -> SlipVerifier:
    return EasySlipAdapter(api_key=os.getenv("EASYSLIP_API_KEY", ""))
