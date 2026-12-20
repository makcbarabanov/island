# Bloom (внутри island)

Актуальный production-снимок на 20.12.2026: v603, commit
`040c2be7292a34c78e9faf30ccd694c91263d555`, постоянный checkout
`/home/makc/Apps/island-reactions-release-21e4cad`. Текущий cron запускает
`evening_pulse.py` из этого checkout в 20:59 UTC (23:59 МСК); пример ниже с
`send_digest.py` сохранён как исторический ручной запуск и не является
актуальным расписанием.

Bloom публикует вечерний пульс социальной сети «Остров» в существующий
Telegram-чат. Код в git; секреты в `bloom/.env` (не коммитить). Учёт выполнения
шагов и марафонная статистика остаются в социальной сети и PostgreSQL, а не в
тексте вечернего сообщения.

В production release-checkout может быть отдельным каталогом. В этом случае
загрузчик сначала проверяет `bloom/.env` текущего checkout, затем использует
существующий секретный файл постоянного checkout
`/home/makc/Apps/island/bloom/.env`. Секреты не копируются в Git и не выводятся
в журналы.

## Файлы

| Файл | Назначение |
|------|------------|
| `send_digest.py` | Сборка сводки из PostgreSQL + отправка |
| `evening_pulse.py` | Ежедневный пост о реальных событиях Острова |
| `.env.example` | Шаблон `TELEGRAM_BOT_TOKEN`, `MARATHON_CHAT_ID` |

Логика снимка: `scripts/build_marathon_snapshot.py`  
Формат текста: `scripts/marathon_digest_format.py`

## Вечерний пульс

`evening_pulse.py` выполняется один раз в 23:59 МСК (20:59 UTC) и выбирает
один наиболее интересный повод из PostgreSQL: публичные исполнения мечт,
помощь, выполненные шаги, новые публичные мечты или новые регистрации.
Закрытые мечты не участвуют. Если источник недоступен, сообщение не
отправляется. При отсутствии событий используется мотивирующий fallback.

Защита от дублей — `logs/bloom_evening_pulse.jsonl` и межпроцессный lock-файл;
повторная отправка за календарную дату пропускается. Каждая отправка
логируется с датой, выбранным шаблоном и агрегированными показателями.

Сухой прогон (ничего не отправляет):

```bash
venv/bin/python3 bloom/evening_pulse.py --dry-run
venv/bin/python3 bloom/evening_pulse.py --date 2026-12-18 --dry-run
```

В production cron-строка вечернего пульса заменяет старые строки
`send_digest.py --type evening/control --send`; старый код марафонных отчётов
сохраняется в git для истории и ручной диагностики, но не запускается ночным
планировщиком.

Вечерний пульс Bloom — отдельная Telegram-механика. Он не создаёт посты в
ленте Острова. Ежедневный пост-отчёт социальной сети запускается независимо
скриптом `scripts/publish_feed_day.py` в своём cron-слоте 23:59:59 МСК.

В журнал защиты от дублей (`logs/bloom_evening_pulse.jsonl`) запись с
`sent=true` создаётся только после подтверждённого ответа Telegram. Ошибка
конфигурации или API не считается успешной отправкой и не блокирует безопасный
повтор за ту же дату.

## Bootstrap на проде

См. [Readme/BLOOM_BOOTSTRAP.md](../Readme/BLOOM_BOOTSTRAP.md).

## Исторический ручной запуск (не production-расписание)

```
10 23 * * * cd /home/makc/Apps/island && /home/makc/Apps/island/venv/bin/python3 bloom/send_digest.py --send >> logs/bloom_digest.log 2>&1
```
