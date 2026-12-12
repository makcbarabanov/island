-- Предложение. На production не применять без отдельного разрешения Макса.
-- Разрешение показывать телефон другим жителям.
-- По умолчанию выключено у существующих и новых записей.
-- Откат: ALTER TABLE users DROP COLUMN IF EXISTS phone_visible;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS phone_visible BOOLEAN NOT NULL DEFAULT false;

COMMENT ON COLUMN users.phone_visible IS
    'Показывать телефон другим жителям. false — номер недоступен в профиле.';
