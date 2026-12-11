-- ПРИМЕНЕНО на production 12.12.2026 по фразе Макса «ДА, МИГРАЦИЯ КОНТАКТОВ И СТАТУСОВ».
-- Дамп: prod_default_db_20261211_222722_before_contacts_status_mig.dump
--
-- Одна добавочная миграция: недостающие каналы связи + отображаемый статус жителя.
-- Не путать с users.status (boolean) — это другое поле.

-- 1) Контакты (стандарт Штаба 11.12.2026)
-- Уже есть: phone, telegram, vk.
ALTER TABLE users ADD COLUMN IF NOT EXISTS contact_max TEXT NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS contact_whatsapp VARCHAR(32) NULL;
ALTER TABLE users ADD COLUMN IF NOT EXISTS email VARCHAR(255) NULL;

COMMENT ON COLUMN users.contact_max IS 'MAX: ссылка max.ru/u/… и/или номер для поиска в приложении';
COMMENT ON COLUMN users.contact_whatsapp IS 'WhatsApp: номер (может совпадать с phone или быть другим)';
COMMENT ON COLUMN users.email IS 'Электронная почта; добровольно';

-- 2) Справочник статусов жителей (расширяемый; не админ-права)
CREATE TABLE IF NOT EXISTS resident_status_codes (
    code TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 100
);

INSERT INTO resident_status_codes (code, title, sort_order) VALUES
    ('island_resident', 'Житель Острова', 100),
    ('dream_creator', 'Творец мечты', 10)
ON CONFLICT (code) DO UPDATE
SET title = EXCLUDED.title,
    sort_order = EXCLUDED.sort_order;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS resident_status_code TEXT;

UPDATE users
SET resident_status_code = 'island_resident'
WHERE resident_status_code IS NULL;

ALTER TABLE users
    ALTER COLUMN resident_status_code SET DEFAULT 'island_resident';

ALTER TABLE users
    ALTER COLUMN resident_status_code SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'users_resident_status_code_fkey'
    ) THEN
        ALTER TABLE users
            ADD CONSTRAINT users_resident_status_code_fkey
            FOREIGN KEY (resident_status_code)
            REFERENCES resident_status_codes(code);
    END IF;
END $$;

-- 3) Назначение «Творец мечты» по user_id (не по текстовому имени в коде приложения).
-- Проверено на production 12.12.2026:
--   1  = Макс Барабанов
--   17 = Света Щербинина
--   129 = Екатерина Шалипчик
UPDATE users
SET resident_status_code = 'dream_creator'
WHERE id IN (1, 17, 129);

-- Откат (вручную, при необходимости):
-- UPDATE users SET resident_status_code = 'island_resident' WHERE id IN (1, 17, 129);
-- ALTER TABLE users DROP CONSTRAINT IF EXISTS users_resident_status_code_fkey;
-- ALTER TABLE users DROP COLUMN IF EXISTS resident_status_code;
-- DROP TABLE IF EXISTS resident_status_codes;
-- ALTER TABLE users DROP COLUMN IF EXISTS contact_max;
-- ALTER TABLE users DROP COLUMN IF EXISTS contact_whatsapp;
-- ALTER TABLE users DROP COLUMN IF EXISTS email;
