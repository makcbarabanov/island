ALTER TABLE dream_favorite_notifications
    ADD COLUMN IF NOT EXISTS favorite_milestone integer,
    ADD COLUMN IF NOT EXISTS milestone_phrase text;

CREATE UNIQUE INDEX IF NOT EXISTS idx_favorite_notice_milestone
    ON dream_favorite_notifications (dream_id, favorite_milestone)
    WHERE favorite_milestone IS NOT NULL;
