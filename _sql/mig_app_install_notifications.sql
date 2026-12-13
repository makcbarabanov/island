-- I-46: история показов напоминания об установке приложения.
-- Применять отдельно после согласования Макса; код приложения без таблицы
-- намеренно не выкладывать.
CREATE TABLE IF NOT EXISTS app_install_notifications (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_app_install_notifications_user_created
    ON app_install_notifications (user_id, created_at DESC);

-- Down-вариант: таблицу не удалять автоматически, чтобы сохранить историю.
