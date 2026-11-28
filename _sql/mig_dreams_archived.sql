-- Архив мечты: скрывает её из вкладок «Все», «Сейчас», «План», «Готово».
-- status_id не меняется. Шаги, фото и прогресс остаются.
ALTER TABLE dreams ADD COLUMN IF NOT EXISTS archived BOOLEAN NOT NULL DEFAULT false;
