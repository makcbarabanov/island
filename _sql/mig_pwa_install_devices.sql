-- START 2027 / Tim advice: device-scoped PWA installation and install advice state.
-- Additive only. Existing pwa_install_state and app_install_notifications are preserved.
CREATE TABLE IF NOT EXISTS pwa_install_devices (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    installation_id UUID NOT NULL,
    -- NULL means device context exists (for example after “Позже”), not installation.
    installed_at TIMESTAMPTZ NULL,
    source TEXT NOT NULL DEFAULT 'automatic',
    platform TEXT,
    browser_context TEXT,
    last_seen_at TIMESTAMPTZ,
    install_advice_defer_until DATE,
    install_advice_defer_count INTEGER NOT NULL DEFAULT 0,
    install_advice_last_auto_shown_at TIMESTAMPTZ,
    install_advice_lease_until TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT pwa_install_devices_pk PRIMARY KEY (user_id, installation_id),
    CONSTRAINT pwa_install_devices_source_chk CHECK (source IN ('automatic', 'manual'))
);
CREATE INDEX IF NOT EXISTS idx_pwa_install_devices_user_seen
    ON pwa_install_devices (user_id, last_seen_at DESC);
