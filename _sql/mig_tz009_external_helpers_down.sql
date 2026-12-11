-- Compatibility rollback is intentionally a no-op.
-- Old application code ignores external_helpers, while dropping the column
-- would destroy names entered after the TZ009 release. Roll back the app only;
-- keep the additive column and all user data.
BEGIN;
SELECT 1;
COMMIT;

