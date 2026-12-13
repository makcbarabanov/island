"""Публичный профиль жителя: только открытые данные и согласованные счётчики."""

from datetime import date, datetime
import re

from fulfillment_core import CONFIRMED_HELP

MONTHS_GENITIVE = (
    "",
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

NEWCOMER_MESSAGE = (
    "Наш новый житель только осваивается на Острове, размышляет о своих мечтах "
    "и выбирает, какую исполнить первой"
)

PUBLIC_DREAM = """
    d.deleted_at IS NULL
    AND d.is_public IS TRUE
    AND COALESCE(d.archived, false) = false
    AND d.rule_code IS DISTINCT FROM 'diary_journal'
"""

# Служебная мечта библиотеки остаётся доступной библиотечным API,
# но не является обычной мечтой в публичном профиле.
PROFILE_DREAM = PUBLIC_DREAM + """
    AND NOT (
        d.rule_code = 'books_reading'
        AND COALESCE(d.settings, '{}'::jsonb) @> '{"library_mode": true}'::jsonb
    )
"""

CONFIRMED_FULFILLMENT = """
    (l.source = 'owner_confirmed' OR (l.source = 'legacy' AND l.fulfilled_by_user_id = d.user_id))
"""


def month_year_label(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    if not isinstance(value, date):
        return None
    return f"{MONTHS_GENITIVE[value.month]} {value.year} г."


def plural(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many


def help_heading(people, dreams, gender=None):
    people_word = plural(people, "человеку", "людям", "людям")
    dream_word = plural(dreams, "мечту", "мечты", "мечт")
    g = (gender or "").strip().lower()
    if g == "f":
        verb = "Помогла"
    elif g == "m":
        verb = "Помог"
    else:
        verb = "Помог/Помогла"
    return f"{verb} {people} {people_word} исполнить {dreams} {dream_word}"


def books_heading(count, gender=None):
    g = (gender or "").strip().lower()
    if g == "f":
        verb = "Прочитала"
    elif g == "m":
        verb = "Прочитал"
    else:
        verb = "Прочитал/Прочитала"
    return f"{verb} {count} {plural(count, 'книгу', 'книги', 'книг')}"


def resident_status_payload(cur, user_id):
    """Отображаемый статус жителя из БД. Без колонки — «Житель Острова»."""
    default = {"code": "island_resident", "title": "Житель Острова"}
    try:
        cur.execute(
            """
            SELECT u.resident_status_code AS code,
                   coalesce(s.title, 'Житель Острова') AS title
            FROM users u
            LEFT JOIN resident_status_codes s ON s.code = u.resident_status_code
            WHERE u.id = %s
            """,
            (user_id,),
        )
    except Exception as exc:
        # 42703 = undefined column; 42P01 = undefined table (до миграции статусов)
        if getattr(exc, "pgcode", None) not in ("42703", "42P01"):
            raise
        cur.connection.rollback()
        return default
    row = cur.fetchone()
    if not row:
        return default
    code = (row["code"] if isinstance(row, dict) else row[0]) or "island_resident"
    title = (row["title"] if isinstance(row, dict) else row[1]) or "Житель Острова"
    return {"code": code, "title": title}


def books_visible(cur, user_id):
    try:
        cur.execute("SELECT profile_books_visible FROM users WHERE id = %s", (user_id,))
    except Exception as exc:
        if getattr(exc, "pgcode", None) != "42703":
            raise
        cur.connection.rollback()
        return True
    row = cur.fetchone()
    if row is None:
        return True
    value = row["profile_books_visible"] if isinstance(row, dict) else row[0]
    return value is not False


def _photo(dream_id, image_url):
    if image_url:
        return f"/dreams/{int(dream_id)}/photo?view=feed"
    return None


def _progress_percent(row):
    """Процент для шкалы в профиле: мера мечты или шаги. Без выдуманных значений."""
    try:
        if row.get("measure_enabled"):
            initial = float(row.get("measure_initial") or 0)
            current = float(row.get("measure_current") or 0)
            target = float(row.get("measure_target") or 0)
            span = target - initial
            if span == 0:
                return 100 if current == target else 0
            pct = 100.0 * (current - initial) / span
            if span < 0:
                pct = 100.0 * (initial - current) / (initial - target)
            return int(max(0, min(100, round(pct))))
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    try:
        total = int(row.get("steps_total") or 0)
        done = int(row.get("steps_done") or 0)
        if total > 0:
            return int(max(0, min(100, round(100.0 * done / total))))
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return None


def current_dreams(cur, user_id):
    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url,
               d.measure_enabled, d.measure_initial, d.measure_current, d.measure_target,
               (
                 SELECT count(*) FROM dreams_steps st
                 WHERE st.dream_id = d.id AND COALESCE(st.deleted, false) = false
               ) AS steps_total,
               (
                 SELECT count(*) FROM dreams_steps st
                 WHERE st.dream_id = d.id AND COALESCE(st.deleted, false) = false
                   AND COALESCE(st.completed, false) = true
               ) AS steps_done
        FROM dreams d
        JOIN dreams_statuses s ON s.id = d.status_id
        WHERE d.user_id = %s AND {PROFILE_DREAM} AND s.code = 'in_progress'
        ORDER BY d.id DESC
        """,
        (user_id,),
    )
    items = []
    for row in cur.fetchall():
        item = {
            "id": row["id"],
            "title": row["title"] or "Мечта",
            "photo_url": _photo(row["id"], row["image_url"]),
        }
        pct = _progress_percent(row)
        if pct is not None:
            item["progress_percent"] = pct
        items.append(item)
    return items


def fulfilled_dreams(cur, user_id):
    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, count(*) AS times,
               max(COALESCE(l.confirmed_at, l.date::timestamp)) AS last_at
        FROM dreams d
        JOIN dreams_log l ON l.dream_id = d.id
        WHERE d.user_id = %s AND {PROFILE_DREAM} AND {CONFIRMED_FULFILLMENT}
        GROUP BY d.id, d.dream, d.image_url
        ORDER BY last_at DESC NULLS LAST, d.id DESC
        """,
        (user_id,),
    )
    items = []
    for row in cur.fetchall():
        times = int(row["times"] or 0)
        items.append({
            "id": row["id"],
            "title": row["title"] or "Мечта",
            "photo_url": _photo(row["id"], row["image_url"]),
            "times": times,
        })
    return items


def helped_dreams(cur, user_id):
    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, d.user_id AS owner_id,
               u.name AS owner_name, u.surname AS owner_surname, count(*) AS times
        FROM dream_fulfillment_helpers h
        JOIN dreams_log l ON l.id = h.fulfillment_id
        JOIN dreams d ON d.id = l.dream_id
        JOIN users u ON u.id = d.user_id
        WHERE h.user_id = %s AND {CONFIRMED_HELP} AND {PROFILE_DREAM}
        GROUP BY d.id, u.id
        ORDER BY d.id DESC
        """,
        (user_id,),
    )
    items = [
        {
            "id": row["id"],
            "title": row["title"] or "Мечта",
            "photo_url": _photo(row["id"], row["image_url"]),
            "owner_id": row["owner_id"],
            "owner_name": " ".join(filter(None, (row["owner_name"], row["owner_surname"]))) or "Житель Острова",
            "times": int(row["times"]),
        }
        for row in cur.fetchall()
    ]
    return items, len({row["owner_id"] for row in items}), len(items)


def finished_books(cur, user_id):
    cur.execute(
        """
        SELECT b.author, b.title
        FROM dream_books b
        JOIN dreams d ON d.id = b.dream_id
        WHERE d.user_id = %s AND d.deleted_at IS NULL AND b.status = 'finished'
        ORDER BY b.finished_at DESC NULLS LAST, b.id DESC
        """,
        (user_id,),
    )
    return [{"author": row["author"] or "", "title": row["title"] or ""} for row in cur.fetchall()]


def _filled(value):
    return bool(str(value or "").strip())


def _public_contact_url(channel, value):
    """Return a safe action URL without exposing the stored contact value."""
    raw = str(value or "").strip()
    if not raw:
        return None
    if channel == "phone":
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) == 10:
            digits = "7" + digits
        elif len(digits) == 11 and digits.startswith("8"):
            digits = "7" + digits[1:]
        return "tel:+" + digits if 7 <= len(digits) <= 15 else None
    if channel == "email":
        return "mailto:" + raw
    if raw.startswith(("https://", "http://")):
        return raw
    if channel == "telegram":
        return "https://t.me/" + raw.lstrip("@/")
    if channel == "max":
        return "https://max.ru/" + raw.lstrip("@/")
    if channel == "vk":
        # Values entered as vk.com/name (without a scheme) already contain
        # the host. Do not prepend vk.com a second time.
        hostless = re.sub(r"^https?://", "", raw, flags=re.I)
        if re.match(r"^(?:m\.)?(?:vk\.com|vk\.ru)/", hostless, flags=re.I):
            return "https://" + hostless
        return "https://vk.com/" + raw.lstrip("@/")
    if channel == "whatsapp":
        digits = "".join(ch for ch in raw if ch.isdigit())
        if len(digits) == 10:
            digits = "7" + digits
        elif len(digits) == 11 and digits.startswith("8"):
            digits = "7" + digits[1:]
        return "https://wa.me/" + digits if digits else None
    return None


def phone_visible_for_residents(cur, user_id):
    """Телефон виден другим жителям только при явном разрешении. Нет колонки — скрыт."""
    try:
        cur.execute(
            "SELECT phone_visible FROM users WHERE id = %s",
            (user_id,),
        )
    except Exception as exc:
        if getattr(exc, "pgcode", None) != "42703":
            raise
        cur.connection.rollback()
        return False
    row = cur.fetchone()
    if not row:
        return False
    value = row.get("phone_visible") if isinstance(row, dict) else row[0]
    return value is True


def public_contact_channels(cur, user_id):
    """Каналы с заполненным значением. Сами контакты в профиль не отдаём."""
    channels = []
    try:
        cur.execute(
            """
            SELECT telegram, vk, contact_max, contact_whatsapp, email, phone, phone_visible
            FROM users WHERE id = %s
            """,
            (user_id,),
        )
    except Exception as exc:
        if getattr(exc, "pgcode", None) != "42703":
            raise
        cur.connection.rollback()
        try:
            cur.execute(
                """
                SELECT telegram, vk, contact_max, contact_whatsapp, email
                FROM users WHERE id = %s
                """,
                (user_id,),
            )
        except Exception as inner:
            if getattr(inner, "pgcode", None) != "42703":
                raise
            cur.connection.rollback()
            return channels
    row = cur.fetchone()
    if not row:
        return channels
    mapping = (
        ("telegram", "telegram"),
        ("max", "contact_max"),
        ("vk", "vk"),
        ("whatsapp", "contact_whatsapp"),
        ("email", "email"),
    )
    for channel, field in mapping:
        value = row.get(field) if isinstance(row, dict) else None
        if _filled(value):
            url = _public_contact_url(channel, value)
            if url:
                channels.append({"channel": channel, "url": url})
    phone_allowed = isinstance(row, dict) and row.get("phone_visible") is True
    if phone_allowed and _filled(row.get("phone")):
        url = _public_contact_url("phone", row.get("phone"))
        if url:
            channels.append({"channel": "phone", "url": url})
    return channels


def profile_header(cur, user_id):
    try:
        cur.execute(
            "SELECT id, name, surname, avatar_path, created_at, gender, city FROM users WHERE id = %s",
            (user_id,),
        )
    except Exception as exc:
        if getattr(exc, "pgcode", None) != "42703":
            raise
        cur.connection.rollback()
        cur.execute(
            "SELECT id, name, surname, avatar_path, created_at, gender FROM users WHERE id = %s",
            (user_id,),
        )
    user = cur.fetchone()
    if not user:
        return None
    current = current_dreams(cur, user_id)
    fulfilled = fulfilled_dreams(cur, user_id)
    helped, people, dreams = helped_dreams(cur, user_id)
    visible = books_visible(cur, user_id)
    books = finished_books(cur, user_id) if visible else []
    avatar = user.get("avatar_path")
    gender = user.get("gender")
    status = resident_status_payload(cur, user_id)
    city = (user.get("city") or "").strip()
    payload = {
        "id": user["id"],
        "name": (user.get("name") or "").strip(),
        "surname": (user.get("surname") or "").strip(),
        "avatar_url": ("/public-media/" + str(avatar).lstrip("/") + "?view=avatar") if avatar else None,
        "since": month_year_label(user.get("created_at")),
        "city": city or None,
        "status": status,
        "public_contacts": public_contact_channels(cur, user_id),
        "counts": {
            "current": len(current),
            "fulfilled": len(fulfilled),
            "help_people": people,
            "help_dreams": dreams,
        },
        "help_heading": help_heading(people, dreams, gender),
        "newcomer": not current and not fulfilled and not helped and not books,
    }
    if visible:
        payload["counts"]["books"] = len(books)
        payload["books_heading"] = books_heading(len(books), gender)
    payload["books_visible"] = visible
    return payload


def profile_section(cur, user_id, section):
    if section == "current":
        return {"items": current_dreams(cur, user_id)}
    if section == "fulfilled":
        return {"items": fulfilled_dreams(cur, user_id)}
    if section == "helped":
        items, _, _ = helped_dreams(cur, user_id)
        return {"items": items}
    if section == "books":
        if not books_visible(cur, user_id):
            return None
        return {"items": finished_books(cur, user_id)}
    return None
