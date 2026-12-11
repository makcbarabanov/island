-- ПРЕДЛОЖЕНИЕ. Не применять без явного разрешения Макса.
-- Стандарт связи 11.12.2026: phone уже есть; нужны MAX, WhatsApp, email.
-- Telegram username/phone: существующая users.telegram оставляем как свободную строку
-- (username и/или телефон); отдельную колонку не дробим без нужды.
-- MAX: ссылка профиля max.ru/u/...; поиск по номеру — в приложении MAX, не URL.
ALTER TABLE users ADD COLUMN IF NOT EXISTS contact_max TEXT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS contact_whatsapp VARCHAR(32) NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(255) NULL;
-- Опционально позже: флаги подтверждения ввода (не путать с верификацией оператора).
-- ALTER TABLE users ADD COLUMN IF NOT EXISTS contacts_confirmed JSONB NULL;
