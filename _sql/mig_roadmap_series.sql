-- Серия задач и двойная приёмка. Статусы и тексты не меняются.
ALTER TABLE roadmap ADD COLUMN IF NOT EXISTS series VARCHAR(8);
ALTER TABLE roadmap ADD COLUMN IF NOT EXISTS forge_done BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE roadmap ADD COLUMN IF NOT EXISTS max_accepted BOOLEAN NOT NULL DEFAULT FALSE;

UPDATE roadmap
SET series = '1226'
WHERE step BETWEEN 37 AND 56
  AND (series IS NULL OR series = '');
