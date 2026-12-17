# Таблицы базы данных (ОСТРОВ)

Описание таблиц, используемых приложением. Структура восстановлена по миграциям (`_sql/`), `init.sql` и коду `main.py`. В реальной БД могут быть дополнительные колонки (например, в `dreams` — из импортов или других систем).

---

## Действующие таблицы

### 1. `users`

**Назначение:** Пользователи платформы. Учётные данные для входа (телефон, хеш пароля), профиль (имя, фамилия, город). Используется при логине, регистрации и в админке.

| Колонка         | Тип           | Описание |
|-----------------|---------------|----------|
| `id`            | SERIAL PRIMARY KEY | Уникальный идентификатор пользователя. |
| `name`          | VARCHAR(100)  | Имя. |
| `surname`       | VARCHAR(100)  | Фамилия. В API часто склеивается с именем в `full_name`. |
| `phone`         | VARCHAR(20) UNIQUE | Телефон (уникальный), используется как логин. |
| `city`          | VARCHAR(100)  | Город. |
| `password_hash` | TEXT          | Хеш пароля (bcrypt) или устаревшее значение в открытом виде. |
| `avatar_path`   | VARCHAR(255) NULL | Путь к файлу аватарки относительно каталога `media/` (например `avatars/123.jpg`). Файлы лежат в `media/avatars/`. Миграция mig_012. |
| `buddy_id`      | INT NULL           | ID бадди (другой пользователь). Связь один-на-один: бадди может просматривать мечты этого пользователя в разделе «Бадди». Взаимно: у бадди в `buddy_id` указывается этот пользователь. Миграция mig_013. |
| `buddy_trust`   | BOOLEAN DEFAULT false | Уровень доверия к бадди: true — бадди может редактировать мечты этого пользователя (статус, шаги, удаление и т.д.); false — только просмотр. Миграция mig_014. |
| `telegram`      | VARCHAR(100) NULL | Логин в Telegram для модалки «Хочу помочь»: @username или t.me/username. Если заполнено — в модалке «Связаться с автором» появится кнопка Telegram. Миграция mig_showcase_tables. |
| `vk`            | VARCHAR(255) NULL | VK (ссылка на профиль) для модалки «Хочу помочь». Миграция mig_showcase_tables. |
| `contact_max`   | TEXT NULL | MAX: ссылка `max.ru/u/…` и/или номер. Добровольно. Миграция `applied_20261212_users_contacts_and_resident_status.sql`. |
| `contact_whatsapp` | VARCHAR(32) NULL | WhatsApp-номер (может совпадать с `phone`). Добровольно. Та же миграция. |
| `email`         | VARCHAR(255) NULL | Электронная почта. Добровольно. Та же миграция. |
| `phone_visible` | BOOLEAN NOT NULL DEFAULT false | Показывать телефон другим жителям. Предложено в `_sql/proposed_mig_users_phone_visible.sql`. На production колонка не создавалась. Пока колонки нет, профиль считает телефон скрытым. |
| `resident_status_code` | TEXT NOT NULL DEFAULT `'island_resident'` | Отображаемый статус жителя (`island_resident` / `dream_creator`). FK → `resident_status_codes`. Не админ-права. Та же миграция. |
| `gender`        | VARCHAR(1) NULL   | Пол: `'m'` — мальчик, `'f'` — девочка. Для фильтра в модалке «Добавить бадди». Миграция mig_users_gender. |
| `buddy_alert_daily_at` | TIME NOT NULL DEFAULT '23:00:00' | Время ежедневного digest для бадди (пропущенные шаги / отчёт не отправлен). Миграция mig_buddy_alerts. |
| `timezone`      | VARCHAR(64) NULL | IANA-часовой пояс для `buddy_alert_daily_at`. NULL — default приложения `Europe/Moscow` (v2). Миграция mig_buddy_alerts. |
| `created_at`    | TIMESTAMPTZ NULL  | Дата/время регистрации. Заполняется для новых пользователей (`DEFAULT NOW()`). У старых записей — **NULL** (дата неизвестна). Миграция `mig_users_created_at.sql`. |
| `last_seen_at`  | TIMESTAMPTZ NULL  | Последняя активность в ЛК (логин, отметка шага, отправка отчёта). Миграция `mig_users_last_seen_stat_exclude.sql`. |
| `exclude_from_stat` | BOOLEAN NOT NULL DEFAULT false | Исключить из блока «Активные участники» в `/stat/` (тестовые аккаунты). |
| `profile_books_visible` | BOOLEAN NOT NULL DEFAULT true | Показывать список прочитанных и прослушанных книг в публичном профиле. Подготовлено миграцией `_sql/mig_users_profile_books_visible.sql`. На production колонка пока не создавалась. |

Справочник статусов: таблица `resident_status_codes` (`code`, `title`, `sort_order`). Стартовые коды: `dream_creator` («Творец мечты»), `island_resident` («Житель Острова»).

---

### 2. `dreams`

**Назначение:** Мечты участников. Основная сущность личного кабинета: текст мечты, владелец (`user_id`), дедлайн, цена, статус и категория (связь со справочниками), шаги подгружаются из `dream_steps`. Таблица используется в GET/POST/PATCH/DELETE мечт.

| Колонка           | Тип            | Описание |
|-------------------|----------------|----------|
| `id`              | SERIAL PRIMARY KEY | Уникальный идентификатор мечты. |
| `date`            | DATE / TIMESTAMP   | Дата создания мечты. В миграциях: `date TIMESTAMP DEFAULT NOW()` или `DATE DEFAULT CURRENT_DATE`. NOT NULL. |
| `user_id`         | INT NOT NULL   | Владелец мечты, ссылка на `users.id`. |
| `dream`           | TEXT NOT NULL  | Текст мечты. Основное поле, отображается в таблице и в модалках. |
| `what_need`       | JSONB          | Что нужно для осуществления (массив). Может присутствовать в БД из других систем, приложением ОСТРОВ не используется. |
| `interference`    | JSONB          | Что мешает осуществить (массив). Не используется приложением. |
| `completion_count`| INT            | Количество раз, когда мечта была воплощена. Не используется приложением. |
| `helpers_id`      | JSONB          | Массив ID пользователей, которые помогли. Не используется приложением. |
| `created_at`      | TIMESTAMP      | Дата/время создания записи в БД. Может быть в БД, в миграциях проекта нет. |
| `updated_at`      | TIMESTAMP      | Дата/время последнего обновления. Может быть в БД, в миграциях проекта нет. |
| `price`           | NUMERIC(12,2) / VARCHAR(50) | Цена (руб.). В миграции — NUMERIC; в некоторых БД — VARCHAR. В API отдаётся числом. |
| `title`           | VARCHAR(500)  | Краткий заголовок. Добавлен в mig_001; в API текст мечты берётся из `dream`, не из `title`. |
| `description`     | TEXT          | Расширенное описание. В API не используется. |
| `image_url`       | TEXT NULL     | Внутренний путь фото в непубличном `private_media/dreams/`. Клиент получает только защищённый URL `GET /dreams/{id}/photo`. |
| `product_url`     | TEXT NULL     | Необязательная внешняя ссылка `http/https`. |
| `measure_enabled` | BOOLEAN NOT NULL DEFAULT false | Использовать измеримый результат вместо прогресса по шагам. |
| `measure_unit`    | VARCHAR(50) NULL | Единица измерения результата. |
| `measure_initial` | NUMERIC NULL  | Зафиксированная начальная точка. |
| `measure_current` | NUMERIC NULL  | Текущее фактическое значение. |
| `measure_target`  | NUMERIC NULL  | Целевое значение. |
| `is_public`       | BOOLEAN DEFAULT true | Приватность: true = мечта открытая (попадает в витрину), false = приватная (анонимная, не в витрине). По умолчанию все открытые. Миграция mig_011. |
| `progress`        | INT DEFAULT 0 | Прогресс (0–100 или иная шкала). В API не используется. |
| `deadline`        | DATE          | Дедлайн (дата, до которой нужно осуществить). В БД и API — `YYYY-MM-DD`; в ЛК (`index.html`) в списках и текстовых полях модалки шага показывается и вводится сокращённо `dd.mm.yy`. |
| `status_id`       | INT NOT NULL DEFAULT 1 | Ссылка на `dreams_statuses.id`. Добавлен в mig_006. Значения не меняются при архивировании. |
| `archived`        | BOOLEAN NOT NULL DEFAULT false | Архив. `true` скрывает мечту из вкладок «Все», «Сейчас», «План», «Готово». Статус, шаги, фото и прогресс сохраняются. Миграция `_sql/mig_dreams_archived.sql`. |
| `category_id`     | INT NULL      | Ссылка на `dreams_categories.id`. Добавлен в mig_006. NULL — без категории. |
| `rule_code`       | VARCHAR(100) NULL | Код правила из `steps_rules.rule_code` (например, `books_reading`, `diary_journal` — служебная мечта для свободных записей дневника). Если задан, к мечте применяется спецлогика (книги, финцель и т.д.). Миграция mig_books_module. |
| `settings`        | JSONB NULL    | Настройки мечты по правилу: для книг — `{"minutes_per_day": 15}`; для финцели — параметры анкеты (срок, «равные/разные», число внесения в месяц, при разных — суммы по месяцам или формула). Миграция mig_books_module. |

**Примечание:** Колонки `status` и `category` (VARCHAR) после mig_006/mig_006b удалены; вместо них используются `status_id` и `category_id`. Колонка `is_public` гарантируется миграцией mig_011 (ADD COLUMN IF NOT EXISTS, по умолчанию true). Фото, ссылка и измеримые поля добавляются идемпотентной миграцией `_sql/mig_dreams_measure_photo_link.sql`.

---

### 3. `dreams_log`

**Назначение:** Лог исполнений мечт — кто и когда отметил, что мечта сбылась. Одна мечта может сбываться многократно (разные люди или повторно). Используется для статистики в хедере: «Сбылось: N мечта, M раз». Миграция mig_016.

| Колонка                | Тип            | Описание |
|------------------------|----------------|----------|
| `id`                   | SERIAL PRIMARY KEY | Уникальный идентификатор записи. |
| `dream_id`             | INT NOT NULL   | Мечта. REFERENCES `dreams(id)` ON DELETE CASCADE. |
| `date`                 | DATE NOT NULL  | Дата исполнения. |
| `fulfilled_by_user_id` | INT NOT NULL   | Кто отметил исполнение. REFERENCES `users(id)`. |

Индексы: `idx_dreams_log_dream_id`, `idx_dreams_log_fulfilled_by`.

---

### 3b. `dream_measure_log`

**Назначение:** журнал изменений количественного результата мечты. Каждая запись — одно сохранение фактического числа из карточки или формы. Прогресс шагов сюда не пишется. Миграция `_sql/mig_dream_measure_log.sql`.

| Колонка | Тип | Описание |
|---------|-----|----------|
| `id` | BIGSERIAL PRIMARY KEY | Уникальный идентификатор записи. |
| `dream_id` | INT NOT NULL | Мечта. REFERENCES `dreams(id)` ON DELETE CASCADE. |
| `user_id` | INT NOT NULL | Кто внёс значение. REFERENCES `users(id)`. |
| `old_value` | NUMERIC NULL | Значение до изменения. Пусто, если факта ещё не было. |
| `new_value` | NUMERIC NOT NULL | Новое фактическое значение. |
| `unit` | VARCHAR(50) NULL | Единица на момент записи. |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Когда значение сохранено. |

Индекс: `idx_dream_measure_log_dream_created` на `(dream_id, created_at DESC)`.

---

### 3c. `resident_activity` и `resident_activity_epoch`

**Назначение:** факты осмысленных действий жителей для числа уникальных активных жителей за московские сутки. Таблицы создаёт приложение при запуске. Прошлые дни не заполняются. Сдача отчёта сюда не пишется. Определение — в корневом `README.md`, раздел «Активный житель».

| Колонка | Тип | Описание |
|---------|-----|----------|
| `id` | BIGSERIAL PRIMARY KEY | Строка факта. |
| `user_id` | INTEGER NOT NULL | Кто совершил действие. REFERENCES `users(id)` ON DELETE CASCADE. |
| `kind` | TEXT NOT NULL | `dream_created`, `step_created`, `step_done`, `step_waived`, `measure_changed`, `reaction`. |
| `activity_date` | DATE NOT NULL | Московская дата действия. |
| `created_at` | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Момент успешной записи. |

Индекс: `idx_resident_activity_day_user` на `(activity_date, user_id)`.

`resident_activity_epoch` хранит одну строку `id = 1`: `recording_from` — момент включения, `full_from` — первые полные сутки, следующий московский день после включения. Повторный запуск эту строку не меняет. День раньше `full_from` в подсчёте — отсутствие данных, не ноль. Житель с `exclude_from_stat` в число не входит, даже если строка факта есть.

---

### 4. `dreams_steps`

**Назначение:** Шаги к мечте (чек-лист). Каждая запись привязана к одной мечте (`dream_id`), имеет название, флаг «выполнено» и порядок сортировки. При удалении мечты шаги удаляются каскадно (ON DELETE CASCADE).

| Колонка    | Тип            | Описание |
|------------|----------------|----------|
| `id`       | SERIAL PRIMARY KEY | Уникальный идентификатор шага. |
| `dream_id` | INT NOT NULL   | Мечта, к которой относится шаг. REFERENCES `dreams(id)` ON DELETE CASCADE. |
| `title`    | VARCHAR(500) NOT NULL | Название шага. |
| `completed`| BOOLEAN DEFAULT false | Выполнен ли шаг (галочка в интерфейсе). |
| `sort_order` | INT DEFAULT 0 | Порядок отображения (меньше — выше в списке). |
| `deadline`   | DATE NULL     | Дедлайн шага (одна дата «сделать до»). Миграция mig_015. В API — `YYYY-MM-DD`; в ЛК текстовый ввод/списки — `dd.mm.yy`. |
| `start_time` | TIME NULL     | Время начала шага (HH:MM), необязательное. |
| `end_time`   | TIME NULL     | Время окончания шага (HH:MM), необязательное. |
| `series_id`  | VARCHAR(100) NULL | Идентификатор серии повторяющихся шагов. |
| `series_index` | INT NULL    | Порядковый номер шага внутри серии (1..N). |
| `series_total` | INT NULL    | Общее число шагов в серии. |
| `deleted`    | BOOLEAN DEFAULT false | Мягкое удаление: true — шаг скрыт из текущих, показывается в разделе «Шаги» в блоке «Удалённые» с возможностью восстановить. Миграция mig_015. |
| `waived`     | BOOLEAN NOT NULL DEFAULT false | Пользователь отметил шаг как **намеренно не выполненный** («минус»). Не смешивать с `deleted`: удаление — «как не создавал», waived — фиксация «не сделал» для статистики. Миграция `_sql/mig_dreams_steps_waived_events_late.sql`. |
| `completed_late` | BOOLEAN NOT NULL DEFAULT false | **Legacy:** колонка остаётся в БД после миграции; приложение с версии **277** не читает и не пишет это поле (нет отдельного статуса «с опозданием» в UI и отчётах). |
| `plan_amount` | NUMERIC(12,2) NULL | Для шагов финцели: плановая сумма за период (например, 17 000 ₽ в месяц). Округление до «красивых» сумм задаётся в `steps_rules` (например, `plan_round: thousands`). |
| `fact_amount` | NUMERIC(12,2) NULL | Для шагов финцели: фактически внесённая сумма за период. Редактируется пользователем; колонка «Итог» (профицит/дефицит/по плану) считается по плану и факту. |

Индекс (не таблица): `idx_dreams_steps_dream_id` на столбец `dreams_steps(dream_id)` — для быстрого поиска шагов по мечте (mig_001, имя обновлено в mig_017). Всё, что касается мечт, имеет префикс `dreams_`.

### 4c. `dreams_steps_events`

**Назначение:** дневник событий по шагам (переносы, отметка «не выполнен», явные комментарии). В ленту UI попадают записи с **непустым** пользовательским текстом; «успешные» события выполнения (`completed`, `series_completed`) в дневнике не хранятся (очищаются сервером) — см. [business_logic.md](business_logic.md). Миграция `_sql/mig_dreams_steps_waived_events_late.sql`.

| Колонка     | Тип            | Описание |
|-------------|----------------|----------|
| `id`        | BIGSERIAL PK   | |
| `step_id`   | INT NOT NULL REFERENCES `dreams_steps(id)` ON DELETE CASCADE | Шаг. |
| `dream_id`  | INT NOT NULL REFERENCES `dreams(id)` ON DELETE CASCADE | Мечта (денормализация для выборок). |
| `user_id`   | INT NOT NULL REFERENCES `users(id)` ON DELETE CASCADE | Кто совершил действие. |
| `event_type`| VARCHAR(40) NOT NULL | Например: `waived`, `waived_cleared`, `comment`, `deadline_changed` (типы `completed`/`series_completed` считаются legacy и удаляются серверной политикой дневника). |
| `message`   | TEXT NULL      | Текст для дневника / комментарий. |
| `linked_dream_ids` | JSONB NULL | Для `event_type=journal`: id мечт (привязка «ко всей мечте»). Предусмотрено миграцией `_sql/mig_diary_entry_links.sql`, но в production-схеме v601 колонка не обнаружена; миграция не считается применённой. |
| `linked_step_ids`  | JSONB NULL | Для `event_type=journal`: id конкретных шагов. Предусмотрено той же миграцией, но в production-схеме v601 колонка не обнаружена. |
| `created_at`| TIMESTAMPTZ NOT NULL DEFAULT NOW() | |

Индексы: `idx_dreams_steps_events_user_created`, `idx_dreams_steps_events_step`.

**Расхождение production v601:** код поддерживает чтение/запись этих двух полей, однако read-only проверка `information_schema` production `default_db` 18.12.2026 их не нашла. Не выполнять миграцию в рамках документального I-60; перед использованием привязок дневника требуется отдельное согласование, backup/restore и проверка совместимости.

---

### 4a. `dream_books`

**Назначение:** Книги внутри мечты с правилом «чтение» (`dreams.rule_code = 'books_reading'`). Отдельный домен: картотека книг, статус (в плане / читаю / слушаю / завершил), даты. Расписание по таким мечтам генерируется виртуально (одна строка на день на каждую активную книгу). Миграция mig_books_module.

| Колонка     | Тип            | Описание |
|-------------|----------------|----------|
| `id`        | SERIAL PRIMARY KEY | Уникальный идентификатор книги. |
| `dream_id`  | INT NOT NULL   | Мечта. REFERENCES `dreams(id)` ON DELETE CASCADE. |
| `title`     | VARCHAR(500) NOT NULL | Название книги. |
| `author`    | VARCHAR(300) NULL | Автор. |
| `status`    | VARCHAR(20) NOT NULL DEFAULT 'planned' | planned, reading, listening, finished (в UI: «Планирую», «Читаю», «Слушаю», «Прочитано»). |
| `started_at`| DATE NULL      | Дата перехода в «читаю»/«слушаю». |
| `deadline`  | DATE NULL      | Планирую закончить до. |
| `finished_at` | DATE NULL    | Фактическая дата завершения. |
| `linked_step_id` | INT NULL REFERENCES `dreams_steps(id)` ON DELETE SET NULL | Устаревшая ручная связь. Колонка существует только в БД, где применялась прежняя опциональная миграция. С v501 приложение её не читает и не изменяет. Действия библиотеки определяются статусами книг. |

Индексы: `idx_dream_books_dream_id`, `idx_dream_books_status`. В старой схеме возможен `idx_dream_books_linked_step_id` (не уникальный).

---

### 4b. `dream_books_log`

**Назначение:** Дневник чтения: факт по дням (дата, минуты, страницы). По наличию записи за дату в Расписании ставится галочка «Выполнено». Миграция mig_books_module.

| Колонка       | Тип            | Описание |
|---------------|----------------|----------|
| `id`          | SERIAL PRIMARY KEY | Уникальный идентификатор записи. |
| `book_id`     | INT NOT NULL   | Книга. REFERENCES `dream_books(id)` ON DELETE CASCADE. |
| `date`        | DATE NOT NULL  | Дата. |
| `minutes_spent` | INT NULL     | Сколько минут читал/слушал. |
| `pages_read`  | INT NULL       | Сколько страниц прочитал. |

UNIQUE(book_id, date). Индекс: `idx_dream_books_log_book_date`.

---

### 5. `dreams_statuses`

**Назначение:** Справочник статусов мечты. Используется для отображения и смены статуса в таблице и в модалках. Значения по умолчанию заданы в mig_005.

| Колонка   | Тип               | Описание |
|-----------|-------------------|----------|
| `id`      | SERIAL PRIMARY KEY | Уникальный идентификатор. В `dreams.status_id` хранится это значение. |
| `code`    | VARCHAR(50) UNIQUE NOT NULL | Код статуса: `planned`, `in_progress`, `done`. |
| `label_ru`| VARCHAR(100) NOT NULL | Подпись на русском: Запланировано, В работе, Выполнено. |
| `icon`    | VARCHAR(20)       | Иконка (эмодзи): 💡, ☭, ✅. |

Начальные данные (mig_005): planned — Запланировано 💡; in_progress — В работе ☭; done — Выполнено ✅.

**Статусы мечты (аналитика, отображение «мечта сбылась N раз»):**  
В колонке статусов мечты показывается не только иконка текущего статуса, но и число исполнений (если мечта сбывалась). Чтобы не нарушать ширину столбца: при 1–98 — иконка (галочка) + цифра; при 99–999 — **серебряный** статус (цифра «99+» / «100+» и т.д. в серебряном оформлении); при 10000 и выше — **золотой** статус мечты (золотая цифра «10000+»). Конкретные пороги и иконки уточняются в интерфейсе.

---

### 6. `dreams_categories`

**Назначение:** Справочник категорий мечты. Используется для выбора категории при создании/редактировании мечты и отображения в таблице. Значения по умолчанию заданы в mig_005.

| Колонка   | Тип               | Описание |
|-----------|-------------------|----------|
| `id`      | SERIAL PRIMARY KEY | Уникальный идентификатор. В `dreams.category_id` хранится это значение. |
| `code`    | VARCHAR(50) UNIQUE NOT NULL | Код категории: health, finance, relations, charity, projects, development. |
| `label_ru`| VARCHAR(100) NOT NULL | Подпись на русском. |
| `icon`    | VARCHAR(20)       | Иконка (эмодзи). |

Начальные данные (mig_005): health ❤️ Здоровье; finance 💰 Финансы; relations 💑 Отношения; charity 🤝 Благотворительность; projects 📋 Проекты; development 📚 Развитие.  
Дополнительно (mig_008): иконки для Семья 🏠 и Прочее 📦; добавлена категория sport ⚽ Спорт.  
(mig_009): добавлена категория spirituality 🙏 Духовность.  
(mig_010): добавлена категория achievements 🏆 Достижения.

---

### 7. `buddy_requests`

**Назначение:** Запросы «стать бадди». Пользователь A отправляет запрос пользователю B; B при заходе в кабинет видит запрос и может принять или отклонить. При принятии у обоих выставляется `users.buddy_id`. Миграция: `_sql/mig_buddy_requests.sql`.

| Колонка       | Тип            | Описание |
|---------------|----------------|----------|
| `id`          | SERIAL PRIMARY KEY | Уникальный идентификатор запроса. |
| `from_user_id`| INT NOT NULL   | Кто отправил. REFERENCES users(id) ON DELETE CASCADE. |
| `to_user_id`  | INT NOT NULL   | Кому отправлен запрос. REFERENCES users(id) ON DELETE CASCADE. |
| `status`      | VARCHAR(20) NOT NULL DEFAULT 'pending' | pending, accepted, declined, cancelled. |
| `created_at`  | TIMESTAMP WITH TIME ZONE DEFAULT NOW() | Дата создания. |

Индексы: `idx_buddy_requests_to_user`, `idx_buddy_requests_from_user`.

---

### 7a. `user_buddy_links`

**Назначение:** Хранит отношения «бадди»/помощник между пользователями с гибкими правами доступа. Таблица добавлена для поддержки Multi-Buddy System (epic: `user_buddy_links`). Это независимый слой авторизаций (не заменяет `users.buddy_id` и `buddy_requests`).

| Колонка     | Тип            | Описание |
|-------------|----------------|----------|
| `id`        | BIGSERIAL PRIMARY KEY | Уникальный идентификатор связи. |
| `viewer_id` | BIGINT NOT NULL | Кто смотрит/получает доступ. REFERENCES `users(id)` ON DELETE CASCADE. |
| `subject_id`| BIGINT NOT NULL | На кого даётся доступ. REFERENCES `users(id)` ON DELETE CASCADE. |
| `link_type` | VARCHAR(100) NOT NULL DEFAULT 'custom' | Тип связи (например, `mentor`, `coach`, `custom`). |
| `can_read`  | BOOLEAN NOT NULL DEFAULT true | Разрешение на чтение. |
| `can_write` | BOOLEAN NOT NULL DEFAULT false | Разрешение на запись/редактирование. |
| `status`    | VARCHAR(50) NOT NULL DEFAULT 'pending' | Статус связи: `pending`, `active`, `revoked`. |
| `created_at`| TIMESTAMPTZ NOT NULL DEFAULT NOW() | Дата создания записи. |
| `alert_steps_enabled` | BOOLEAN NOT NULL DEFAULT false | Subject разрешает уведомления бадди о **шагах** (синхронизируется в UI обоих кабинетов). Миграция mig_buddy_alerts. |
| `alert_reports_enabled` | BOOLEAN NOT NULL DEFAULT false | Subject разрешает уведомления бадди об **отчётах**. Миграция mig_buddy_alerts. |

**Ограничения:** `CHECK (viewer_id != subject_id)` — запрещает самосвязь (SRE правило).

Индексы: `idx_user_buddy_links_viewer`, `idx_user_buddy_links_subject`.

Миграции: `_sql/mig_user_buddy_links.sql`, `_sql/mig_buddy_alerts.sql` (additive).

---

### 8. `user_dream_views`

**Назначение:** Просмотры мечт в витрине. Одна запись = пользователь просмотрел мечту (карточка во вьюпорте). Используется для фильтра «Новые» (непросмотренные в приоритете) и «Просмотренные». Миграция mig_showcase_tables.

| Колонка   | Тип            | Описание |
|-----------|----------------|----------|
| `id`      | SERIAL PRIMARY KEY | Уникальный идентификатор. |
| `user_id` | INT NOT NULL   | Кто просмотрел. REFERENCES users(id) ON DELETE CASCADE. |
| `dream_id`| INT NOT NULL   | Какую мечту. REFERENCES dreams(id) ON DELETE CASCADE. |
| `viewed_at` | TIMESTAMP DEFAULT NOW() | Когда просмотрено. |

UNIQUE(user_id, dream_id). Индексы: `idx_user_dream_views_user`, `idx_user_dream_views_dream`.

---

### 9. `user_dream_favorites`

**Назначение:** Избранные мечты (лайки). Пользователь добавляет мечту в избранное для быстрого возврата. Миграция mig_showcase_tables.

| Колонка   | Тип            | Описание |
|-----------|----------------|----------|
| `id`      | SERIAL PRIMARY KEY | Уникальный идентификатор. |
| `user_id` | INT NOT NULL   | Кто добавил. REFERENCES users(id) ON DELETE CASCADE. |
| `dream_id`| INT NOT NULL   | Какую мечту. REFERENCES dreams(id) ON DELETE CASCADE. |
| `created_at` | TIMESTAMP DEFAULT NOW() | Когда добавлено. |

UNIQUE(user_id, dream_id). Индексы: `idx_user_dream_favorites_user`, `idx_user_dream_favorites_dream`.

---

### 9.0. `user_dream_likes`

**Назначение:** Лайк мечты. Не избранное. Прежние строки `user_dream_favorites` перенесены сюда один раз (`from_favorite = true`) и из избранного убраны. Повторный перенос не создаёт лайки и не трогает новые отметки. Миграция `_sql/mig_user_dream_likes.sql`.

| Колонка | Тип | Описание |
|---------|-----|----------|
| `id` | SERIAL PRIMARY KEY | |
| `user_id` | INT NOT NULL | Кто лайкнул. REFERENCES users(id) ON DELETE CASCADE. |
| `dream_id` | INT NOT NULL | Мечта. REFERENCES dreams(id) ON DELETE CASCADE. |
| `created_at` | TIMESTAMP NOT NULL DEFAULT NOW() | Когда поставлен лайк. У перенесённых строк сохранена прежняя дата. |
| `from_favorite` | BOOLEAN NOT NULL DEFAULT false | true только у строк, перенесённых из избранного. Откат удаляет лишь их. |

UNIQUE(user_id, dream_id).

### 9.1. `dream_favorite_notifications`

**Назначение:** Уведомления владельцу мечты о том, что мечту добавили в избранное. Одна запись — один факт «кто-то лайкнул»; в колокольчике показывается текст «Вашу мечту добавили в избранное» (имя того, кто добавил, не показываем). При снятии лайка запись не создаётся.

| Колонка     | Тип            | Описание |
|-------------|----------------|----------|
| `id`        | SERIAL PRIMARY KEY | Уникальный идентификатор. |
| `owner_id`  | INT NOT NULL   | Владелец мечты (кому уведомление). REFERENCES users(id) ON DELETE CASCADE. |
| `dream_id`  | INT NOT NULL   | Мечта. REFERENCES dreams(id) ON DELETE CASCADE. |
| `created_at`| TIMESTAMP WITH TIME ZONE DEFAULT NOW() | Когда добавлено в избранное. |

Индексы: по `owner_id` (для выборки уведомлений владельца), по `dream_id`. Миграция: `mig_favorite_notifications`.

---

### 9.2. `buddy_step_daily_reports`

**Назначение (проект схемы):** таблица предназначена для серверного факта «отчёт за день отправлен». В актуальном коде v601 copy/share не создают запись (`created=false`), поэтому наличие таблицы само по себе не доказывает сдачу отчёта. Спецификация: [buddy-alerts.md](buddy-alerts.md).

| Колонка       | Тип            | Описание |
|---------------|----------------|----------|
| `id`          | BIGSERIAL PRIMARY KEY | Уникальный идентификатор. |
| `user_id`     | BIGINT NOT NULL | Владелец отчёта. REFERENCES users(id) ON DELETE CASCADE. |
| `report_date` | DATE NOT NULL  | Календарный день отчёта. |
| `sent_at`     | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Когда зафиксирована отправка. |
| `send_method` | VARCHAR(16) NOT NULL | `copy` или `share`. CHECK constraint. |

UNIQUE(user_id, report_date). Индекс: `idx_buddy_step_daily_reports_user_date`.

---

### 9.3. `buddy_alert_notifications`

**Назначение:** In-app уведомления для бадди (🔔): 100% шагов, пропущенные шаги, отчёт не отправлен.

| Колонка        | Тип            | Описание |
|----------------|----------------|----------|
| `id`           | BIGSERIAL PRIMARY KEY | Уникальный идентификатор. |
| `recipient_id` | BIGINT NOT NULL | Кому (бадди). REFERENCES users(id) ON DELETE CASCADE. |
| `subject_id`   | BIGINT NOT NULL | О ком (владелец шагов). REFERENCES users(id) ON DELETE CASCADE. |
| `alert_type`   | VARCHAR(32) NOT NULL | `steps_success_100`, `steps_missed`, `report_not_sent`. |
| `report_date`  | DATE NOT NULL  | День, к которому относится alert. |
| `payload`      | JSONB NOT NULL DEFAULT '{}' | Детали: %, список шагов, имя subject. |
| `created_at`   | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Создано. |
| `read_at`      | TIMESTAMPTZ NULL | Прочитано (NULL = непрочитано). |

UNIQUE(recipient_id, subject_id, alert_type, report_date). Индексы: `idx_buddy_alert_notif_recipient_created`, `idx_buddy_alert_notif_unread`.

---

### 9.4. `buddy_daily_digest_runs`

**Назначение:** Идемпотентность cron `scripts/run_buddy_daily_digest.py` — одна запись на subject + день + kind, чтобы повторный запуск не дублировал alerts.

| Колонка      | Тип            | Описание |
|--------------|----------------|----------|
| `id`         | BIGSERIAL PRIMARY KEY | Уникальный идентификатор. |
| `subject_id` | BIGINT NOT NULL | Пользователь, чей день обработан. REFERENCES users(id) ON DELETE CASCADE. |
| `report_date`| DATE NOT NULL  | Календарный день. |
| `digest_kind`| VARCHAR(32) NOT NULL | `steps_missed` или `report_not_sent`. |
| `ran_at`     | TIMESTAMPTZ NOT NULL DEFAULT NOW() | Когда digest отработал. |

UNIQUE(subject_id, report_date, digest_kind).

---

### 10. `user_dream_help_intent`

**Назначение:** Намерение помочь — пользователь нажал «Хочу помочь» в витрине. **Две сущности:** (1) намерение — эта таблица; (2) факт исполнения — `dreams_log` (кто отметил, что мечта сбылась). Миграция mig_showcase_tables.

| Колонка   | Тип            | Описание |
|-----------|----------------|----------|
| `id`      | SERIAL PRIMARY KEY | Уникальный идентификатор. |
| `user_id` | INT NOT NULL   | Кто нажал. REFERENCES users(id) ON DELETE CASCADE. |
| `dream_id`| INT NOT NULL   | Какую мечту. REFERENCES dreams(id) ON DELETE CASCADE. |
| `created_at` | TIMESTAMP DEFAULT NOW() | Когда нажал. |

UNIQUE(user_id, dream_id). Индексы: `idx_user_dream_help_intent_user`, `idx_user_dream_help_intent_dream`.

---

### 11. `steps_rules`

**Назначение:** Справочник правил разбиения целей на шаги. Позволяет описывать типовые схемы (например, финансовые цели с годовой суммой, равномерно разбитой по месяцам) и применять их при создании мечты.

| Колонка        | Тип               | Описание |
|----------------|-------------------|----------|
| `id`           | SERIAL PRIMARY KEY | Уникальный идентификатор правила. |
| `category_code`| VARCHAR(50) NOT NULL | Код категории из `dreams_categories.code` (например, `finance`). |
| `rule_code`    | VARCHAR(100) NOT NULL | Внутренний код правила (например, `yearly_amount_by_month_equal`). |
| `rules`        | JSONB NOT NULL    | JSON с параметрами правила (описание, период, количество шагов, способ распределения и т.п.). |
| `comment`      | TEXT              | Человекочитаемый комментарий. Может содержать ссылку на раздел в **Readme/rules.md**, где описана полная пошаговая инструкция для этого правила (передача контекста новому админу/агенту).

Примеры записей: `yearly_amount_by_month_equal` (finance) — годовая сумма, равными долями по месяцам; `yearly_amount_by_month_custom` (finance) — разные суммы по месяцам (список или формула: первый месяц 0, второй A, множитель N, сумма за период = цель). Для финцели в **dreams.settings** могут храниться параметры анкеты: тип «заработать/накопить», срок, число внесения (день месяца в расписании), при «разные» — явные суммы по месяцам или параметры формулы.

---

### 12. `roadmap`

**Назначение:** Идеи и обратная связь по развитию продукта. Данные загружаются в roadmap.html из БД; добавление идей — через браузер (десктоп и мобильная версия). Миграция mig_roadmap.

| Колонка     | Тип            | Описание |
|-------------|----------------|----------|
| `id`        | SERIAL PRIMARY KEY | Уникальный идентификатор. |
| `step`      | INT NOT NULL   | Номер шага (№) для отображения. |
| `text`      | TEXT NOT NULL  | Текст идеи. |
| `section`   | VARCHAR(100)   | Раздел (Хедер, Витрина, Мечты и т.д.). |
| `status`    | VARCHAR(20) NOT NULL DEFAULT 'plan' | plan \| in_progress \| done. |
| `initiator` | VARCHAR(100)  | Инициатор (План, имя пользователя или тестировщика). |
| `count`     | INT NOT NULL DEFAULT 1 | Счётчик дубликатов (N). |
| `date_added`| DATE          | Дата добавления. |
| `date_done` | DATE          | Дата выполнения. |
| `priority`  | VARCHAR(20)   | Приоритет (high, mid, low). |
| `comment`   | TEXT          | Комментарий. |
| `created_at`| TIMESTAMP WITH TIME ZONE DEFAULT NOW() | Когда создана запись. |
| `series`    | VARCHAR(8)    | Код серии (`1226`, позже `0127`). Пусто у задач вне серии. Миграция `_sql/mig_roadmap_series.sql`. |
| `forge_done`| BOOLEAN NOT NULL DEFAULT FALSE | Отметка «Форж сделал». |
| `max_accepted` | BOOLEAN NOT NULL DEFAULT FALSE | Отметка «Макс принял». Ставит только Макс. |

Закрыто — только когда `forge_done` и `max_accepted` оба истинны. Поле `status` при этом само не меняется. Текущая серия для новых задач — `1226`.

Индексы: `idx_roadmap_status`, `idx_roadmap_section`. API: `GET /roadmap` (фильтр `series`), `POST /roadmap`, `POST /roadmap/accept` по постоянному номеру `step`.

---

### `vk_community_events`

**Назначение:** Append-only журнал VK Callback API сообщества («Творцы мечты»). Сырые события для контекста агента; не SSOT мечт. Миграция `_sql/mig_vk_community_events.sql`. Endpoint: `POST /api/v1/vk/callback`.

| Колонка       | Тип | Описание |
|---------------|-----|----------|
| `id`          | BIGSERIAL PK | |
| `group_id`    | BIGINT NOT NULL | id сообщества VK |
| `event_id`    | TEXT NOT NULL | id события Callback; UNIQUE с `group_id` |
| `event_type`  | TEXT NOT NULL | `message_new` \| `wall_post_new` \| `wall_reply_new` |
| `object_id`   | BIGINT NULL | id сообщения / поста / комментария |
| `from_id`     | BIGINT NULL | автор |
| `peer_id`     | BIGINT NULL | peer / owner / post_id (по типу) |
| `text`        | TEXT NULL | текст если есть |
| `raw_payload` | JSONB NOT NULL | полный payload |
| `ingested_at` | TIMESTAMPTZ | время записи |

---

## feed_posts

Настоящие публикации ленты. Вошедший читает опубликованные строки; закрытые мечты из ответа убираются. `post_date` — календарный день Europe/Moscow. «Нет» на день пишет `declined` и занимает единственную строку дня, чтобы 23:59 не создало дубль. «Нет» на событие строку не пишет. На экране демонстрации событие подписано «Событие»; в этой таблице тип называется `achievement`.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `id` | BIGSERIAL PK | |
| `user_id` | INTEGER NULL | автор-житель. Пусто у служебной новости: подпись лежит в `payload.author` |
| `post_type` | TEXT | `day`, `achievement` или `news` |
| `post_date` | DATE | московский день |
| `status` | TEXT | `published` или `declined` |
| `payload` | JSONB | мечты и шаги дня, было / стало / разница, либо текст и обложка новости |
| `created_at` | TIMESTAMPTZ | время появления |

Уникальность дня и события: `(user_id, post_type, post_date)`. У новости отдельный уникальный `payload.slug`. На production 1 декабря 2026 одна строка: `id = 2`, slug `welcome-2026-12-01`. День и событие по-прежнему закрыты замком `FEED_REAL_PUBLISH`.

## feed_reactions

Фирменная реакция настоящей новости. В колокольчик не пишется.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `id` | BIGSERIAL PK | |
| `post_id` | BIGINT | строка `feed_posts` |
| `viewer_id` | INTEGER | кто поставил |
| `reaction` | TEXT | `together` у новости; `proud`, `believe`, `with_you` у дня и события |
| `created_at` | TIMESTAMPTZ | появление |

Уникальность: `(post_id, viewer_id, reaction)`. Повтор той же реакции строку снимает.

## feed_demo_runs

Один демонстрационный прогон. 1 декабря 2026 строки удалены, таблица пустая. Одновременно включён может быть только один прогон.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `run_id` | TEXT PK | прогон |
| `enabled` | BOOLEAN | включён ли показ |
| `label` | TEXT | подпись |
| `virtual_date` | DATE | дата внутри демонстрации |
| `created_at` | TIMESTAMPTZ | появление |

## feed_demo_posts

Готовые демонстрационные публикации. Настоящие мечты и шаги отсюда не меняются.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `id` | BIGSERIAL PK | |
| `run_id` | TEXT | прогон |
| `user_id` | INTEGER NULL | чей аватар и имя, если есть |
| `author_key` | TEXT | `max`, `timur` или `svetlana` |
| `post_type` | TEXT | `day`, `event` или `news` |
| `post_date` | DATE | дата внутри сценария |
| `payload` | JSONB | слайды, числа, шаги |
| `created_at` | TIMESTAMPTZ | появление |

Уникальность: `(run_id, author_key, post_type, post_date)`.

## feed_demo_reactions

Реакции демонстрации декабря. С настоящей лентой и колокольчиком не смешиваются.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `run_id` | TEXT | прогон, сейчас `dec2026` |
| `post_id` | BIGINT | демонстрационная публикация |
| `viewer_id` | INTEGER | кто поставил |
| `reaction` | TEXT | `proud`, `believe`, `with_you` или `together` для новости |

Уникальность: `(run_id, post_id, viewer_id, reaction)`. Три разные реакции одного человека на одну публикацию допустимы. Повтор той же реакции не создаёт вторую строку. Старая уникальность без вида реакции снята.

## feed_demo_notices

Уведомления демонстрации. Их читает только лента, не колокольчик.

| Поле | Тип | Смысл |
| --- | --- | --- |
| `id` | BIGSERIAL PK | |
| `run_id` | TEXT | прогон |
| `post_id` | BIGINT | публикация |
| `recipient_id` | INTEGER | кому |
| `actor_id` | INTEGER | кто поставил реакцию |
| `reaction` | TEXT | тот же набор, что у реакций |
| `created_at` | TIMESTAMPTZ | появление |

Уникальность: `(run_id, post_id, recipient_id, actor_id, reaction)`.

## Актуальные таблицы (без префикса _old_)

Приложение ОСТРОВ использует: **users**, **dreams**, **dreams_log**, **dreams_categories**, **dreams_statuses**, **dreams_steps**, **dream_books**, **dream_books_log**, **dream_measure_log**, **buddy_requests**, **user_buddy_links**, **user_dream_views**, **user_dream_favorites**, **user_dream_likes**, **app_data_flags**, **dream_favorite_notifications**, **buddy_step_daily_reports**, **buddy_alert_notifications**, **buddy_daily_digest_runs**, **user_dream_help_intent**, **steps_rules**, **roadmap**, **telegram_chat_events**, **vk_community_events**, **feed_posts**, **feed_reactions**, **feed_demo_runs**, **feed_demo_posts**, **feed_demo_reactions**, **feed_demo_notices**, **dream_like_notifications**. Остальные таблицы в схеме `public` считаются неиспользуемыми.

## Таблицы с префиксом _old_

Миграция **mig_018** переименовывает все таблицы в `public`, которые не входят в список актуальных выше, добавляя префикс **`_old_`** (например: `darts` → `_old_darts`). Так наглядно выделяются актуальные таблицы. Если старая таблица снова понадобится, префикс убирают вручную (в DBeaver или миграцией `ALTER TABLE _old_<name> RENAME TO <name>`). Таблицы, уже начинающиеся с `_old_`, миграция не трогает.
