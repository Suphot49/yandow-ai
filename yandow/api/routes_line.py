"""LINE OA Webhook Endpoint (`/webhook/line`) for YANDOW AI (ญาณดาว)."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from yandow.api.deps import AppContainer, get_container
from yandow.db import session_scope
from yandow.line_bot.client import verify_line_signature
from yandow.line_bot.handler import handle_line_event

router = APIRouter(tags=["LINE Webhook"])


@router.post("/webhook/line")
async def line_webhook(
    request: Request,
    x_line_signature: Optional[str] = Header(default=None, alias="X-Line-Signature"),
    container: AppContainer = Depends(get_container),
):
    body_bytes = await request.body()

    # Always verify HMAC-SHA256 signature when LINE_CHANNEL_SECRET is configured
    if container.line_channel_secret:
        if not verify_line_signature(
            body_bytes, x_line_signature, container.line_channel_secret
        ):
            raise HTTPException(status_code=401, detail="Invalid LINE signature.")

    try:
        payload = json.loads(body_bytes.decode("utf-8"))
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.")

    events = payload.get("events") or []
    all_replies = []

    for ev in events:
        with session_scope(container.session_factory) as session:
            replies = handle_line_event(
                session=session,
                event=ev,
                ai_service=container.ai_service,
                slip_verifier=container.slip_verifier,
                line_client=container.line_client,
                public_base_url=container.public_base_url,
                asset_storage=container.asset_storage,
                liff_id=container.liff_id,
            )
            all_replies.append(replies)

    return {"status": "ok", "events_processed": len(events), "replies": all_replies}
