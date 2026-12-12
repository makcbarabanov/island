-- Apply before the new code. Keep recorded changes on application rollback.
CREATE TABLE IF NOT EXISTS user_phone_change_history (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id integer NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    previous_phone text NOT NULL,
    changed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS user_phone_change_history_lookup
    ON user_phone_change_history (previous_phone, user_id, changed_at DESC, id DESC);
