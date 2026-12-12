-- Add before application release. Keep the column and selections on rollback.
ALTER TABLE users ADD COLUMN IF NOT EXISTS preferred_contact_channel text;
