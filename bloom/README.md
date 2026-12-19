# Bloom (внутри island)

Bloom публикует вечерний пульс социальной сети «Остров» в существующий
Telegram-чат. Код в git; секреты в `bloom/.env` (не коммитить). Учёт выполнения
шагов и марафонная статистика остаются в социальной сети и PostgreSQL, а не в
тексте вечернего сообщения.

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

## Bootstrap на проде

См. [Readme/BLOOM_BOOTSTRAP.md](../Readme/BLOOM_BOOTSTRAP.md).

## Cron (пример, 23:10 MSK)

```
10 23 * * * cd /home/makc/Apps/island && /home/makc/Apps/island/venv/bin/python3 bloom/send_digest.py --send >> logs/bloom_digest.log 2>&1
```
