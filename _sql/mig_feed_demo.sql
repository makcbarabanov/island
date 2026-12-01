-- Демонстрационная лента декабря 2026. Настоящие таблицы здесь не меняются.
-- Лайк в колокольчике — отдельная запись, без удаления старых уведомлений.

CREATE TABLE IF NOT EXISTS feed_demo_runs (
    run_id TEXT PRIMARY KEY,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    label TEXT NOT NULL,
    virtual_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS feed_demo_runs_one_enabled
    ON feed_demo_runs ((1)) WHERE enabled;

CREATE TABLE IF NOT EXISTS feed_demo_posts (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES feed_demo_runs(run_id) ON DELETE CASCADE,
    user_id INTEGER NULL REFERENCES users(id),
    author_key TEXT NOT NULL,
    post_type TEXT NOT NULL CHECK (post_type IN ('day', 'event', 'news')),
    post_date DATE NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, author_key, post_type, post_date)
);

CREATE TABLE IF NOT EXISTS feed_demo_reactions (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES feed_demo_runs(run_id) ON DELETE CASCADE,
    post_id BIGINT NOT NULL REFERENCES feed_demo_posts(id) ON DELETE CASCADE,
    viewer_id INTEGER NOT NULL REFERENCES users(id),
    reaction TEXT NOT NULL CHECK (reaction IN ('proud', 'believe', 'with_you')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, post_id, viewer_id)
);

CREATE TABLE IF NOT EXISTS feed_demo_notices (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES feed_demo_runs(run_id) ON DELETE CASCADE,
    post_id BIGINT NOT NULL REFERENCES feed_demo_posts(id) ON DELETE CASCADE,
    recipient_id INTEGER NOT NULL REFERENCES users(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    reaction TEXT NOT NULL CHECK (reaction IN ('proud', 'believe', 'with_you')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, post_id, recipient_id, actor_id)
);

CREATE TABLE IF NOT EXISTS dream_like_notifications (
    id BIGSERIAL PRIMARY KEY,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dream_id INTEGER NOT NULL REFERENCES dreams(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dream_like_notifications_owner
    ON dream_like_notifications (owner_id, created_at DESC);

-- Одна реакция больше не заменяет остальные: уникальна связка зритель + публикация + вид.
ALTER TABLE feed_demo_reactions DROP CONSTRAINT IF EXISTS feed_demo_reactions_run_id_post_id_viewer_id_key;
CREATE UNIQUE INDEX IF NOT EXISTS feed_demo_reactions_user_post_kind
    ON feed_demo_reactions (run_id, post_id, viewer_id, reaction);

ALTER TABLE feed_demo_notices DROP CONSTRAINT IF EXISTS feed_demo_notices_run_id_post_id_recipient_id_actor_id_key;
CREATE UNIQUE INDEX IF NOT EXISTS feed_demo_notices_user_post_kind
    ON feed_demo_notices (run_id, post_id, recipient_id, actor_id, reaction);

-- Фирменная реакция новости. Старые три реакции личных постов остаются.
ALTER TABLE feed_demo_reactions DROP CONSTRAINT IF EXISTS feed_demo_reactions_reaction_check;
ALTER TABLE feed_demo_reactions ADD CONSTRAINT feed_demo_reactions_reaction_check
    CHECK (reaction IN ('proud', 'believe', 'with_you', 'together'));
ALTER TABLE feed_demo_notices DROP CONSTRAINT IF EXISTS feed_demo_notices_reaction_check;
ALTER TABLE feed_demo_notices ADD CONSTRAINT feed_demo_notices_reaction_check
    CHECK (reaction IN ('proud', 'believe', 'with_you', 'together'));
