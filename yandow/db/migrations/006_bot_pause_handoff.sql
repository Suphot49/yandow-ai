-- ============================================================
-- Migration 006: Per-User Admin Handoff Bot Pause
-- Allows pausing automatic AI replies for 30 minutes when a
-- customer asks to speak with a human admin in LINE OA Manager.
-- ============================================================

ALTER TABLE public.users
    ADD COLUMN IF NOT EXISTS bot_paused_until TIMESTAMPTZ;
