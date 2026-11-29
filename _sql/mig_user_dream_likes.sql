-- Лайки отдельно от избранного. Прежние 74 сердечка становятся лайками.
-- Повторный запуск ничего не копирует и не стирает новые реакции.
-- Откат не трогает лайки и избранное, появившиеся после релиза:
--   INSERT INTO user_dream_favorites (user_id, dream_id, created_at)
--   SELECT user_id, dream_id, created_at FROM user_dream_likes WHERE from_favorite
--   ON CONFLICT (user_id, dream_id) DO NOTHING;
--   DELETE FROM user_dream_likes WHERE from_favorite;
--   DELETE FROM app_data_flags WHERE key = 'favorites_to_likes_v1';

CREATE TABLE IF NOT EXISTS app_data_flags (
    key TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS user_dream_likes (
    id SERIAL PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dream_id INT NOT NULL REFERENCES dreams(id) ON DELETE CASCADE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    from_favorite BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (user_id, dream_id)
);

CREATE INDEX IF NOT EXISTS idx_user_dream_likes_user ON user_dream_likes (user_id);
CREATE INDEX IF NOT EXISTS idx_user_dream_likes_dream ON user_dream_likes (dream_id);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app_data_flags WHERE key = 'favorites_to_likes_v1') THEN
        INSERT INTO user_dream_likes (user_id, dream_id, created_at, from_favorite)
        SELECT f.user_id, f.dream_id, COALESCE(f.created_at, NOW()), TRUE
        FROM user_dream_favorites f
        ON CONFLICT (user_id, dream_id) DO NOTHING;

        DELETE FROM user_dream_favorites f
        USING user_dream_likes l
        WHERE l.user_id = f.user_id
          AND l.dream_id = f.dream_id
          AND l.from_favorite;

        INSERT INTO app_data_flags (key) VALUES ('favorites_to_likes_v1');
    END IF;
END $$;
