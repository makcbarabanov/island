#!/usr/bin/env python3
"""Вечерний пульс Острова.

Один короткий пост в существующий Telegram-чат в 23:59 МСК. Все числа
получаются read-only запросами к PostgreSQL; при недоступном источнике число
не выдумывается и такой повод не выбирается.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
BLOOM_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(BLOOM_DIR))

from build_marathon_snapshot import _connect  # noqa: E402
from send_digest import _load_bloom_env  # noqa: E402
from telegram_client import send_telegram_message  # noqa: E402

TZ = ZoneInfo(os.getenv("MARATHON_SNAPSHOT_TZ", "Europe/Moscow"))
LOG_PATH = ROOT / "logs" / "bloom_evening_pulse.jsonl"
LOCK_PATH = ROOT / "logs" / "bloom_evening_pulse.lock"
SITE_URL = "https://islanddream.ru"
INSTALL_REMINDERS = (
    "Если Остров ещё не на главном экране, его можно установить как приложение 📱",
    "Небольшой лайфхак: добавь Остров на главный экран — так он всегда рядом 🏝️",
    "Остров удобно установить на телефон, чтобы возвращаться к мечтам одним нажатием 📱",
    "Для тех, кто хочет быть ближе: установи Остров как приложение ❤️",
)


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, TZ)
    return start, start + timedelta(days=1)


def _has_column(cur, table: str, column: str) -> bool:
    cur.execute(
        """SELECT 1 FROM information_schema.columns
           WHERE table_schema='public' AND table_name=%s AND column_name=%s
           LIMIT 1""",
        (table, column),
    )
    return cur.fetchone() is not None


def _has_table(cur, table: str) -> bool:
    cur.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=%s LIMIT 1",
        (table,),
    )
    return cur.fetchone() is not None


def _count(cur, sql: str, params: tuple) -> int:
    cur.execute(sql, params)
    row = cur.fetchone()
    return int(row[0] or 0) if row else 0


def _public_dream_predicate(cur, alias: str = "d") -> str:
    parts = [f"COALESCE({alias}.is_public, true) IS TRUE"]
    if _has_column(cur, "dreams", "deleted_at"):
        parts.append(f"{alias}.deleted_at IS NULL")
    if _has_column(cur, "dreams", "deleted"):
        parts.append(f"COALESCE({alias}.deleted, false) = false")
    if _has_column(cur, "dreams", "archived"):
        parts.append(f"COALESCE({alias}.archived, false) = false")
    return " AND ".join(parts)


def collect_metrics(cur, target_date: date) -> dict:
    """Read-only daily metrics. ``None`` means the source is unavailable."""
    start, end = _day_bounds(target_date)
    total_residents = _count(cur, "SELECT COUNT(*) FROM users", ())
    metrics: dict[str, int | str | None] = {
        "total_residents": total_residents,
        "new_residents": None,
        "new_public_dreams": None,
        "completed_steps": 0,
        "fulfilled_public_dreams": 0,
        "help_actions": 0,
        "record": None,
    }

    if _has_column(cur, "users", "created_at"):
        metrics["new_residents"] = _count(
            cur,
            "SELECT COUNT(*) FROM users WHERE created_at >= %s AND created_at < %s",
            (start, end),
        )
    if _has_column(cur, "dreams", "created_at"):
        metrics["new_public_dreams"] = _count(
            cur,
            f"SELECT COUNT(*) FROM dreams d WHERE d.created_at >= %s AND d.created_at < %s AND {_public_dream_predicate(cur)}",
            (start, end),
        )

    if _has_table(cur, "dreams_steps_events") and _has_column(cur, "dreams_steps_events", "created_at"):
        metrics["completed_steps"] = _count(
            cur,
            """SELECT COUNT(DISTINCT step_id) FROM dreams_steps_events
               WHERE event_type IN ('completed', 'series_completed')
                 AND created_at >= %s AND created_at < %s""",
            (start, end),
        )

    if _has_column(cur, "dreams_log", "confirmed_at"):
        metrics["fulfilled_public_dreams"] = _count(
            cur,
            f"""SELECT COUNT(DISTINCT l.dream_id) FROM dreams_log l
                JOIN dreams d ON d.id=l.dream_id
                WHERE l.confirmed_at >= %s AND l.confirmed_at < %s
                  AND (l.source = 'owner_confirmed' OR
                       (l.source = 'legacy' AND l.fulfilled_by_user_id = d.user_id))""",
            (start, end),
        )
        if _has_table(cur, "dream_fulfillment_helpers"):
            metrics["help_actions"] = _count(
                cur,
                f"""SELECT COUNT(*) FROM dream_fulfillment_helpers h
                    JOIN dreams_log l ON l.id=h.fulfillment_id
                    JOIN dreams d ON d.id=l.dream_id
                    WHERE l.confirmed_at >= %s AND l.confirmed_at < %s
                      AND {_public_dream_predicate(cur)}""",
                (start, end),
            )
    elif _has_column(cur, "dreams_log", "date"):
        metrics["fulfilled_public_dreams"] = _count(
            cur,
            f"""SELECT COUNT(DISTINCT l.dream_id) FROM dreams_log l
                JOIN dreams d ON d.id=l.dream_id
                WHERE l.date = %s
                  AND (l.source = 'owner_confirmed' OR
                       (l.source = 'legacy' AND l.fulfilled_by_user_id = d.user_id))""",
            (target_date,),
        )

    # Рекорд сообщества — только доказуемый новый максимум по той же метрике.
    if metrics["completed_steps"] and _has_table(cur, "dreams_steps_events"):
        cur.execute(
            """SELECT DATE(created_at AT TIME ZONE 'Europe/Moscow') AS day,
                      COUNT(DISTINCT step_id) AS n
               FROM dreams_steps_events
               WHERE event_type IN ('completed', 'series_completed')
               GROUP BY 1 ORDER BY 1"""
        )
        history = {row[0]: int(row[1] or 0) for row in cur.fetchall()}
        previous_max = max((n for day, n in history.items() if day != target_date), default=0)
        if int(metrics["completed_steps"]) > previous_max:
            metrics["record"] = "completed_steps"
    return metrics


def _plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


TEMPLATES = {
    "residents": [
        "Кажется, нам скоро понадобится расширять береговую линию! 🏝️\n\nСегодня к нам присоединились {n} {word}. Теперь нас {total}!\n\nДобро пожаловать на Остров!",
        "На Острове прибыло новое пополнение 🌴\n\nСегодня нас стало больше на {n} {word}. Всего жителей — {total}.\n\nЗагляни познакомиться!",
        "Чайки передают: Остров растёт! 🐚\n\nСегодня зарегистрировались ещё {n} {word}. Нас уже {total}.\n\nРады каждому жителю!",
        "Новый день — новые островитяне ❤️\n\nК нам присоединились {n} {word}. Вместе нас уже {total}!",
        "Похоже, карта Острова снова стала теснее 😄\n\nСегодня +{n} {word}, всего жителей {total}.\n\nДобро пожаловать!",
        "У Острова сегодня праздник знакомства 🎉\n\nМы встретили {n} {word}. Теперь нас {total}.\n\nПора сказать «привет»!",
        "Ещё {n} {word} нашли дорогу на Остров 🏝️\n\nОбщий счёт жителей — {total}. Здесь рады каждому шагу.",
        "Сегодняшняя хорошая новость: нас больше!\n\nК Острову присоединились {n} {word}; всего жителей {total}.\n\nЗагляни в ленту!",
        "Остров пополняется добрыми людьми ✨\n\nСегодня +{n} {word}. Нас уже {total}.\n\nДо встречи в соцсети!",
        "Кто-то сегодня впервые ступил на берег Острова 🌊\n\nНовых жителей: {n} {word}. Всего нас {total}!",
    ],
    "dreams": [
        "Осторожно, мечты размножаются! 😂\n\nСегодня на Острове появилось {n} {word}. Возможно, одну из них можешь помочь осуществить именно ты.\n\nЗагляни на Остров ❤️",
        "Сегодня у Острова {n} новых {word} ✨\n\nБольшие перемены часто начинаются с одной записи.\n\nЗагляни в ленту!",
        "Мечтам стало просторнее в нашей общей гавани 🏝️\n\nЖители добавили {n} {word}. Может, среди них есть та, которой нужен именно ты?",
        "Новые желания уже ждут своего маленького чуда 💫\n\nЗа день появилось {n} {word}.\n\nЗагляни поддержать жителей!",
        "Остров сегодня подслушал {n} новых {word} 👂\n\nУ каждой мечты есть первый шаг и шанс на поддержку.",
        "Мечта появляется — надежда становится заметнее ❤️\n\nСегодня жители добавили {n} {word}.\n\nБудь рядом!",
        "В нашей ленте стало на {n} {word} больше 🌱\n\nИногда помощь начинается с простого «я рядом».",
        "Сегодняшний улов — {n} новых {word} 🐠\n\nЗагляни на Остров и выбери одну, которой хочется помочь.",
        "Кто-то решился поделиться мечтой ✨\n\nСегодня таких историй {n} {word}. Спасибо за доверие!",
        "Остров снова полон планов и надежд 🗺️\n\nЗа день добавлено {n} {word}.\n\nА какой шаг сделал ты?",
    ],
    "steps": [
        "Пока ты листаешь ленту, кто-то меняет свою жизнь.\n\nСегодня жители Острова сделали {n} {word} навстречу своим мечтам.\n\nА как прошёл твой день?",
        "Маленькие шаги сегодня звучат громче больших обещаний 👣\n\nЖители сделали {n} {word}.\n\nПрисоединишься завтра?",
        "Остров сегодня был особенно деятельным 🌿\n\nЗа день зафиксировано {n} {word}. Каждый из них важен.",
        "У меня нет рук, иначе я бы аплодировал! 👏\n\nСегодня жители сделали {n} {word} к своим мечтам.",
        "{n} {word} — это {n} поводов гордиться собой 💚\n\nПусть завтра будет ещё один.",
        "Движение замечено! 🛰️\n\nСегодня на Острове сделано {n} {word}.\n\nНе обязательно быстро — важно вперёд.",
        "Кто-то сегодня не ждал идеального момента 👣\n\nЖители сделали {n} {word}.\n\nТвой следующий шаг тоже найдётся.",
        "Остров считает не километры, а смелость ❤️\n\nСегодня её проявили {n} {word}.",
        "День сложился из {n} маленьких побед ✨\n\nИ каждая приблизила чью-то мечту.",
        "Сегодняшний маршрут Острова: {n} {word} навстречу мечтам.\n\nСпасибо всем, кто идёт!",
    ],
    "record": [
        "Сегодня Остров поставил новый рекорд активности! 🏆\n\nЗа день жители сделали {n} {word}. Вот это темп!",
        "Рекорд замечен и занесён в историю Острова ✨\n\nСегодня — {n} {word}. Спасибо всем, кто двигался вперёд.",
        "Чайки кричат: «Больше, чем вчера!» 🐚\n\nНовый рекорд — {n} {word} за день.",
        "Остров сегодня не просто двигался — он ускорился 🚀\n\nНовый максимум: {n} {word}.",
        "У нас новый повод для гордости 💚\n\nЖители установили рекорд: {n} {word} за день.",
        "История Острова пополнилась новым рекордом 🏝️\n\nСегодня сделано {n} {word}.",
        "Сегодняшний день вошёл в книгу островных достижений 📖\n\nНовый рекорд — {n} {word}.",
        "Аплодисменты всем причастным! 👏\n\nОстров установил новый рекорд активности: {n} {word}.",
        "Когда вместе — получается больше ✨\n\nСегодня жители поставили рекорд в {n} {word}.",
        "Островная планка поднята!\n\nНовый рекорд дня — {n} {word} навстречу мечтам.",
    ],
    "fulfillment": [
        "У меня нет рук, иначе я бы сейчас аплодировал! 👏\n\nСегодня на Острове сбылась ещё одна мечта. Спасибо тем, кто делает мир добрее.",
        "Сегодня случилось маленькое большое чудо ✨\n\nЕщё одна публичная мечта сбылась. Остров гордится вами!",
        "Мечта получила статус «сбылась» — вот это новости! 🎉\n\nСпасибо всем, кто был рядом на этом пути.",
        "Кажется, сегодня Остров поймал волну счастья 🏝️\n\nПубличная мечта исполнилась. Пусть это вдохновит следующую.",
        "Вот ради таких историй мы здесь ❤️\n\nСегодня одна публичная мечта стала реальностью.",
        "Финиш одного пути — старт нового вдохновения 🌱\n\nНа Острове исполнилась публичная мечта.",
        "Чайки передают хорошие новости: мечта сбылась! 🐚\n\nСпасибо каждому, кто помогал и поддерживал.",
        "Сегодня у Острова повод улыбнуться 😊\n\nЕщё одна публичная мечта исполнена.",
        "Мечты не исполняются сами — но вместе это получается чаще 💚\n\nСегодня мы увидели ещё одно подтверждение.",
        "Записываем в историю Острова: сегодня сбылась публичная мечта ✨",
    ],
    "help": [
        "Островитяне снова доказали: помощь — это действие 🤝\n\nСегодня зафиксировано {n} {word}. Спасибо, что вы рядом!",
        "Добрые руки работают даже через экран ❤️\n\nСегодня жители помогли {n} {word}.",
        "Сегодня на Острове было {n} {word} поддержки 🤝\n\nПусть цепочка добра продолжается!",
        "Помощь замечена и записана в историю Острова ✨\n\nЗа день — {n} {word}.",
        "Кто-то попросил, кто-то откликнулся — так и работает Остров 🏝️\n\nСегодня {n} {word}.",
        "У доброты сегодня хороший счётчик: {n} {word} ❤️",
        "Остров стал теплее на {n} {word} поддержки.\n\nСпасибо каждому помощнику!",
        "Поддержка — это не кнопка, а поступок 👣\n\nСегодня таких поступков {n}.",
        "Сегодня жители помогали мечтам не оставаться в одиночестве 🤝\n\nЗафиксировано {n} {word}.",
        "Ещё {n} {word} — и у чьей-то мечты стало больше шансов ✨",
    ],
    "fallback": [
        "Сегодня Остров немного притих. Даже чайки заскучали 😁\n\nМожет, завтра сделаем хотя бы один маленький шаг к большой мечте?",
        "Тихий вечер — хорошее время придумать завтрашний шаг 🌙\n\nЗагляни на Остров, когда будешь готов.",
        "Остров шепчет: большие истории начинаются с малого.\n\nДо встречи в ленте ❤️",
        "Сегодня без громких новостей, зато с местом для твоей истории 🏝️",
        "Пауза тоже часть пути. Завтра снова встретимся на Острове ✨",
        "Даже если день был тихим, мечты никуда не делись.\n\nДо завтра, островитянин!",
        "Чайки советуют: загляни на Остров завтра и выбери один добрый шаг 🐚",
        "Остров бережно хранит место для новых историй.\n\nУвидимся в ленте!",
        "Тихий вечер — не пустой вечер. Иногда идеи просто набирают высоту 🌌",
        "До завтра! Пусть следующий день принесёт хотя бы один повод улыбнуться ❤️",
    ],
}


def _word(n: int, forms: tuple[str, str, str]) -> str:
    return _plural(n, *forms)


def _choose(metrics: dict, last_key: str | None, target_date: date) -> tuple[str, str]:
    candidates: list[tuple[str, dict]] = []
    if metrics.get("record"):
        candidates.append(("record", {"n": metrics["completed_steps"], "word": _word(int(metrics["completed_steps"]), ("шаг", "шага", "шагов"))}))
    if metrics.get("fulfilled_public_dreams", 0):
        candidates.append(("fulfillment", {}))
    if metrics.get("help_actions", 0):
        n = int(metrics["help_actions"])
        candidates.append(("help", {"n": n, "word": _word(n, ("случай помощи", "случая помощи", "случаев помощи"))}))
    if metrics.get("completed_steps", 0):
        n = int(metrics["completed_steps"])
        candidates.append(("steps", {"n": n, "word": _word(n, ("шаг", "шага", "шагов"))}))
    if metrics.get("new_public_dreams") is not None and metrics["new_public_dreams"]:
        n = int(metrics["new_public_dreams"])
        candidates.append(("dreams", {"n": n, "word": _word(n, ("новая мечта", "новые мечты", "новых мечтаний"))}))
    if metrics.get("new_residents") is not None and metrics["new_residents"]:
        n = int(metrics["new_residents"])
        candidates.append(("residents", {"n": n, "word": _word(n, ("житель", "жителя", "жителей")), "total": metrics["total_residents"]}))
    if not candidates:
        candidates = [("fallback", {})]

    key, values = candidates[0]
    variants = TEMPLATES[key]
    start = target_date.toordinal() % len(variants)
    for offset in range(len(variants)):
        index = (start + offset) % len(variants)
        candidate_key = f"{key}:{index}"
        if candidate_key != last_key or len(variants) == 1:
            text = variants[index].format(**values) + f"\n\n{SITE_URL}"
            if target_date.toordinal() % 7 == 0:
                text += "\n\n" + INSTALL_REMINDERS[target_date.toordinal() % len(INSTALL_REMINDERS)]
            return candidate_key, text
    text = variants[start].format(**values) + f"\n\n{SITE_URL}"
    if target_date.toordinal() % 7 == 0:
        text += "\n\n" + INSTALL_REMINDERS[target_date.toordinal() % len(INSTALL_REMINDERS)]
    return f"{key}:{start}", text


def _last_sent() -> dict | None:
    if not LOG_PATH.exists():
        return None
    last = None
    for line in LOG_PATH.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("sent"):
            last = row
    return last


def _log(row: dict) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_message(cur, target_date: date) -> tuple[str, dict, str]:
    metrics = collect_metrics(cur, target_date)
    previous = _last_sent() or {}
    key, text = _choose(metrics, previous.get("template_key"), target_date)
    return text, metrics, key


def target_date_for_run(now: datetime | None = None) -> date:
    local = (now or datetime.now(TZ)).astimezone(TZ)
    return local.date()


def main() -> int:
    _load_bloom_env()
    parser = argparse.ArgumentParser(description="Bloom: вечерний пульс Острова")
    parser.add_argument("--date", help="Дата для dry-run YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    target = date.fromisoformat(args.date) if args.date else target_date_for_run()
    if args.send and args.date and os.getenv("BLOOM_ALLOW_HISTORICAL_SEND") != "1":
        print("Отправка исторической даты запрещена; используйте --dry-run", file=sys.stderr)
        return 2
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sent_today = _last_sent()
        if args.send and sent_today and sent_today.get("target_date") == target.isoformat():
            print("SKIP: вечерний пульс за дату уже отправлен")
            return 0
        try:
            conn = _connect()
            try:
                with conn.cursor() as cur:
                    text, metrics, template_key = build_message(cur, target)
            finally:
                conn.close()
        except Exception as exc:
            print(f"Данные Острова недоступны: {type(exc).__name__}", file=sys.stderr)
            return 4
        print(text)
        print(json.dumps({"target_date": target.isoformat(), "metrics": metrics, "template_key": template_key}, ensure_ascii=False))
        if not args.send:
            return 0
        token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
        chat_id = (os.getenv("MARATHON_CHAT_ID") or "").strip()
        if not token or not chat_id:
            print("TELEGRAM_BOT_TOKEN/MARATHON_CHAT_ID не настроены", file=sys.stderr)
            return 2
        try:
            result = send_telegram_message(token, chat_id, text)
        except Exception as exc:
            # Never print the transport command: it may contain the bot token.
            print(f"Telegram error: {type(exc).__name__}", file=sys.stderr)
            return 3
        if not result.get("ok"):
            print(f"Telegram error: {result}", file=sys.stderr)
            return 3
        _log({"logged_at": datetime.now(TZ).isoformat(timespec="seconds"), "sent": True, "target_date": target.isoformat(), "template_key": template_key, "metrics": metrics})
        print("OK: вечерний пульс отправлен")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
