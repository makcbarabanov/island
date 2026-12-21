# RUNBOOK — запуск и деплой (ОСТРОВ)

Единый операционный документ: **локальная песочница** и **прод** работают через **Docker Compose**. Прод на VPS **94.228.124.49** (islanddream.ru) — контейнер `app` за Nginx; старый `island.service` не используется.

**Связанные файлы:** [docker-compose.yml](../docker-compose.yml), [docker-compose.dev.yml](../docker-compose.dev.yml), [Dockerfile](../Dockerfile). Секреты и `DB_*` — только в **`.env`** (не коммитить).

## Проверенный live-контур (20.12.2026)

### Каноническая рабочая директория

Решением Макса от 21.12.2026 единственная постоянная рабочая директория проекта
`island` на ноутбуке и production — `/home/makc/Apps/island`. На ноутбуке этот
путь может быть symlink на `/home/makc/Data/Apps/island`. Between Us не входит в
production-контур.

Переход выполняется только после свежего dump БД, проверенного восстановления,
архивирования `.env`, cron/Bloom, logs и manifest медиа. Нельзя перезаписывать
`.env`, `media`, `private_media`, `logs`, backups и PostgreSQL. Старый
release-checkout сохраняется как rollback до успешного smoke и контрольного
периода.

- Production v605: code commit `d65649fb80e794428296a80e598654f58eeb93ec`, documentation commit `69232e04d27a9515ac0cbece929c71f3d0c29268`, image `sha256:8ae212cc97ceb093cb5bb65c570b552c6dbad96277fdd9ca057120dd70632baa`, Service Worker `island-pwa-v605`.
- Целевой постоянный checkout: `/home/makc/Apps/island`, ветка `fix/notifications-install-v566`.
- Текущий `/home/makc/Apps/island-reactions-release-21e4cad` сохраняется как rollback до отдельного разрешения на удаление.
- Compose production: `docker-compose.yml` + `docker-compose.production-storage.yml`; контейнер `island-app-1` за Nginx.
- Медиа mounts: `/home/makc/Apps/island/media` и `/home/makc/Apps/island/private_media`. Не переключать production на временные `island-*-release-*` каталоги и не удалять эти mounts.
- Единственный исполняемый путь выпуска: `scripts/release_production.sh`. Он вызывает preflight, сборку, deployment, smoke и cleanup, а также пишет `df`/`docker system df` в `/home/makc/Apps/island/logs/release_disk_usage.log`.
- Rollback-образы после v604: `island-app:rollback-1` (`sha256:c1fa87e2c3eff376a3a75d12d8de60a316499b064949e86c084ade76f4cdf77b`) и `island-app:rollback-2` (`sha256:691c3a84886000f5202e57d7236fb5257d0f14b092da74cfb6631a348218f558`). Дамп БД и restore обязательны до изменений приложения, способ проверки — `scripts/verify_restore_tmpfs.sh`.

Команды в исторических разделах ниже, где фигурируют `/home/makc/Apps/island`, `origin main` или прямой `docker compose up -d --build`, не использовать для текущего production: они сохранены как архивный контекст и заменены этим блоком.

---

## Принципы безопасного релиза

- **Git** переносит только **код и документацию**. Данные БД песка и прода **не** синхронизируются через `git pull`.
- Релизы на прод — только проверенные коммиты (префикс `prod:` по согласованию с владельцем репозитория).
- Синхронизация **данных** БД (песок ↔ прод) — только **отдельными дампами** и явной процедурой с бэкапом.

---

## Локальная песочница (Forge)

Не коммить `.env`.

### 1. Проверь `DB_HOST` в `.env`

| Условие | Команда запуска |
|--------|------------------|
| `DB_HOST=db` | Нужен локальный Postgres в Compose: **оба** файла compose. |
| `DB_HOST` — внешний хост (не `db`) | Только базовый compose **без** `docker-compose.dev.yml`. |

### 2. Запуск с локальной БД в Docker (типичный песок)

```bash
cd ~/Apps/island
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build --remove-orphans
```

### 3. Только приложение в Docker, БД снаружи

```bash
docker compose up --build
```

### 4. Smoke-check после старта

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml ps
curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:8001/dreams?user_id=1"
```

Ожидаемо: контейнер `db` = `healthy` (если используется dev-файл), `GET /dreams` = `200`.  
**Песок с dev-файлом:** приложение на **`http://127.0.0.1:8001`** (порт 8000 на хосте часто занят Cursor; в `docker-compose.dev.yml` — `ports: !override` → 8001).

### 5. Миграции и схема

- SQL в **`_sql/`** — в репозитории; применение:  
  `docker compose -f docker-compose.yml -f docker-compose.dev.yml exec app python3 run_migrate.py _sql/имя_файла.sql`
- **Урезанная БД** (нет `avatar_path`, `dreams_steps` и т.д.) — один раз:  
  `bash scripts/bootstrap_sandbox_db.sh` (схема `_sql/mig_sandbox_bootstrap.sql` + справочники + тестовый вход).
- После `pg_restore` многострочные миграции иногда удобнее через `psql` в контейнере `db` (см. п. 105 в [CHANGELOG.md](CHANGELOG.md)).
- Первичная схема: `init.sql`, дамп из `db_backups/*.dump`, затем миграции — по ситуации ([PROJECT.md](PROJECT.md)).

### 6. Запрос агенту в чате (шаблон)

«Подними сервер по RUNBOOK: проверь `DB_HOST` в `.env`, выбери правильный compose (с dev-файлом или без), после старта проверь `/dreams` и дай статус».

---

## Деплой из песочницы (Форж) — основной путь

Форж выкладывает согласованную задачу после своих технических проверок, без повторного вопроса. Команда **«Деплой»** запускает тот же цикл. Пока нет песочницы, доступной с телефона, мобильную приёмку Макс делает на production. Перед выкладкой известна стабильная версия и есть откат. С ноута (SSH-ключ на прод уже настроен):

> **Исторический пример.** Для текущего production этот фрагмент не запускается: используйте `scripts/release_production.sh` из постоянного checkout, указанного в live-блоке выше.

`release_disk_guard.sh preflight` блокирует новый релиз при свободном месте менее 2 GiB, предупреждает ниже 4 GiB и поддерживает метки `island-app:rollback-1` и `island-app:rollback-2`: текущий рабочий образ и два предыдущих проверенных образа. Совместимая метка `island-app:rollback` указывает на `rollback-1`. Образы других проектов не трогать.

После успешного smoke запустить исполняемую очистку незащищённых устаревших образов Island, BuildKit cache до 512 MiB и отмеченных временных сборок:

```bash
ssh makc@188.225.44.48 'cd /home/makc/Apps/island && ./scripts/release_disk_guard.sh cleanup --smoke-ok'
```

Если smoke не прошёл, очистку не запускать. Guard проверяет отсутствие активных сборок, не использует `docker image prune`, `docker image prune -a` или `docker system prune`, не трогает volumes, контейнеры, PostgreSQL, медиа и резервные копии.

### Обязательное правило production checkout

Production обслуживается из одного постоянного checkout, путь к которому фиксируется в release-записи и в конфигурации compose. Каталоги вида `island-*-release-*` являются временными и не должны подключаться к production без отдельной инвентаризации. Dirty checkout `/home/makc/Apps/island` с Bloom, логами или медиа не использовать как замену production checkout.

Единственный допустимый production-маршрут: `git pull --ff-only` → `release_disk_guard.sh preflight` → сборка → deployment → smoke → `release_disk_guard.sh cleanup --smoke-ok`. Прямые команды `docker compose up -d --build`, ручное создание образов и релиз без post-smoke cleanup считаются обходом регламента и запрещены.

Исполняемый wrapper этого маршрута — `scripts/release_production.sh`. Он записывает `df` и `docker system df` до/после каждого этапа в `release_disk_usage.log`, завершает выпуск при dirty checkout, неуспешном smoke или ошибке cleanup. Read-only монитор устанавливается из `deploy/island-disk-monitor.service` и `deploy/island-disk-monitor.timer`; для user-level systemd без root используется `deploy/island-disk-monitor.user.service`. Монитор только журналирует место и не удаляет файлы.

`release_disk_usage.log` ограничен 5 MiB. При превышении сохраняются три ротации (`.1`–`.3`), старшая удаляется; в журнал попадают только метрики диска/Docker и commit релиза, пользовательские данные туда не записываются.

Перед первым включением нового cleanup запускается `scripts/release_disk_guard.sh cleanup --dry-run`. Режим перечисляет только кандидатов и защищённые image ID, не вызывает удаление и не запускает prune. Фактический `cleanup --smoke-ok` разрешён только после проверки dry-run и успешного production smoke.

На каждом этапе сохранять фактические значения `df -B1 /` и `docker system df`. Показатель `reclaimable` в Docker — расчётный логический объём; успешность очистки подтверждается только ростом свободного места файловой системы. BuildKit может сохранять shared/active слои сверх целевого значения, поэтому после cleanup необходимо проверить остаточный cache и зафиксировать его в отчёте.

Временные checkout и каталоги сборок удаляются только после проверки: нет процессов и Docker mounts, нет dirty-файлов, все исходники и commit доступны в GitHub, уникальные файлы сохранены. Автоматический контроль места может блокировать релиз и отправлять предупреждение, но не удаляет рабочие каталоги, пользовательские файлы, media, volumes, PostgreSQL или backups.

Правило Cursor: `.cursor/rules/island-deploy.mdc`.

Окно **Продагента** для обычного `git pull` + rebuild **не обязательно**.

---

## Прод (Продагент), Docker — исторический запасной канал

> Этот раздел сохранён для разбора старых выпусков. Для v601 и следующих релизов он **не является рабочей инструкцией**: не использовать `/home/makc/Apps/island`, `origin/main`, прямой `docker compose up -d --build` или `git reset --hard`. Используйте постоянный checkout и `scripts/release_production.sh` из live-блока выше.

Каталог на сервере: **`/home/makc/Apps/island`**. В команде **не** должно быть `-f docker-compose.dev.yml`.

### Перед обновлением

```bash
cd /home/makc/Apps/island
git status
git rev-parse --short HEAD
git fetch origin
git log --oneline HEAD..origin/main
```

Если рабочее дерево не чистое — `git stash push -u -m "pre-deploy-$(date +%F)"`, затем деплой.

### Обновление кода и перезапуск стека

```bash
git pull --ff-only origin main
docker compose up -d --build
```

### Smoke-check

```bash
curl -sk https://islanddream.ru/index.html | grep -o '<span class="app-version"[^>]*>[0-9]*</span>' | head -1
curl -sk -o /dev/null -w "%{http_code}" https://islanddream.ru/stat/
```

После обновления `/stat/` — smoke API (живые данные из БД):

```bash
curl -sk -o /dev/null -w "%{http_code}" https://islanddream.ru/stat/api/snapshot.json
```

Опционально — статический файл для бэкапа: `.venv/bin/python3 scripts/build_stat_snapshot.py`

Проверить вручную: логин, мечты, шаги, аватар.

### Откат (если что-то пошло не так)

Сначала вернуть сохранённый рабочий образ, без новой сборки:

```bash
cd /home/makc/Apps/island
docker tag island-app:rollback-1 island-app:latest
docker compose up -d
```

Если нужен и прошлый код:

```bash
git reflog -10
git reset --hard <предыдущий_коммит>
docker compose up -d --build
```

### Чеклист роли Продагента

1. Сверить diff `HEAD` и `origin/main`.
2. Убедиться, что релиз согласован (`prod-safe`).
3. `git pull --ff-only` и `docker compose up -d --build`.
4. Smoke-check и отчёт.

Продагент **не** правит код на сервере вручную и не смешивает песочные и продовые конфиги.

### Два окна Cursor (чтобы не отправить задачу «не тому»)

Оба окна видят **один репозиторий** — Cursor **не знает** сам, Forge ты или Продагент.

- В **прод-окне:** включи правило **`.cursor/rules/island-prodagent-readonly.mdc`** и начинай сообщения с тега **`[ПРОД]`** (первая строка). Тогда агент не будет менять код без переспроса «МАКС, ЭТО ПРОД! …» и ответа **`ДА ПРОД`**.
- В **окне Forge:** это правило **не** включай, тег **`[ПРОД]`** не пиши.

Подробнее: **[AGENTS.md](../AGENTS.md)** в корне репозитория.

---

## Buddy digest (уведомления бадди, 23:00 МСК)

Ежедневные сообщения «не сделал шаги» / «не отправил отчёт» создаёт **`scripts/run_buddy_daily_digest.py`** — **не** HTTP внутри uvicorn. Спека: [buddy-alerts.md](buddy-alerts.md).

### Миграция (один раз после pull)

```bash
cd /home/makc/Apps/island
docker compose exec app python3 run_migrate.py _sql/mig_buddy_alerts.sql
```

Если файл уже применён — скрипт сообщит об этом.

### Cron на хосте (prod)

Пользователь должен **включить** уведомления в кабинете → «3. Уведомления для бадди» (зелёные переключатели).

```cron
# Каждый час — скрипт проверяет buddy_alert_daily_at в часовом поясе каждого subject
0 * * * * cd /home/makc/Apps/island && /home/makc/Apps/island/venv/bin/python scripts/run_buddy_daily_digest.py >> logs/buddy_digest.log 2>&1
```

Альтернатива (только 23:05 MSK, если у всех default 23:00):

```cron
5 23 * * * cd /home/makc/Apps/island && /home/makc/Apps/island/venv/bin/python scripts/run_buddy_daily_digest.py >> logs/buddy_digest.log 2>&1
```

### Smoke-check

```bash
cd /home/makc/Apps/island
venv/bin/python scripts/run_buddy_daily_digest.py
tail -20 logs/buddy_digest.log
```

Ожидаемо: строка `OK buddy digest tz=Europe/Moscow subjects=… created=…` (вне 23:00 часто `created=0` — нормально).

Ручной прогон **не** шлёт дубли: `buddy_daily_digest_runs` и `UNIQUE` на уведомлениях.

---

## Nginx и TLS (на хосте сервера)

Трафик снаружи идёт через **Nginx** → `proxy_pass` на приложение (контейнер слушает на хосте, например `127.0.0.1:8000`). Конфиг обычно в `/etc/nginx/sites-available/island`.

### Загрузка аватара (лимит тела запроса)

В приложении лимит аватара до **20 МБ**; в Nginx задай **`client_max_body_size`** не меньше (например **`25m`**), иначе возможна ошибка **413**.

### Раздача `media/`

Загрузка аватаров (`POST /avatar`) пишет в `media/avatars/` на **хосте** — в `docker-compose.yml` обязателен volume `./media:/app/media` (иначе файл остаётся только в контейнере, Nginx отдаёт 404).

```nginx
location /media/ {
    alias /home/makc/Apps/island/media/;
}
```

Права на каталоги для чтения процессом nginx (часто `www-data`):

```bash
chmod 755 /home/makc /home/makc/Apps/island /home/makc/Apps/island/media /home/makc/Apps/island/media/avatars
chmod 644 /home/makc/Apps/island/media/avatars/* 2>/dev/null || true
```

После правок конфига: `sudo nginx -t && sudo systemctl reload nginx`.

### HTTPS

Для islanddream.ru — типично **Certbot** (Let's Encrypt), конфиг в `sites-available` с `listen 443 ssl`. Секреты приложения — в **`.env`** на сервере (`chmod 600`).

### Лендинг Bridge: `/landing`

Статика в каталоге `landing/`. Публичный URL вида `https://www.islanddream.ru/landing/`. Форма «Творец» может использовать Google Apps Script URL в `landing/index.html` (см. комментарии в файле).

---

## Синхронизация данных БД (отдельно от кода)

**Одна кнопка (песок ← прод):**

```bash
cd ~/Apps/island
bash scripts/sync_data.sh      # с подтверждением
bash scripts/sync_data.sh -y     # без вопросов
```

Скрипт: дамп с прод-БД (`83.217.220.97` по умолчанию) → restore в `island-db-1` → `build_marathon_snapshot.py`.  
Клиент `pg_dump`: образ `postgres:17` (прод — PG 17; переопределение `PG_IMAGE` в env).  
После: **`http://127.0.0.1:8001/stat/`** с реальными данными. Прод **не** меняется.

Ручная процедура (если скрипт недоступен):

1. Продагент: при необходимости свежий dump на проде.  
2. Перенос дампа в песочницу.  
3. Forge: restore в Docker-БД песка.  
4. Проверка пользователей / мечт / аватаров.

Для контрольного восстановления без orphan-volume использовать:

```bash
bash scripts/verify_restore_tmpfs.sh ~/Backups/island/prod_<db>_YYYYMMDD_HHMMSS.dump
```

Скрипт запускает уникальный контейнер с `--rm` и `tmpfs` на `/var/lib/postgresql/data`, проверяет отсутствие volume mount, выполняет `pg_restore --exit-on-error`, сверяет контрольные количества и через `trap` подтверждает неизменность списка Docker volumes. Не использовать для этой проверки `docker rm -f` без `-v`, `docker compose down` или глобальный prune.

**Разовые правки данных на проде** (не схема): отдельные runbook-файлы, например [MERGE_USERS_68_128_PROD.md](MERGE_USERS_68_128_PROD.md) — merge дубликата София Авраменко (68→128); [MARATHON_CHAT_IMPORT_PROD.md](MARATHON_CHAT_IMPORT_PROD.md) — импорт истории марафона из `chat/result.json` в `_educ_*`.

### Политика хранения бэкапов (порядок в репозитории)

- Активные дампы хранить **вне репозитория**: `~/Backups/island`.
- Именование источника обязательно: `prod_<db>_YYYYMMDD_HHMMSS.dump` или `sandbox_<db>_YYYYMMDD_HHMMSS.dump`.
- В git хранить только скрипты и документацию; сами `.dump` и папки `db_backups*` не коммитить.
- Недельный чек: есть свежий дамп и тестовый `pg_restore` проходит в песочнице.
- Для restore-проверок обязательна `scripts/verify_restore_tmpfs.sh`; после неё число Docker volumes не должно измениться.
- BuildKit cache ограничивается `release_disk_guard.sh cleanup --smoke-ok` до 512 MiB после успешного smoke; активная сборка блокирует cleanup.
- Скрипт `db_backups/bu_db.sh` поддерживает переменные:
  - `BACKUP_DIR` (по умолчанию `~/Backups/island`)
  - `BACKUP_SOURCE` (`prod`/`sandbox`, по умолчанию `prod`)
  - `PG_HOST`, `PG_USER`, `PG_DB`, `PGPASSWORD`

---

## Архив

Исторические инструкции (в т.ч. старый **systemd** и копии прежних `DEPLOY` / `sync-prod-with-sandbox`): [Readme/archive/](archive/).
