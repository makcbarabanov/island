-- Откат допустим только если новые значения реакций уже отсутствуют.
BEGIN;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM feed_reactions WHERE reaction NOT IN ('together','proud','believe','with_you')) THEN
    RAISE EXCEPTION 'rollback blocked: new reaction rows exist';
  END IF;
END $$;
ALTER TABLE feed_reactions DROP CONSTRAINT IF EXISTS feed_reactions_reaction_check;
ALTER TABLE feed_reactions ADD CONSTRAINT feed_reactions_reaction_check CHECK (reaction IN ('together','proud','believe','with_you'));
COMMIT;
