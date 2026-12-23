-- I-46/P-73: durable server-side fact of application installation/confirmation.
CREATE TABLE IF NOT EXISTS pwa_install_state (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    installed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    source TEXT NOT NULL DEFAULT 'automatic',
    platform TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT pwa_install_state_source_chk CHECK (source IN ('automatic', 'manual'))
);
