-- Durable read state for service notifications.
ALTER TABLE app_install_notifications
  ADD COLUMN IF NOT EXISTS read_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_app_install_notifications_unread
  ON app_install_notifications (user_id, created_at DESC)
  WHERE read_at IS NULL;
