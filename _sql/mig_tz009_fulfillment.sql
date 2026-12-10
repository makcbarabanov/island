-- TZ009, additive migration. Existing log rows and feed payloads stay unchanged.
BEGIN;
ALTER TABLE dreams ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS confirmed_at timestamptz;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS owner_id integer REFERENCES users(id);
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS request_key uuid;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS request_hash text;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS private_thanks text;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS external_help boolean;
ALTER TABLE dreams_log ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'legacy';
CREATE UNIQUE INDEX IF NOT EXISTS dreams_log_request_key ON dreams_log(owner_id,request_key) WHERE request_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS dreams_log_confirmation_day ON dreams_log(confirmed_at,dream_id) WHERE confirmed_at IS NOT NULL;
CREATE TABLE IF NOT EXISTS dream_fulfillment_helpers (
    fulfillment_id integer NOT NULL REFERENCES dreams_log(id) ON DELETE RESTRICT,
    user_id integer NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    PRIMARY KEY(fulfillment_id,user_id)
);
CREATE TABLE IF NOT EXISTS dream_status_events (
    id bigserial PRIMARY KEY,
    dream_id integer NOT NULL REFERENCES dreams(id) ON DELETE RESTRICT,
    user_id integer NOT NULL REFERENCES users(id),
    previous_status integer, next_status integer,
    comment text, cancelled_step_ids integer[] NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
INSERT INTO dreams_statuses(code,label_ru,icon)
VALUES ('failed','Не сбылась','') ON CONFLICT(code) DO NOTHING;
ALTER TABLE feed_posts ADD COLUMN IF NOT EXISTS fulfillment_id integer REFERENCES dreams_log(id) ON DELETE RESTRICT;
ALTER TABLE feed_posts ADD COLUMN IF NOT EXISTS fulfillment_dream_id integer REFERENCES dreams(id) ON DELETE RESTRICT;
ALTER TABLE feed_posts ADD COLUMN IF NOT EXISTS retained_dream_ids integer[] NOT NULL DEFAULT '{}';
ALTER TABLE feed_posts ADD COLUMN IF NOT EXISTS media_snapshot jsonb NOT NULL DEFAULT '{}';
ALTER TABLE feed_posts DROP CONSTRAINT IF EXISTS feed_posts_post_type_check;
ALTER TABLE feed_posts ADD CONSTRAINT feed_posts_post_type_check CHECK(post_type IN ('day','achievement','news','fulfillment'));
-- Keep the old full unique constraint while v503 is still serving requests.
-- Remove it ONLY after switching to the compatible application (activation).
CREATE UNIQUE INDEX IF NOT EXISTS feed_posts_regular_author_day ON feed_posts(user_id,post_type,post_date) WHERE post_type <> 'fulfillment';
CREATE UNIQUE INDEX IF NOT EXISTS feed_posts_fulfillment_once ON feed_posts(fulfillment_id) WHERE fulfillment_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS feed_posts_fulfillment_dream_day ON feed_posts(fulfillment_dream_id,post_date) WHERE post_type='fulfillment';
COMMIT;
