# Архитектурные решения (ADR)

Краткая фиксация решений из обсуждения Bloom / марафон (полный лог: `chat/Bloom.txt`).

Решения ленты здесь не дублируются. Они собраны в [feed_spec.md](feed_spec.md).

## 2026-07-02 — Фаза 0: выравнивание инфраструктуры

| ID | Решение |
|----|---------|
| D-001 | **SSOT отчётов марафона** — ЛК (`dreams_steps`, 📋/✈️, `buddy_step_daily_reports`), не парсинг Telegram-чата |
| D-002 | **Активный участник v1** — есть шаги с `deadline = сегодня` (Europe/Moscow) |
| D-003 | **Stat** — `sites/stat/` в git, URL `/stat/`, снимок `data/marathon_snapshot.json`, cron `scripts/build_marathon_snapshot.py` |
| D-004 | **Bloom** — каталог `island/bloom/` в том же git (MVP digest); runtime на **188.225.44.48**; bootstrap — [BLOOM_BOOTSTRAP.md](BLOOM_BOOTSTRAP.md). *(ранее: отдельный repo `~/Apps/bloom` — отложено)* |
| D-005 | **Git** — канон `makcbarabanov/island` (бывший `studing`); архив `island_archive` |
| D-006 | **Локальный путь** — `~/Apps/island` (не `OSTROV/web-app`, без symlink) |
| D-007 | **Контракт** — `Readme/bloom-api.md`, `Readme/bloom-db-shared.md`; `island-bridge-contract` → архив |
| D-008 | **Поздний отчёт** — в digest Bloom одна строка «зачислен после дедлайна», без флуда в чат |

## 2026-09-01 — Bloom MVP

| ID | Решение |
|----|---------|
| D-010 | **Bloom bootstrap** — Продагент на проде: `git pull`, `bloom/.env`, cron `send_digest.py`, dry-run/apply сидера; код только из git |
| D-011 | **Счётчик целевых серий** — `X/N` = выполнено/цель из `completed`; календарный `N/M` при `series_total ≤ 31` |

## 2026-07-06 — Мониторинг VPS в /stat/

| ID | Решение |
|----|---------|
| D-009 | **Server health** — `sites/stat/data/server_health.json`, генератор `scripts/build_server_health_snapshot.py` (cron на VPS ~08:00 MSK); UI вкладка «Сервер»; история 60 дней; Telegram-алерты — отдельно |

## Шаблон новой записи

```
## YYYY-MM-DD — Краткий заголовок
| ID | Решение |
|----|---------|
| D-NNN | Текст |
```
## Словарь поддержки Острова — решение Штаба от 03.12.2026

[Канонический словарь](../support_phrases.py) содержит 15 утверждённых фраз для трёх личных реакций. Остров выбирает одну фразу и сохраняет её в записи реакции. Фраза выражает смысл реакции и не оформляется как цитата жителя. Изменение набора согласует Штаб. Другие механизмы поддержки могут переиспользовать тот же словарь после отдельного решения.
