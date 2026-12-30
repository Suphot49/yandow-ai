-- ============================================================
-- Migration 004: Confirm-Before-Charge Draft State & Timeout
-- Adds nullable columns to public.users so LINE Bot can hold a
-- pending question draft with a unique nonce (double-tap guard)
-- and auto-expire idle drafts after 15 minutes.
-- ============================================================

ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS pending_question_text TEXT,
    ADD COLUMN IF NOT EXISTS pending_draft_id VARCHAR(36),
    ADD COLUMN IF NOT EXISTS state_updated_at TIMESTAMPTZ;
