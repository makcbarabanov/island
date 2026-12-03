ALTER TABLE dream_favorite_notifications
    ADD COLUMN IF NOT EXISTS notice_unread boolean NOT NULL DEFAULT FALSE;
