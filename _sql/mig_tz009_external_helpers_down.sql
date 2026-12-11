-- Reversible rollback for mig_tz009_external_helpers.sql.
-- This drops only the new column; it never rewrites legacy fulfillment data.
BEGIN;
ALTER TABLE dreams_log
    DROP COLUMN IF EXISTS external_helpers;
COMMIT;

