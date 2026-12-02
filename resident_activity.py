"""Дневной учёт активных жителей. Одна строка — одно успешное действие.

Прошлые сутки не заполняются. День до full_from не равен нулю: данных нет.
Сдача отчёта в этот учёт не входит.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")
ACTIVITY_USER_ID = 1
ACTIVITY_DREAM_ID = 174
KINDS = (
    "dream_created",
    "step_created",
    "step_done",
    "step_waived",
    "measure_changed",
    "reaction",
)


def moscow_now(moment=None) -> datetime:
    moment = moment or datetime.now(MSK)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=MSK)
    return moment.astimezone(MSK)


def full_from_for(moment: datetime):
    """Первые полные сутки — следующий московский день после включения."""
    return moscow_now(moment).date() + timedelta(days=1)


def residents_nominative(count: int) -> str:
    number = abs(int(count))
    mod10 = number % 10
    mod100 = number % 100
    if mod10 == 1 and mod100 != 11:
        return "житель"
    if mod10 in (2, 3, 4) and mod100 not in (12, 13, 14):
        return "жителя"
    return "жителей"


def step_mark_kind(was_completed, was_waived, completed, waived):
    """Новая явная отметка. Повтор и снятие галочки сюда не входят."""
    if waived is True and not bool(was_waived):
        return "step_waived"
    if completed is True and waived is not True and not bool(was_completed):
        return "step_done"
    return None


def series_done_kind(unfinished_count, completed):
    if completed is True and int(unfinished_count or 0) > 0:
        return "step_done"
    return None


def reaction_kind(viewer_id, author_id, post_type, inserted) -> str | None:
    if not inserted or post_type not in {"day", "achievement"}:
        return None
    if author_id is None or int(author_id) == int(viewer_id):
        return None
    return "reaction"


def can_publish_activity(today, full_from) -> bool:
    """Два уже завершённых полных дня: full_from и следующий, оба раньше сегодня."""
    if full_from is None:
        return False
    return today >= full_from + timedelta(days=2)


def activity_sentence(current: int, previous: int) -> dict:
    delta = int(current) - int(previous)
    sign = f"+{delta}" if delta > 0 else str(delta)
    return {
        "current": int(current),
        "previous": int(previous),
        "delta": delta,
        "sign": sign,
        "word": residents_nominative(current),
    }


def _value(row, key, index=0):
    if row is None:
        return None
    if isinstance(row, dict):
        return row[key]
    return row[index]


def ensure_resident_activity(cur, moment=None) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS resident_activity (
            id BIGSERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN (
                'dream_created', 'step_created', 'step_done', 'step_waived',
                'measure_changed', 'reaction'
            )),
            activity_date DATE NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    cur.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_resident_activity_day_user
            ON resident_activity (activity_date, user_id)
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS resident_activity_epoch (
            id SMALLINT PRIMARY KEY CHECK (id = 1),
            recording_from TIMESTAMPTZ NOT NULL,
            full_from DATE NOT NULL
        )
        """
    )
    now = moscow_now(moment)
    cur.execute(
        """
        INSERT INTO resident_activity_epoch (id, recording_from, full_from)
        VALUES (1, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (now, full_from_for(now)),
    )


def note_resident_activity(cur, user_id: int, kind: str, moment=None) -> None:
    if kind not in KINDS:
        raise ValueError(kind)
    ensure_resident_activity(cur, moment)
    cur.execute(
        """
        INSERT INTO resident_activity (user_id, kind, activity_date)
        VALUES (%s, %s, %s)
        """,
        (int(user_id), kind, moscow_now(moment).date()),
    )


def read_full_from(cur):
    ensure_resident_activity(cur)
    cur.execute("SELECT full_from FROM resident_activity_epoch WHERE id = 1")
    return _value(cur.fetchone(), "full_from")


def count_active_residents(cur, day, full_from):
    """None — суток ещё не было в учёте. 0 — полные сутки без действий."""
    if full_from is None or day < full_from:
        return None
    cur.execute(
        """
        SELECT COUNT(DISTINCT a.user_id) AS n
        FROM resident_activity a
        JOIN users u ON u.id = a.user_id
        WHERE a.activity_date = %s
          AND COALESCE(u.exclude_from_stat, false) = false
        """,
        (day,),
    )
    return int(_value(cur.fetchone(), "n") or 0)


def with_island_activity(cur, user_id: int, groups: list, day) -> list:
    """Снимок для новой публикации Макса. Чужие посты и старые строки не трогает."""
    if int(user_id) != ACTIVITY_USER_ID:
        return groups
    full_from = read_full_from(cur)
    if not can_publish_activity(day, full_from):
        return groups
    current = count_active_residents(cur, day, full_from)
    previous = count_active_residents(cur, day - timedelta(days=1), full_from)
    if current is None or previous is None:
        return groups
    line = activity_sentence(current, previous)
    changed = False
    out = []
    for dream in groups:
        if int(dream.get("id") or 0) == ACTIVITY_DREAM_ID:
            copied = dict(dream)
            copied["island_activity"] = line
            out.append(copied)
            changed = True
        else:
            out.append(dream)
    return out if changed else groups
