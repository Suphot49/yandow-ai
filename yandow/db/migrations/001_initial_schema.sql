-- YANDOW AI (ญาณดาว) — Initial Supabase PostgreSQL Schema (Migration 001)
-- Run directly in Supabase SQL Editor to provision all 8 core tables.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Users (LINE OA Customers + Credit Balance + 12-Month Rolling Expiry)
CREATE TABLE IF NOT EXISTS users (
    id VARCHAR(36) PRIMARY KEY,
    line_user_id VARCHAR(64) NOT NULL UNIQUE,
    display_name VARCHAR(120),
    active_profile_id VARCHAR(36),
    credit_balance INTEGER NOT NULL DEFAULT 0 CHECK (credit_balance >= 0),
    credit_expires_at TIMESTAMPTZ,
    free_hook_used BOOLEAN NOT NULL DEFAULT FALSE,
    pdpa_consent_at TIMESTAMPTZ,
    conversation_state VARCHAR(40) NOT NULL DEFAULT 'idle',
    pending_service_type VARCHAR(32),
    pending_consultation_id VARCHAR(36),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_credit_expires ON users (credit_expires_at) WHERE credit_balance > 0;

-- 2. Profiles (Multi-Profile up to 5 per LINE user + Cached 3-System Natal Chart + Layer B Memory)
CREATE TABLE IF NOT EXISTS profiles (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label VARCHAR(80) NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    gender VARCHAR(16),
    birth_date DATE NOT NULL,
    birth_time TIME,
    birth_time_known BOOLEAN NOT NULL DEFAULT TRUE,
    birth_province VARCHAR(80) NOT NULL DEFAULT 'กรุงเทพมหานคร',
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    natal_chart_json JSONB NOT NULL,
    context_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_profiles_user_id ON profiles (user_id);

-- 3. Credit Ledger (Append-Only Financial Audit Log)
CREATE TABLE IF NOT EXISTS credit_ledger (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    reason VARCHAR(40) NOT NULL,
    ref_id VARCHAR(64),
    note VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_credit_ledger_user_created ON credit_ledger (user_id, created_at DESC);

-- 4. Receiving Accounts (Dynamic Back-End Switchable Bank / PromptPay Accounts)
CREATE TABLE IF NOT EXISTS receiving_accounts (
    id VARCHAR(36) PRIMARY KEY,
    label VARCHAR(100) NOT NULL,
    promptpay_id VARCHAR(32) NOT NULL,
    bank_code VARCHAR(16) NOT NULL,
    account_name_th VARCHAR(140) NOT NULL,
    account_name_en VARCHAR(140),
    account_no_masked VARCHAR(32),
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enforce at most ONE active receiving account at any moment
CREATE UNIQUE INDEX IF NOT EXISTS uq_receiving_accounts_single_active
    ON receiving_accounts (is_active) WHERE is_active = TRUE;

-- 5. Top-up Orders (Order Snapshot of Receiving Account + UNIQUE trans_ref Anti-Fraud)
CREATE TABLE IF NOT EXISTS topup_orders (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    package_code VARCHAR(32) NOT NULL,
    amount_thb DOUBLE PRECISION NOT NULL,
    credits_to_grant INTEGER NOT NULL,
    receiving_account_id VARCHAR(36) REFERENCES receiving_accounts(id) ON DELETE SET NULL,
    receiver_snapshot_json JSONB NOT NULL,
    promptpay_payload TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'pending',
    trans_ref VARCHAR(128) UNIQUE,
    slip_raw_json JSONB,
    review_reason VARCHAR(255),
    paid_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_topup_orders_user_status ON topup_orders (user_id, status);

-- 6. Consultations (Tracks Service Tier + 49 THB 1x Follow-up Entitlement)
CREATE TABLE IF NOT EXISTS consultations (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id VARCHAR(36) NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    service_type VARCHAR(32) NOT NULL,
    credits_charged INTEGER NOT NULL,
    followups_remaining INTEGER NOT NULL DEFAULT 0,
    followup_expires_at TIMESTAMPTZ,
    status VARCHAR(24) NOT NULL DEFAULT 'completed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_consultations_profile ON consultations (profile_id, created_at DESC);

-- 7. Chat Messages (Layer A: Full Profile-Scoped Chat History)
CREATE TABLE IF NOT EXISTS chat_messages (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id VARCHAR(36) NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    consultation_id VARCHAR(36) REFERENCES consultations(id) ON DELETE SET NULL,
    role VARCHAR(16) NOT NULL,
    content TEXT NOT NULL,
    model_used VARCHAR(64),
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_profile_created ON chat_messages (profile_id, created_at);

-- 8. Reports (Generated 199 THB Deep Report PDFs)
CREATE TABLE IF NOT EXISTS reports (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    profile_id VARCHAR(36) NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    consultation_id VARCHAR(36) REFERENCES consultations(id) ON DELETE SET NULL,
    target_year_be INTEGER NOT NULL,
    pdf_storage_path VARCHAR(500) NOT NULL,
    report_json JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_reports_profile ON reports (profile_id, created_at DESC);
