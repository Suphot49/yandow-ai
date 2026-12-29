"""
Asset Storage Adapters for YANDOW AI (ญาณดาว).

Provides a unified interface (`AssetStorage`) for storing and serving:
  - Free Hook Shareable Cards (`cards/<profile_id>.png`)
  - Dynamic PromptPay QR Images (`qr/<order_id>.png`)
  - Deep Report 199 THB Editorial PDFs (`reports/<consultation_id>.pdf`)

Automatically selects:
  - `SupabaseAssetStorage` when `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are set
    (essential for Cloud Run where container local disk is ephemeral).
  - `LocalAssetStorage` otherwise (zero-config local dev & hermetic pytest).
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

import httpx


class AssetStorage(ABC):
    """Abstract storage adapter returning direct HTTPS URLs usable by LINE Flex & LIFF."""

    @abstractmethod
    def save_bytes(self, rel_path: str, data: bytes, content_type: str) -> str:
        """Store raw bytes at `rel_path` (upsert) and return its public URL."""
        raise NotImplementedError

    def save_file(self, rel_path: str, local_file: Path, content_type: str) -> str:
        """Read bytes from `local_file`, upload/store at `rel_path`, and return its public URL."""
        return self.save_bytes(rel_path, Path(local_file).read_bytes(), content_type)

    @abstractmethod
    def get_url(self, rel_path: str) -> str:
        """Return the public URL for `rel_path`."""
        raise NotImplementedError

    @abstractmethod
    def exists(self, rel_path: str) -> bool:
        """Check whether an asset exists at `rel_path`."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, rel_path: str) -> None:
        """Delete an asset (used for PDPA profile deletion)."""
        raise NotImplementedError


def _clean_rel_path(rel_path: str) -> str:
    return rel_path.lstrip("/").replace("\\", "/")


class LocalAssetStorage(AssetStorage):
    """Stores assets on local filesystem and serves them via FastAPI `/assets/*`."""

    def __init__(self, assets_dir: Path, public_base_url: str) -> None:
        self.assets_dir = Path(assets_dir)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.public_base_url = public_base_url.rstrip("/")

    def save_bytes(self, rel_path: str, data: bytes, content_type: str) -> str:
        clean = _clean_rel_path(rel_path)
        dest = self.assets_dir / clean
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return self.get_url(clean)

    def get_url(self, rel_path: str) -> str:
        clean = _clean_rel_path(rel_path)
        return f"{self.public_base_url}/assets/{clean}"

    def exists(self, rel_path: str) -> bool:
        clean = _clean_rel_path(rel_path)
        return (self.assets_dir / clean).exists()

    def delete(self, rel_path: str) -> None:
        clean = _clean_rel_path(rel_path)
        target = self.assets_dir / clean
        if target.exists():
            target.unlink()


class SupabaseAssetStorage(AssetStorage):
    """
    Uploads assets directly to Supabase Storage REST API using backend-only
    `SUPABASE_SERVICE_ROLE_KEY` (or `sb_secret_...` key) and serves permanent
    public HTTPS URLs suitable for LINE Flex Messages & customer PDF downloads.
    """

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "yandow-assets",
        timeout_seconds: float = 20.0,
    ) -> None:
        self.supabase_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key.strip()
        self.bucket = bucket.strip()
        self.timeout_seconds = timeout_seconds

    def _auth_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }

    def save_bytes(self, rel_path: str, data: bytes, content_type: str) -> str:
        clean = _clean_rel_path(rel_path)
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{clean}"
        headers = {
            **self._auth_headers(),
            "Content-Type": content_type,
            "x-upsert": "true",
        }
        with httpx.Client(timeout=self.timeout_seconds) as client:
            resp = client.post(url, headers=headers, content=data)
            if resp.status_code not in (200, 201):
                raise RuntimeError(
                    f"Supabase Storage upload failed ({resp.status_code}): {resp.text[:300]}"
                )
        return self.get_url(clean)

    def get_url(self, rel_path: str) -> str:
        clean = _clean_rel_path(rel_path)
        return f"{self.supabase_url}/storage/v1/object/public/{self.bucket}/{clean}"

    def exists(self, rel_path: str) -> bool:
        clean = _clean_rel_path(rel_path)
        url = self.get_url(clean)
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.head(url)
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def delete(self, rel_path: str) -> None:
        clean = _clean_rel_path(rel_path)
        url = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{clean}"
        try:
            with httpx.Client(timeout=10.0) as client:
                client.delete(url, headers=self._auth_headers())
        except httpx.HTTPError:
            pass


def build_asset_storage(
    assets_dir: Path,
    public_base_url: str,
    supabase_url: Optional[str] = None,
    supabase_service_key: Optional[str] = None,
    bucket: Optional[str] = None,
) -> AssetStorage:
    """Factory choosing SupabaseAssetStorage when credentials exist, else LocalAssetStorage."""
    sb_url = (supabase_url if supabase_url is not None else os.getenv("SUPABASE_URL", "")).strip()
    sb_key = (
        supabase_service_key
        if supabase_service_key is not None
        else os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    ).strip()
    sb_bucket = (bucket or os.getenv("SUPABASE_STORAGE_BUCKET", "yandow-assets")).strip()

    if sb_url and sb_key:
        return SupabaseAssetStorage(
            supabase_url=sb_url,
            service_role_key=sb_key,
            bucket=sb_bucket,
        )
    return LocalAssetStorage(assets_dir=assets_dir, public_base_url=public_base_url)
