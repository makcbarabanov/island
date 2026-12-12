-- Apply before the application release. Keep this table on application rollback.
CREATE TABLE IF NOT EXISTS contact_reminder_state (
    user_id integer PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    shown_at timestamptz,
    pending boolean NOT NULL DEFAULT false,
    dismissed boolean NOT NULL DEFAULT false
);
