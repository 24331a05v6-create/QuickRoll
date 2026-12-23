-- QuickRoll Workshop Attendance Marking System
-- Production PostgreSQL Schema for Supabase

-- Needed for gen_random_uuid() on older PostgreSQL versions (built-in on PG 13+).
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Users (admin, coordinator, student)
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    roll_no TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    mobile_no_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'coordinator', 'student')),
    qr_token TEXT UNIQUE NOT NULL,
    department TEXT,
    year TEXT,
    section TEXT,
    email TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Safe upgrade statements for existing databases created in Phase 1
ALTER TABLE users ADD COLUMN IF NOT EXISTS department TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS year TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS section TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT;

-- 2. Workshop sessions
CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    session_date DATE NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    created_by UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (end_time > start_time)
);

-- 3. Attendance records (one record per student per session)
CREATE TABLE IF NOT EXISTS attendance (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    student_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'Present' CHECK (status IN ('Present', 'Absent')),
    marked_by UUID REFERENCES users(id) ON DELETE SET NULL,
    marked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (session_id, student_id)
);

-- 4. One-time password reset tokens (hashed; serverless-safe)
CREATE TABLE IF NOT EXISTS password_resets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Helpful indexes
-- Note: PostgreSQL automatically creates unique indexes for UNIQUE constraints on
-- users(roll_no), users(qr_token), and password_resets(token_hash); explicit indexes are included for clarity.
CREATE INDEX IF NOT EXISTS idx_users_roll_no ON users (roll_no);
CREATE INDEX IF NOT EXISTS idx_users_qr_token ON users (qr_token);
CREATE INDEX IF NOT EXISTS idx_users_email_lower ON users (lower(email));
CREATE INDEX IF NOT EXISTS idx_attendance_session_id ON attendance (session_id);
CREATE INDEX IF NOT EXISTS idx_password_resets_user_id ON password_resets (user_id);

-- Row Level Security (blocks direct public/anon API access).
-- The Flask backend connects server-side with the Supabase service_role key, which bypasses RLS.
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE attendance ENABLE ROW LEVEL SECURITY;
ALTER TABLE password_resets ENABLE ROW LEVEL SECURITY;

-- Grant explicit privileges to service_role only (anon/authenticated stay blocked).
GRANT USAGE ON SCHEMA public TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.users, public.sessions, public.attendance, public.password_resets TO service_role;
