"""
Headless Chromium/Edge HTML-to-PNG and HTML-to-PDF Exporter
for YANDOW AI (ญาณดาว).

Works cross-platform on Windows (Chrome/Edge) and Linux Docker / Cloud Run (Chromium)
without requiring native GTK/Cairo DLLs.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

CANDIDATE_BROWSER_PATHS: list[str] = [
    # Windows Chrome / Edge
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    # Linux / Docker / Cloud Run
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/usr/bin/google-chrome",
]


def find_chromium_binary() -> str:
    """Locate a Chromium-based browser binary for headless PNG/PDF export."""
    env_path = os.getenv("YANDOW_CHROME_PATH")
    if env_path and Path(env_path).exists():
        return env_path

    for path in CANDIDATE_BROWSER_PATHS:
        if Path(path).exists():
            return path

    for cmd in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
        found = shutil.which(cmd)
        if found:
            return found

    raise RuntimeError(
        "No Chromium/Chrome/Edge binary found. Install Chromium or set YANDOW_CHROME_PATH."
    )


def html_to_png(
    html_content: str,
    output_path: Path,
    width: int = 1080,
    height: int = 1350,
    browser_path: Optional[str] = None,
) -> Path:
    """Render an HTML document to a pixel-exact PNG image."""
    binary = browser_path or find_chromium_binary()
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yandow_png_") as tmpdir:
        html_file = Path(tmpdir) / "card.html"
        html_file.write_text(html_content, encoding="utf-8")
        file_url = html_file.as_uri()

        cmd = [
            binary,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={width},{height}",
            f"--screenshot={output_path}",
            file_url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        if proc.returncode != 0 or not output_path.exists():
            raise RuntimeError(
                f"Failed to export PNG (code {proc.returncode}): {proc.stderr.strip()}"
            )

    return output_path


def html_to_pdf(
    html_content: str,
    output_path: Path,
    browser_path: Optional[str] = None,
) -> Path:
    """Render an HTML document to a print-ready A4 PDF file."""
    binary = browser_path or find_chromium_binary()
    output_path = Path(output_path).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yandow_pdf_") as tmpdir:
        html_file = Path(tmpdir) / "report.html"
        html_file.write_text(html_content, encoding="utf-8")
        file_url = html_file.as_uri()

        cmd = [
            binary,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output_path}",
            file_url,
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0 or not output_path.exists():
            raise RuntimeError(
                f"Failed to export PDF (code {proc.returncode}): {proc.stderr.strip()}"
            )

    return output_path
