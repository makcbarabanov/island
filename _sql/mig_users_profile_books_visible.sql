-- Видимость списка книг в публичном профиле.
-- По умолчанию список виден, в том числе у существующих жителей.
-- Production этим файлом сам не применяется.
ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_books_visible BOOLEAN NOT NULL DEFAULT TRUE;
