"""
FastAPI Application Factory for YANDOW AI (ญาณดาว — "ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต").

Serves in a single Cloud Run container:
  - POST /webhook/line      (LINE OA Messaging Webhook)
  - /api/liff/*             (LINE LIFF 4-Page Backend APIs)
  - /api/admin/*            (Admin Back-end: Receiving Accounts, Manual Review, Overview)
  - GET  /liff              (LINE LIFF 4-Page Mobile Web UI)
  - GET  /admin             (Admin Back-end Web Dashboard)
  - GET  /assets/*          (Generated Free Hook Cards PNG, PromptPay QRs, 199฿ PDFs)
  - GET  /health            (Cloud Run Healthcheck)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from yandow.ai import GeminiService
from yandow.api.deps import AppContainer, build_default_slip_verifier
from yandow.api.routes_admin import router as admin_router
from yandow.api.routes_liff import router as liff_router
from yandow.api.routes_line import router as line_router
from yandow.db import create_db_engine, create_session_factory, init_db
from yandow.line_bot.client import LineMessagingClient
from yandow.payment import SlipVerifier
from yandow.storage import AssetStorage, build_asset_storage

load_dotenv()

WEB_DIR = Path(__file__).resolve().parents[1] / "web"
DEFAULT_ASSETS_DIR = Path(__file__).resolve().parents[1] / "data" / "generated_assets"


def create_app(
    database_url: Optional[str] = None,
    ai_service: Optional[GeminiService] = None,
    slip_verifier: Optional[SlipVerifier] = None,
    line_client: Optional[LineMessagingClient] = None,
    assets_dir: Optional[Path] = None,
    asset_storage: Optional[AssetStorage] = None,
    public_base_url: Optional[str] = None,
    admin_api_key: Optional[str] = None,
    line_channel_secret: Optional[str] = None,
    liff_id: Optional[str] = None,
) -> FastAPI:
    engine = create_db_engine(database_url)
    init_db(engine)
    sf = create_session_factory(engine)

    resolved_assets = Path(assets_dir or os.getenv("YANDOW_ASSETS_DIR", str(DEFAULT_ASSETS_DIR)))
    resolved_assets.mkdir(parents=True, exist_ok=True)
    for sub in ("cards", "qr", "reports"):
        (resolved_assets / sub).mkdir(parents=True, exist_ok=True)

    resolved_line_client = line_client
    if resolved_line_client is None and os.getenv("LINE_CHANNEL_ACCESS_TOKEN"):
        resolved_line_client = LineMessagingClient()

    resolved_public_base = public_base_url or os.getenv("PUBLIC_BASE_URL", "http://localhost:8000")
    resolved_storage = asset_storage or build_asset_storage(
        assets_dir=resolved_assets,
        public_base_url=resolved_public_base,
    )

    container = AppContainer(
        session_factory=sf,
        ai_service=ai_service or GeminiService(),
        slip_verifier=slip_verifier or build_default_slip_verifier(),
        line_client=resolved_line_client,
        public_base_url=resolved_public_base,
        assets_dir=resolved_assets,
        asset_storage=resolved_storage,
        admin_api_key=admin_api_key if admin_api_key is not None else os.getenv("ADMIN_API_KEY", "dev-admin-key"),
        line_channel_secret=line_channel_secret if line_channel_secret is not None else os.getenv("LINE_CHANNEL_SECRET", ""),
        liff_id=liff_id if liff_id is not None else os.getenv("LIFF_ID", ""),
    )

    app = FastAPI(
        title="ญาณดาว (YANDOW AI) API",
        description="ศาสตร์แห่งดวงดาว เข้าใจชะตาชีวิต — 3-Astrology Thai Advisor on LINE OA",
        version="1.0.0",
    )
    app.state.container = container
    app.state.db_engine = engine

    app.include_router(line_router)
    app.include_router(liff_router)
    app.include_router(admin_router)

    app.mount("/assets", StaticFiles(directory=str(resolved_assets)), name="assets")

    @app.get("/", include_in_schema=False)
    def root_redirect():
        return RedirectResponse(url="/liff")

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok", "brand": "ญาณดาว (YANDOW AI)"}

    @app.get("/liff", include_in_schema=False)
    def serve_liff():
        return FileResponse(WEB_DIR / "liff.html")

    @app.get("/admin", include_in_schema=False)
    def serve_admin():
        return FileResponse(WEB_DIR / "admin.html")

    return app


app = create_app() if "pytest" not in sys.modules else None

