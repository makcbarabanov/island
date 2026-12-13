-- Комплексное ТЗ «Помощь и поддержка»: расширение словаря реакций.
-- Запускать только после независимого review и проверки на восстановленной копии.
-- Исторические строки feed_reactions не преобразуются и не удаляются.
BEGIN;
ALTER TABLE feed_reactions DROP CONSTRAINT IF EXISTS feed_reactions_reaction_check;
ALTER TABLE feed_reactions ADD CONSTRAINT feed_reactions_reaction_check CHECK (
  reaction IN ('together','proud','believe','with_you','support','admire','joy','inspired','hug',
               'gather','act','push','continue','risk','dare','breakthrough')
);
COMMIT;
