-- YANDOW AI (ญาณดาว) — Migration 003: Provision Supabase Storage Bucket `yandow-assets`
-- Public read bucket with UUID-keyed paths (cards/<uuid>.png, qr/<uuid>.png, reports/<uuid>.pdf)
-- so LINE Flex Messages and customer 199 THB PDF links work permanently without expiring.
-- Write/Delete is strictly restricted to backend service_role / secret key only (no anon write policies).

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'yandow-assets',
    'yandow-assets',
    TRUE,
    10485760, -- 10 MB max per asset
    ARRAY['image/png', 'image/jpeg', 'application/pdf']
)
ON CONFLICT (id) DO UPDATE SET
    public = EXCLUDED.public,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;
