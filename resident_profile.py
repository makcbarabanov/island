"""Публичный профиль жителя: только открытые данные и согласованные счётчики."""

from datetime import date, datetime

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


def current_dreams(cur, user_id):
    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url
        FROM dreams d
        JOIN dreams_statuses s ON s.id = d.status_id
        WHERE d.user_id = %s AND {PUBLIC_DREAM} AND s.code = 'in_progress'
        ORDER BY d.id DESC
        """,
        (user_id,),
    )
    return [
        {"id": row["id"], "title": row["title"] or "Мечта", "photo_url": _photo(row["id"], row["image_url"])}
        for row in cur.fetchall()
    ]


def fulfilled_dreams(cur, user_id):
    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, count(*) AS times,
               max(COALESCE(l.confirmed_at, l.date::timestamp)) AS last_at
        FROM dreams d
        JOIN dreams_log l ON l.dream_id = d.id
        WHERE d.user_id = %s AND {PUBLIC_DREAM} AND {CONFIRMED_FULFILLMENT}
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
    grouped = {}

    def add(row, event_key):
        dream_id = int(row["id"])
        item = grouped.get(dream_id)
        if item is None:
            item = {
                "id": dream_id,
                "title": row["title"] or "Мечта",
                "photo_url": _photo(dream_id, row["image_url"]),
                "owner_id": row["owner_id"],
                "owner_name": " ".join(part for part in (row["owner_name"], row["owner_surname"]) if part) or "Житель Острова",
                "events": set(),
                "historical": 0,
            }
            grouped[dream_id] = item
        if event_key is not None:
            item["events"].add(event_key)
        else:
            item["historical"] += 1

    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, d.user_id AS owner_id,
               u.name AS owner_name, u.surname AS owner_surname, l.id AS event_id
        FROM dream_fulfillment_helpers h
        JOIN dreams_log l ON l.id = h.fulfillment_id
        JOIN dreams d ON d.id = l.dream_id
        JOIN users u ON u.id = d.user_id
        WHERE h.user_id = %s AND l.source = 'owner_confirmed' AND {PUBLIC_DREAM}
        """,
        (user_id,),
    )
    for row in cur.fetchall():
        add(row, ("confirmed", int(row["event_id"])))

    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, d.user_id AS owner_id,
               u.name AS owner_name, u.surname AS owner_surname, l.id AS event_id
        FROM dreams_log l
        JOIN dreams d ON d.id = l.dream_id
        JOIN users u ON u.id = d.user_id
        WHERE l.source = 'legacy' AND l.fulfilled_by_user_id = %s AND d.user_id <> %s AND {PUBLIC_DREAM}
        """,
        (user_id, user_id),
    )
    for row in cur.fetchall():
        add(row, ("legacy", int(row["event_id"])))

    cur.execute(
        f"""
        SELECT d.id, d.dream AS title, d.image_url, d.user_id AS owner_id,
               u.name AS owner_name, u.surname AS owner_surname
        FROM user_dream_helped h
        JOIN dreams d ON d.id = h.dream_id
        JOIN users u ON u.id = d.user_id
        WHERE h.user_id = %s AND d.user_id <> %s AND {PUBLIC_DREAM}
        """,
        (user_id, user_id),
    )
    for row in cur.fetchall():
        add(row, None)

    items = []
    owners = set()
    for item in grouped.values():
        times = len(item["events"])
        if times == 0:
            times = item["historical"] or 1
        owners.add(int(item["owner_id"]))
        items.append({
            "id": item["id"],
            "title": item["title"],
            "photo_url": item["photo_url"],
            "owner_id": item["owner_id"],
            "owner_name": item["owner_name"],
            "times": times,
        })
    items.sort(key=lambda row: row["id"], reverse=True)
    return items, len(owners), len(items)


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


def profile_header(cur, user_id):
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
    payload = {
        "id": user["id"],
        "name": (user.get("name") or "").strip(),
        "surname": (user.get("surname") or "").strip(),
        "avatar_url": ("/public-media/" + str(avatar).lstrip("/") + "?view=avatar") if avatar else None,
        "since": month_year_label(user.get("created_at")),
        "status": status,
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
