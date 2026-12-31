-- Keep historical account-level rows (installation_id NULL), scope new rows to a browser/PWA context.
ALTER TABLE app_install_notifications
    ADD COLUMN IF NOT EXISTS installation_id UUID;
CREATE INDEX IF NOT EXISTS idx_app_install_notifications_device_created
    ON app_install_notifications (user_id, installation_id, created_at DESC);
