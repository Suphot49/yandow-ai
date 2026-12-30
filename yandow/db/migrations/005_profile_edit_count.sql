-- ============================================================
-- Migration 005: Profile Birth-Data Edit Counter
-- Allows 2 free birth-data edits per profile (for typo fixes or
-- adding newly known birth time), then charges 29 credits from
-- the 3rd birth-data edit onward to prevent chart-cycling abuse.
-- ============================================================

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS birth_edit_count INTEGER NOT NULL DEFAULT 0;
