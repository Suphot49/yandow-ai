-- YANDOW AI (ญาณดาว) — Security Migration 002: Enable Row Level Security (RLS)
-- Locks down all 8 public tables against PostgREST `anon` and `authenticated` roles.
-- FastAPI backend connects via privileged PostgreSQL role (`DATABASE_URL`), which
-- bypasses RLS cleanly while blocking any unauthorized direct public API access.

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.credit_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.receiving_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.topup_orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.consultations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reports ENABLE ROW LEVEL SECURITY;

-- Defense-in-depth: revoke direct PostgREST table privileges from anon & authenticated
REVOKE ALL ON TABLE
    public.users,
    public.profiles,
    public.credit_ledger,
    public.receiving_accounts,
    public.topup_orders,
    public.consultations,
    public.chat_messages,
    public.reports
FROM anon, authenticated;
