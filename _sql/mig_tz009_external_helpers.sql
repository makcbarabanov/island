-- TZ009: names of non-registered helpers, separate from private_thanks.
-- Apply only after a verified dump. Existing rows remain NULL and unchanged.
BEGIN;
ALTER TABLE dreams_log
    ADD COLUMN IF NOT EXISTS external_helpers text[];
COMMIT;

