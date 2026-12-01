# ОСТРОВ (The Island)

Социальная сеть для целеустремлённых людей: мечты, шаги, витрина, поддержка окружения. Стек: **FastAPI** + статический **HTML/JS/CSS**, **PostgreSQL**. Веб на проде: **Docker Compose** + **Nginx** + TLS (islanddream.ru, хост **188.225.44.48**).

---

## Как запустить и задеплоить?

Читай **[Readme/RUNBOOK.md](Readme/RUNBOOK.md)** — единый пульт: песочница с `docker-compose.dev.yml`, прод с `docker compose up -d --build`, без legacy-systemd в операционном контуре.

---

## Роли ИИ-семьи и топология

- **Forge** (Cursor) — Lead Developer в песочнице `~/Apps/island`: код, миграции, документация. Подробнее: [Readme/Forge.md](Readme/Forge.md).
- **Продагент** — только на прод-сервере (тот же репозиторий): `git pull`, Docker, проверки. Не смешивать с Forge (см. [Readme/PROJECT.md](Readme/PROJECT.md)). **Два окна Cursor:** как не перепутать чаты и включить жёсткий режим «без кода на проде» — см. **[AGENTS.md](AGENTS.md)** и правило **`.cursor/rules/island-prodagent-readonly.mdc`** (тег **`[ПРОД]`** в прод-окне).
- Внешний контекст семьи (Bloom и др.) — в Forge.md и bridge-контракте.

**Топология (справочно):** приложение и БД могут быть на разных хостах; переменные `DB_*` в `.env` на машине, где крутится контейнер `app`. Детали — [Readme/PROJECT.md](Readme/PROJECT.md) и RUNBOOK.

---

## Щупальца документации (`Readme/`)

| Документ | Зачем |
|----------|--------|
| **[Readme/RUNBOOK.md](Readme/RUNBOOK.md)** | Запуск, деплой, Nginx, smoke |
| **[Readme/PROJECT.md](Readme/PROJECT.md)** | Миссия, роли, правила, бэкапы, миграции |
| **[Readme/CHANGELOG.md](Readme/CHANGELOG.md)** | История изменений («что сделано») |
| **[Readme/UI-standards.md](Readme/UI-standards.md)** | UI-канон |
| **[Readme/tables.md](Readme/tables.md)** | Схема БД |
| **[Readme/rules.md](Readme/rules.md)** | Правила по типам мечт / `steps_rules` |
| **[Readme/structure.md](Readme/structure.md)** | ЛК, вёрстка, логика экранов |
| **[Readme/business_logic.md](Readme/business_logic.md)** | Фрагменты бизнес-логики (дневник, шаги) |
| **[Readme/feed_spec.md](Readme/feed_spec.md)** | Правила ленты: пост-событие и «День в пути» |
| **[Readme/CHATGPT.md](Readme/CHATGPT.md)** | Инструкция ChatGPT и общая папка Google Диска |
| **[Readme/DECISIONS.md](Readme/DECISIONS.md)** | Архитектурные решения (ADR) |
| **[Readme/bloom-api.md](Readme/bloom-api.md)** | HTTP API Остров ↔ Bloom |
| **[Readme/bloom-db-shared.md](Readme/bloom-db-shared.md)** | Общие таблицы БД и SSOT |
| **[Readme/sites-architecture.md](Readme/sites-architecture.md)** | Подсайты `/breakfast/`, `/landing/`, `/stat/` |
| **[Readme/STABLE_BASELINE.md](Readme/STABLE_BASELINE.md)** | Стабильная baseline, тег, счётчик версии |

Дополнительно: `migrations_applied.md`, `help_flow_spec.md`, `steps-editing-rfc.md`, `delete_users.md`, `archive-special-rules.md`, `Forge.md`. Архив наследия: **[Readme/archive/](Readme/archive/)**.

---

*Счётчик сборки в UI: элемент `.app-version` в `index.html`. Какой номер сейчас на проде — верх [Readme/STABLE_BASELINE.md](Readme/STABLE_BASELINE.md). Нижняя часть того файла — старая заморозка вёрстки, не текущий релиз.*

Порядок чтения для нового агента (Cursor или Codex): этот файл, затем [AGENTS.md](AGENTS.md).

## Закрытые мечты и внимание к пути

Закрытая мечта не показывается на витрине и не участвует в ленте. Её нет в карточке дня, в итоговой сводке, в подсчёте дня и в условии публикации. Закрытой считается мечта с `is_public = false`.

Неизменившийся количественный показатель — нормальная часть пути. Ценность не только в том, что число выросло или упало, но и в ежедневном или периодическом внимании к мечте. Событие с нулевой разницей появляется, когда человек сам сохранил то же число. Само по себе приложение такое событие не создаёт.

## Лента и уведомления

Лента показывает путь: день, событие, новость. Колокольчик это не повторяет.

В колокольчике остаются текст о реакции «Горжусь», «Верю в тебя» или «Я с тобой», текст о лайке мечты и текст о добавлении мечты в избранное. Уведомления о выполнении и невыполнении шагов, о процентах и о несданном отчёте больше не создаются и не показываются. Старые строки в базе остаются. Сдача отчёта, отметки шагов и учёт Марафона не меняются.

На личную публикацию человек может поставить все три реакции сразу: «Горжусь», «Верю в тебя», «Я с тобой». Повторное нажатие снимает только эту реакцию. У новости Острова вместо них одна реакция «Мечты реальнее вместе». Одна и та же реакция одного человека на одну публикацию не записывается второй раз. Демонстрационные реакции и их уведомления живут только внутри демонстрационной ленты и в обычный колокольчик не попадают.

## Правило дневника шагов

- `dreams_steps_events` хранит только рефлексию и явные комментарии.
- «Успешные» события (`completed`, `series_completed`) в дневнике не хранятся и очищаются сервером.
- Подробности и примеры: [Readme/business_logic.md](Readme/business_logic.md), [Readme/tables.md](Readme/tables.md).
