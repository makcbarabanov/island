# Стабильная baseline (заморозка)

## Live baseline production (проверено 20.12.2026)

Текущий production — **v603**, кодовый commit `040c2be7292a34c78e9faf30ccd694c91263d555`, Docker image `sha256:c1fa87e2c3eff376a3a75d12d8de60a316499b064949e86c084ade76f4cdf77b`. Service Worker: `island-pwa-v603`.

Production обслуживается из постоянного checkout `/home/makc/Apps/island-reactions-release-21e4cad`, ветка `fix/notifications-install-v566`, контейнер `island-app-1`. Production Compose использует `docker-compose.yml` и `docker-compose.production-storage.yml`; media mounts остаются в `/home/makc/Apps/island/media` и `/home/makc/Apps/island/private_media`.

Штатный выпуск и откат описаны в [RUNBOOK.md](RUNBOOK.md); единственный wrapper — `scripts/release_production.sh`. Rollback после v603: `island-app:rollback-1` (текущий image `sha256:c1fa87e2c3eff376a3a75d12d8de60a316499b064949e86c084ade76f4cdf77b`) и `island-app:rollback-2` (`sha256:691c3a84886000f5202e57d7236fb5257d0f14b092da74cfb6631a348218f558`). PostgreSQL не откатывается Git-коммитом — используйте проверенный dump.

Ниже находится историческая заморозка от 02.12.2026. Она сохранена для аудита и не описывает текущий сайт.

## Что обслуживает пользователей сейчас

Перед выкладкой коллективного итога 2 декабря 2026 стабильная версия для отката: коммит `10ef590`, номер **453**, образ `sha256:e05bd7fabd54e93db0bb622540b5528dcfba1313552270435862b3160e6c7d9f`. Копия базы: `prod_default_db_20261202_1422_before_v456.dump`, sha256 `1c035aa0dff27a4fd2f1e41bdece6bc3266a035a32d2d418b7f79c282e80f751`. Восстановление прошло: 114 жителей, 398 мечт, 8472 шага, 4 поста. Откат образа: `docker tag island-app:rollback island-app:latest && docker compose up -d`.

Проверено **1 декабря 2026** после публикации приветствия.

| | |
|---|---|
| Каталог | Историческая freeze-запись: `/home/makc/Apps/island` на `188.225.44.48`; текущий production — постоянный checkout `/home/makc/Apps/island-reactions-release-21e4cad` на `94.228.124.49` (см. верхний live-блок) |
| Git на сайте | ветка `main`, коммит `a53fc6b`, версия **450**. Этот документ на сайт ещё не выкладывался |
| Версия в HTML | **451** после выкладки общих карточек ленты |
| Процесс | контейнер `island-app-1`, образ `island-app` |
| Лента | новость id 2 и день Тимура id 3 за 1 декабря 2026. `FEED_REAL_PUBLISH=1`. Ночное задание закомментировано |
| Копия базы перед открытием | `/home/makc/Backups/island/prod_default_db_20261201_1654_before_feed_open.dump`, sha256 `4b29d1acf7e695a79cb2d7ac550a4a2c37d860e33906531ef27351b69877d9ff`. Восстановление клиентом PostgreSQL 17.12 прошло. В копии 114 пользователей, 398 мечт, 8472 шага и ноль строк ленты |

Рабочая копия на сервере не чистая: рядом с коммитом лежат местные удаления, правка снимка статистики и посторонние файлы журналов. Они не входят в `a53fc6b`. Образ собирается из этой рабочей копии, поэтому он может содержать эти местные отличия.

Проверка 24 ноября 2026 фиксировала коммит `b0b6c43` и версию 413. Это история, не текущий сайт. Старый план «следующий номер 414» тоже история: номер с тех пор поднимался вместе с правками кода и сейчас равен 450. Копия перед удалением демонстрации остаётся: `prod_default_db_20261201_1552_before_demo_removal.dump`, sha256 `026272e591850f7c89321bdb8f9ed0edb05ac978af2608f00e3d5fb311d3f5fe`.

### Как устроен номер

- Файл `sw.js` в git содержит заготовку `island-pwa-v__ISLAND_APP_VERSION__`.
- При запросе `/sw.js` сервер подставляет цифры из `.app-version`.
- `index.html` отдаётся с `Cache-Control: no-cache`.

## Историческая заморозка таблицы (не текущий прод)

**Веха таблицы мечт:** **app-version 161** в `index.html` (футер кабинета). Это договорённость от 2026-04-18, не версия, которую сейчас отдаёт islanddream.ru.

**Дата фиксации контракта таблицы:** 2026-04-18 (итерации colgroup, § 1.1, колонка «Статус» **8.5em** — три контролла в ряд).

Команда договорилась считать **текущую** ревизию **стабильной** для дальнейшей разработки (с учётом известных проблем **мобильной** вёрстки ЛК в целом — отдельная линия работ, не отменяет фиксацию десктоп-таблицы).

## Где смотреть норму по таблице мечт

- **Смысл и цифры:** [Readme/UI-standards.md](UI-standards.md) — **§ 1.1** (макет колонок).
- **HTML/CSS-снимок для копипаста:** [Readme/stable/dreams_table.html](stable/dreams_table.html) + [Readme/stable/README.md](stable/README.md).

## Для сравнения с продом

Для live-версии используй верхний блок этого файла и [CURRENT_STATE.md](CURRENT_STATE.md). Историческое упоминание `/home/makc/Apps/island` ниже не является production checkout: v601 обслуживается из `/home/makc/Apps/island-reactions-release-21e4cad`. Число **161** относится только к исторической заморозке таблицы.

## Git-тег (по желанию, после `git pull` на `main`)

```bash
git tag -a stable-dreams-table-2026-04 -m "Dreams table contract §1.1, app 161, colgroup + status 8.5em"
git push origin stable-dreams-table-2026-04
```

Ранее: `stable-2026-04-18` — ранняя веха; при необходимости оставляем в истории, **не** перетирая без согласования.

## Содержание вехи (кратко)

- **Таблица «Мои мечты» / «Мечты бадди»:** `colgroup` + фиксированные колонки (№, Шаги, Дедлайн, Цена, Статус), **Мечта** = остаток ширины; **Шаги** — счёт и прогресс фоном ячейки; **Статус** **8.5em** (глаз + пикер + карандаш).
- **Дневник бадди** (отдельная фича): `GET /steps/events` с `user_id` владельца и `viewer_id` (см. [CHANGELOG](CHANGELOG.md)).

См. также [CHANGELOG.md](CHANGELOG.md).
