# Архитектура подсайтов Острова

## Целевая модель (канон)

```
~/Apps/island/                    ← репозиторий island (git)
├── main.py                       ← FastAPI, mount /breakfast/, /landing/, /stat/, /tim/
├── sites/
│   ├── breakfast/                ← islanddream.ru/breakfast/
│   ├── landing/                  ← islanddream.ru/landing/
│   ├── stat/                     ← islanddream.ru/stat/
│   └── tim/                      ← islanddream.ru/tim/ (онбординг Тима)
```

Папка **`sites/`** внутри репозитория = **внутренние подсайты проекта Остров**, не клиентские сайты.

## Три разных «sites» — не путать

| Путь | Назначение |
|------|------------|
| `island/sites/` (в git) | Подсайты Острова: breakfast, landing, stat |
| `/home/makc/Apps/sites/` (прод, legacy) | **Устарело.** Был rsync breakfast |
| `Projects/sites/` (вне git) | Клиентские сайты (proftour78, codex, bk…) |

## Как отдаётся контент

| URL | Каталог в git | Кто отдаёт |
|-----|---------------|------------|
| `/breakfast/` | `sites/breakfast/` | FastAPI `StaticFiles` + volume в Docker |
| `/landing/` | `sites/landing/` | FastAPI `StaticFiles` + volume в Docker |
| `/stat/` | `sites/stat/` | FastAPI `StaticFiles` + volume в Docker |
| `/tim/` | `sites/tim/` | FastAPI `StaticFiles` + volume в Docker |

## Статистика марафона (`/stat/`)

- Снимок марафона: `sites/stat/data/marathon_snapshot.json` — технический артефакт
  `scripts/build_marathon_snapshot.py` (cron ~03:05 MSK), не единственный SSOT.
- Live API `/stat/api/snapshot.json` формируется приложением из PostgreSQL при
  запросе; наличие JSON-файла не доказывает актуальность live-ответа.
- **Сервер (VPS):** `sites/stat/data/server_health.json` — `scripts/build_server_health_snapshot.py` (cron ~08:00 MSK); UI → вкладка **Сервер**
- Прототип по чату: `sites/stat/legacy/` (не SSOT)

## Деплой (актуально)

1. **Forge (песок):** правки в `sites/…` → проверки → commit → push согласованной ветки.
2. **Production:** только постоянный checkout `/home/makc/Apps/island-reactions-release-21e4cad` и `scripts/release_production.sh` (preflight → build → smoke → cleanup). Ветка/commit и media mounts сверяются с [CURRENT_STATE.md](CURRENT_STATE.md).

**Не использовать:** rsync в `/home/makc/Apps/sites/breakfast/`, временные `island-*-release-*` каталоги и прямую сборку Compose — legacy/обход штатного wrapper.

## Bloom (отдельный repo)

Код бота: **`~/Apps/OSTROV/bloom/`** на ноуте (план: `~/Apps/bloom`). Контракты: `Readme/bloom-api.md`, `Readme/bloom-db-shared.md`. **Канон Алана:** только `~/Apps/island`.
