-- START 2027 / Tim advice state. No backfill: rows are created lazily per user.
CREATE TABLE IF NOT EXISTS tim_advice_state (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    auto_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    state JSONB NOT NULL DEFAULT '{}'::jsonb,
    showcase_last_visited_at TIMESTAMPTZ,
    video_material_version TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS tim_advice_actions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    installation_id UUID,
    action_id UUID NOT NULL,
    advice_code TEXT NOT NULL,
    action TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT tim_advice_actions_action_key UNIQUE (user_id, action_id)
);
CREATE INDEX IF NOT EXISTS idx_tim_advice_actions_user_created
    ON tim_advice_actions (user_id, created_at DESC);
