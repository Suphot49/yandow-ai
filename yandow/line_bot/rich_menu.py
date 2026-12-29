"""
LINE OA 6-Button Rich Menu Renderer & Deployment Tool for YANDOW AI (ญาณดาว).

Generates a pixel-exact 2500x1686 Midnight Indigo & Gold Rich Menu image (< 1 MB JPEG/PNG)
and registers it as the default Rich Menu on the LINE Official Account via Messaging API.

Usage:
    python -m yandow.line_bot.rich_menu --render-only output.jpg
    python -m yandow.line_bot.rich_menu --deploy
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path
from typing import Any, Optional

import httpx
from dotenv import load_dotenv
from PIL import Image

from yandow.renderer.exporter import html_to_png

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "renderer" / "templates" / "rich_menu.html"

LINE_RICHMENU_URL = "https://api.line.me/v2/bot/richmenu"
LINE_RICHMENU_LIST_URL = "https://api.line.me/v2/bot/richmenu/list"
LINE_RICHMENU_CONTENT_URL = "https://api-data.line.me/v2/bot/richmenu/{rich_menu_id}/content"
LINE_RICHMENU_DEFAULT_URL = "https://api.line.me/v2/bot/user/all/richmenu/{rich_menu_id}"


def build_rich_menu_payload(liff_url: str) -> dict[str, Any]:
    """
    Build the 6-button (3x2) LINE Rich Menu JSON definition matching `rich_menu.html`.
    Tap areas cover 2500x1686 with zero gaps (833/834/833 x 843/843).
    """
    clean_liff = liff_url.rstrip("/")
    return {
        "size": {"width": 2500, "height": 1686},
        "selected": True,
        "name": "YANDOW AI Main Menu v1",
        "chatBarText": "✦ เมนูญาณดาว",
        "areas": [
            {
                "bounds": {"x": 0, "y": 0, "width": 833, "height": 843},
                "action": {
                    "type": "postback",
                    "label": "ถามดวง AI",
                    "data": "action=menu_ask",
                    "displayText": "ถามคำถามดวงชะตา",
                },
            },
            {
                "bounds": {"x": 833, "y": 0, "width": 834, "height": 843},
                "action": {
                    "type": "postback",
                    "label": "รายงานเจาะลึก",
                    "data": "action=menu_report",
                    "displayText": "รายงานเจาะลึก 3 ศาสตร์ (199฿)",
                },
            },
            {
                "bounds": {"x": 1667, "y": 0, "width": 833, "height": 843},
                "action": {
                    "type": "postback",
                    "label": "ฝัน & วันดี",
                    "data": "action=menu_dream_goodday",
                    "displayText": "ทำนายฝัน / เช็กวันดีส่วนบุคคล",
                },
            },
            {
                "bounds": {"x": 0, "y": 843, "width": 833, "height": 843},
                "action": {
                    "type": "postback",
                    "label": "เติมเครดิต",
                    "data": "action=menu_topup",
                    "displayText": "เติมเครดิต",
                },
            },
            {
                "bounds": {"x": 833, "y": 843, "width": 834, "height": 843},
                "action": {
                    "type": "uri",
                    "label": "จัดการดวงชะตา",
                    "uri": f"{clean_liff}?tab=profiles",
                },
            },
            {
                "bounds": {"x": 1667, "y": 843, "width": 833, "height": 843},
                "action": {
                    "type": "uri",
                    "label": "ประวัติ & สมุด",
                    "uri": f"{clean_liff}?tab=history",
                },
            },
        ],
    }


def render_rich_menu_image(output_path: Path, jpeg_quality: int = 88) -> Path:
    """
    Render the 2500x1686 Rich Menu HTML template and save as an optimized JPEG/PNG (< 1 MB)
    meeting LINE Messaging API's strict 1 MB Rich Menu image limit.
    """
    html = TEMPLATE_PATH.read_text(encoding="utf-8")
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yandow_rm_") as tmpdir:
        raw_png = Path(tmpdir) / "rich_menu_raw.png"
        html_to_png(html, raw_png, width=2500, height=1686)

        with Image.open(raw_png) as img:
            if img.size != (2500, 1686):
                img = img.resize((2500, 1686), Image.Resampling.LANCZOS)
            if output_path.suffix.lower() in (".jpg", ".jpeg"):
                img.convert("RGB").save(output_path, format="JPEG", quality=jpeg_quality, optimize=True)
            else:
                img.save(output_path, format="PNG", optimize=True)

    return output_path


def deploy_rich_menu(
    access_token: str,
    liff_url: str,
    image_path: Optional[Path] = None,
    delete_old: bool = True,
) -> dict[str, Any]:
    """Create, upload image, and set as default Rich Menu on LINE OA."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    with tempfile.TemporaryDirectory(prefix="yandow_rm_deploy_") as tmpdir:
        img_file = image_path or render_rich_menu_image(Path(tmpdir) / "yandow_rich_menu.jpg")
        img_bytes = img_file.read_bytes()
        if len(img_bytes) > 1_000_000:
            raise ValueError(f"Rich Menu image exceeds LINE 1 MB limit ({len(img_bytes)} bytes).")
        content_type = "image/jpeg" if img_file.suffix.lower() in (".jpg", ".jpeg") else "image/png"

        payload = build_rich_menu_payload(liff_url)

        with httpx.Client(timeout=30.0) as client:
            old_ids: list[str] = []
            if delete_old:
                r_list = client.get(LINE_RICHMENU_LIST_URL, headers={"Authorization": f"Bearer {access_token}"})
                if r_list.status_code == 200:
                    for item in r_list.json().get("richmenus", []):
                        if item.get("name", "").startswith("YANDOW AI"):
                            old_ids.append(item["richMenuId"])

            r_create = client.post(LINE_RICHMENU_URL, headers=headers, json=payload)
            r_create.raise_for_status()
            rich_menu_id = r_create.json()["richMenuId"]

            r_upload = client.post(
                LINE_RICHMENU_CONTENT_URL.format(rich_menu_id=rich_menu_id),
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": content_type,
                },
                content=img_bytes,
            )
            r_upload.raise_for_status()

            r_default = client.post(
                LINE_RICHMENU_DEFAULT_URL.format(rich_menu_id=rich_menu_id),
                headers={"Authorization": f"Bearer {access_token}"},
            )
            r_default.raise_for_status()

            for old_id in old_ids:
                if old_id != rich_menu_id:
                    client.delete(
                        f"{LINE_RICHMENU_URL}/{old_id}",
                        headers={"Authorization": f"Bearer {access_token}"},
                    )

    return {
        "rich_menu_id": rich_menu_id,
        "image_bytes": len(img_bytes),
        "content_type": content_type,
        "deleted_previous_count": len(old_ids),
    }


def main() -> None:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Render and/or deploy YANDOW AI LINE Rich Menu.")
    parser.add_argument("--render-only", type=str, default="", help="Render 2500x1686 image to this path and exit.")
    parser.add_argument("--deploy", action="store_true", help="Deploy Rich Menu to LINE OA as default.")
    parser.add_argument("--image", type=str, default="", help="Optional existing image path to upload.")
    args = parser.parse_args()

    if args.render_only:
        out = render_rich_menu_image(Path(args.render_only))
        print(f"Rendered Rich Menu: {out} ({out.stat().st_size:,} bytes)")
        return

    if args.deploy:
        token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
        liff_id = os.getenv("LIFF_ID", "").strip()
        public_base = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
        if not token:
            raise SystemExit("LINE_CHANNEL_ACCESS_TOKEN is missing in environment/.env")
        liff_url = f"https://liff.line.me/{liff_id}" if liff_id else f"{public_base}/liff"
        img_path = Path(args.image) if args.image else None
        res = deploy_rich_menu(token, liff_url, image_path=img_path)
        print("Deployed Rich Menu successfully:", res)
        return

    parser.print_help()


if __name__ == "__main__":
    main()
