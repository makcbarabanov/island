-- Run only after v504/compatible rollback is serving the application.
-- The partial index already preserves existing day/achievement/news rules.
BEGIN;
ALTER TABLE feed_posts DROP CONSTRAINT IF EXISTS feed_posts_post_type_check;
ALTER TABLE feed_posts ADD CONSTRAINT feed_posts_post_type_check CHECK(post_type IN ('day','achievement','news','fulfillment'));
ALTER TABLE feed_posts DROP CONSTRAINT IF EXISTS feed_posts_user_id_post_type_post_date_key;
COMMIT;
