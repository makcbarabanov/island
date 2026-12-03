ALTER TABLE feed_reactions
    ADD COLUMN IF NOT EXISTS support_phrase text,
    ADD COLUMN IF NOT EXISTS support_read_at timestamptz;
