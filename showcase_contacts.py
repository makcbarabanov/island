"""The Vitrine and the cabinet use the same available-contact predicate."""

from datetime import datetime


def has_contact_sql(alias):
    # phone_visible is owned by the contacts release. A missing permission is false.
    user = f"to_jsonb({alias})"
    channels = ", ".join(f"{user}->>'{key}'" for key in (
        "telegram", "vk", "contact_max", "contact_whatsapp", "email",
    ))
    return (
        f"(concat({channels}) ~ '[^[:space:]]' OR "
        f"(COALESCE(({user}->>'phone_visible')::boolean, false) "
        f"AND COALESCE({alias}.phone, '') ~ '[^[:space:]]'))"
    )


def has_contact(cur, user_id):
    cur.execute(f"SELECT {has_contact_sql('u')} AS available FROM users u WHERE u.id = %s", (user_id,))
    row = cur.fetchone()
    return bool(row and row["available"])


def get_reminder(cur, user_id, notifications):
    if not notifications or has_contact(cur, user_id):
        return None
    cur.execute(
        """INSERT INTO contact_reminder_state (user_id) VALUES (%s)
           ON CONFLICT (user_id) DO NOTHING""",
        (user_id,),
    )
    cur.execute(
        """SELECT shown_at, pending, dismissed, clock_timestamp() AS now
           FROM contact_reminder_state WHERE user_id = %s FOR UPDATE""",
        (user_id,),
    )
    state = cur.fetchone()
    if state["dismissed"]:
        return None
    shown_at = state["shown_at"]
    if not state["pending"]:
        if shown_at:
            if (state["now"] - shown_at).total_seconds() < 86400:
                return None
            new_events = sum(
                datetime.fromisoformat(notice["_at"]) > shown_at
                for notice in notifications if notice.get("_at")
            )
            if new_events < 2:
                return None
        shown_at = state["now"]
        cur.execute(
            "UPDATE contact_reminder_state SET shown_at = %s, pending = true WHERE user_id = %s",
            (shown_at, user_id),
        )
    return {"shown_at": shown_at.isoformat()}


def complete_reminder(cur, user_id, shown_at, dismiss):
    cur.execute(
        """UPDATE contact_reminder_state SET pending = false, dismissed = %s
           WHERE user_id = %s AND shown_at = %s AND pending AND NOT dismissed""",
        (dismiss, user_id, shown_at),
    )
