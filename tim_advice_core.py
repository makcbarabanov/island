"""Deterministic, non-AI advice state for Tim (START 2027).

The module is deliberately independent from the ordinary notification bell.
All mutations are transactional and idempotent by action_id.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from psycopg2.extras import Json, RealDictCursor

MOSCOW = timezone(timedelta(hours=3))
VIDEO_VERSION = "start-2027-v1"
BASE_ORDER = [
    "install_app", "add_first_dream", "add_steps", "watch_video",
    "visit_showcase", "new_dreams", "system_news",
]
BASE_PRIORITY = {code: i for i, code in enumerate(BASE_ORDER)}


def reorder_after_later(order: list[str], code: str) -> list[str]:
    """Move one advice exactly one position down, preserving all others."""
    result = list(order)
    try:
        index = result.index(code)
    except ValueError:
        return result
    if index + 1 < len(result):
        result[index], result[index + 1] = result[index + 1], result[index]
    return result


def _today_moscow() -> date:
    return datetime.now(MOSCOW).date()


def _tomorrow_moscow() -> date:
    return _today_moscow() + timedelta(days=1)


def _json_state(row: Optional[dict]) -> dict:
    if not row:
        return {"order": [], "states": {}}
    raw = row.get("state") or {}
    if not isinstance(raw, dict):
        raw = {}
    order = raw.get("order") if isinstance(raw.get("order"), list) else []
    states = raw.get("states") if isinstance(raw.get("states"), dict) else {}
    return {"order": [str(x) for x in order], "states": states}


def _get_state(cur, user_id: int) -> Optional[dict]:
    cur.execute(
        "SELECT user_id, auto_enabled, state, showcase_last_visited_at, video_material_version "
        "FROM tim_advice_state WHERE user_id = %s",
        (user_id,),
    )
    return cur.fetchone()


def _get_device(cur, user_id: int, installation_id: Optional[str]) -> Optional[dict]:
    if not installation_id:
        return None
    try:
        installation_id = str(uuid.UUID(str(installation_id)))
    except (ValueError, TypeError):
        return None
    cur.execute(
        "SELECT * FROM pwa_install_devices WHERE user_id = %s AND installation_id = %s",
        (user_id, installation_id),
    )
    return cur.fetchone()


def _dream_counts(cur, user_id: int) -> tuple[int, int, Optional[dict]]:
    cur.execute(
        """
        SELECT x.id, x.title, COALESCE(x.steps_count, 0)::int AS steps_count
        FROM (
          SELECT d.id, d.dream AS title,
                 COUNT(ds.id) FILTER (WHERE COALESCE(ds.deleted, false) = false) AS steps_count
          FROM dreams d
          LEFT JOIN dreams_steps ds ON ds.dream_id = d.id
          WHERE d.user_id = %s AND d.deleted_at IS NULL
          GROUP BY d.id, d.dream
        ) x
        """,
        (user_id,),
    )
    rows = cur.fetchall()
    without_steps = [row for row in rows if not row.get("steps_count")]
    single = None
    if len(without_steps) == 1:
        single = {"id": int(without_steps[0]["id"]), "title": without_steps[0].get("title") or "Мечта"}
    return len(rows), len(without_steps), single


def _plural_ru(value: int, one: str, few: str, many: str) -> str:
    n = abs(int(value)) % 100
    if 11 <= n <= 19:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def _new_dreams(cur, user_id: int, last_visit) -> int:
    if not last_visit:
        return 0
    cur.execute(
        """
        SELECT COUNT(*)::int AS n
        FROM dreams d JOIN users u ON u.id = d.user_id
        WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL
          AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code = 'failed')
          AND d.created_at > %s AND d.user_id <> %s
        """,
        (last_visit, user_id),
    )
    return int((cur.fetchone() or {}).get("n") or 0)


def _news_codes(cur, user_id: int) -> list[str]:
    cur.execute(
        """
        SELECT n.id FROM tim_system_news n
        WHERE n.active AND n.published_at <= NOW()
          AND NOT EXISTS (
            SELECT 1 FROM tim_system_news_reads r
            WHERE r.news_id = n.id AND r.user_id = %s
          )
        ORDER BY n.published_at, n.id
        """,
        (user_id,),
    )
    return [f"news:{int(r['id'])}" for r in cur.fetchall()]


def _candidate_details(cur, user_id: int, installation_id: Optional[str], row: Optional[dict]) -> dict[str, dict]:
    dreams, without_steps, single_without_steps = _dream_counts(cur, user_id)
    state = _json_state(row)
    device = _get_device(cur, user_id, installation_id)
    installed = bool(device and device.get("installed_at"))
    out: dict[str, dict] = {}
    if not installed:
        out["install_app"] = {"title": "Установить приложение", "text": "Поставь приложение Острова — в нём удобнее.", "buttons": ["Установить", "Уже есть приложение", "Позже"]}
    if dreams == 0:
        out["add_first_dream"] = {"title": "Добавь первую мечту", "text": "С какой мечты начнём?", "buttons": ["Добавить", "Позже"]}
    if without_steps and not state["states"].get("add_steps", {}).get("dismissed"):
        noun = _plural_ru(without_steps, "мечта", "мечты", "мечт")
        if single_without_steps:
            title = str(single_without_steps["title"]).strip() or "Мечта"
            text = f"У тебя одна мечта без шагов — «{title}». Добавим первый шаг?"
        else:
            text = f"У тебя {without_steps} {noun} без шагов. Хочешь добавить их сейчас?"
        out["add_steps"] = {"title": "Добавить шаги", "text": text, "buttons": ["Добавить шаги", "Не хочу", "Позже"], "without_steps": without_steps}
        if single_without_steps:
            out["add_steps"]["dream_id"] = single_without_steps["id"]
    if not row or row.get("video_material_version") != VIDEO_VERSION:
        out["watch_video"] = {"title": "Посмотри видеоинструкцию", "text": "Коротко покажу, как пользоваться Островом.", "material_version": VIDEO_VERSION, "buttons": ["Смотреть", "Позже"]}
    if not row or not row.get("showcase_last_visited_at"):
        out["visit_showcase"] = {"title": "Загляни на Витрину", "text": "Посмотри, о чём мечтают жители Острова.", "buttons": ["Посмотреть", "Позже"]}
    else:
        n = _new_dreams(cur, user_id, row.get("showcase_last_visited_at"))
        if n:
            out["new_dreams"] = {"title": "Новые мечты", "text": f"У нас {n} новых мечт! Заглянешь?", "buttons": ["Да", "Позже"], "count": n}
    for code in _news_codes(cur, user_id):
        out[code] = {"title": "Новости Острова", "text": "Появилось важное обновление Острова.", "buttons": ["Ознакомился"]}
    return out


def _active_order(details: dict[str, dict], row: Optional[dict], device: Optional[dict]) -> list[str]:
    state = _json_state(row)
    order = [c for c in state["order"] if c in details]
    for code in sorted(details, key=lambda c: BASE_PRIORITY.get(c.split(":", 1)[0], 99)):
        if code not in order:
            order.append(code)
    today = _today_moscow()
    filtered = []
    for code in order:
        if code == "install_app" and device and device.get("install_advice_defer_until") and device["install_advice_defer_until"] > today:
            continue
        if code == "install_app" and device and device.get("install_advice_last_auto_shown_at"):
            shown_at = device["install_advice_last_auto_shown_at"]
            if shown_at.tzinfo is None:
                shown_at = shown_at.replace(tzinfo=timezone.utc)
            age = datetime.now(timezone.utc) - shown_at
            if age < timedelta(days=1) or (len(order) == 1 and age < timedelta(days=3)):
                continue
        st = state["states"].get(code) or {}
        # Install advice is device-scoped; defer on one device must not
        # suppress the invitation on another device of the same account.
        if code != "install_app" and st.get("defer_until") and str(st["defer_until"]) > today.isoformat():
            continue
        filtered.append(code)
    return filtered


def read_state(cur, user_id: int, installation_id: Optional[str]) -> dict:
    row = _get_state(cur, user_id)
    details = _candidate_details(cur, user_id, installation_id, row)
    device = _get_device(cur, user_id, installation_id)
    order = _active_order(details, row, device)
    top = order[0] if order else None
    return {
        "auto_enabled": bool(row.get("auto_enabled", True)) if row else True,
        "count": len(order),
        "order": order,
        "top": dict(details[top], code=top) if top else None,
        "advice": [dict(details[c], code=c) for c in order],
        "video_material_version": VIDEO_VERSION,
    }


def claim_auto(cur, user_id: int, installation_id: Optional[str], advice_code: str) -> dict:
    """Atomically claim a short display lease; GET state never counts as shown."""
    now = datetime.now(timezone.utc)
    lease_until = now + timedelta(seconds=30)
    if advice_code == "install_app" and installation_id:
        iid = str(uuid.UUID(str(installation_id)))
        cur.execute(
            """INSERT INTO pwa_install_devices (user_id, installation_id, installed_at, source, last_seen_at, install_advice_lease_until)
               VALUES (%s,%s,NULL,'automatic',NOW(),%s)
               ON CONFLICT (user_id,installation_id) DO UPDATE SET last_seen_at=NOW(), updated_at=NOW()
               RETURNING installed_at, install_advice_lease_until""",
            (user_id, iid, lease_until),
        )
        row = cur.fetchone() or {}
        if row.get("installed_at"):
            return {"ok": False, "reason": "installed"}
        cur.execute(
            """UPDATE pwa_install_devices SET install_advice_lease_until=%s, updated_at=NOW()
               WHERE user_id=%s AND installation_id=%s
                 AND (install_advice_lease_until IS NULL OR install_advice_lease_until < NOW())""",
            (lease_until, user_id, iid),
        )
        return {"ok": cur.rowcount == 1, "lease_until": lease_until.isoformat()}
    row = _ensure_state(cur, user_id)
    state = _json_state(row)
    current = state["states"].get(advice_code) or {}
    previous = current.get("lease_until")
    if previous and str(previous) > now.isoformat():
        return {"ok": False, "reason": "leased"}
    current["lease_until"] = lease_until.isoformat()
    state["states"][advice_code] = current
    _save_state(cur, user_id, state)
    return {"ok": True, "lease_until": lease_until.isoformat()}


def record_shown(cur, user_id: int, installation_id: Optional[str], advice_code: str) -> dict:
    """Record a real automatic display, separately from state reads/claims."""
    now = datetime.now(timezone.utc)
    if advice_code == "install_app" and installation_id:
        iid = str(uuid.UUID(str(installation_id)))
        cur.execute(
            """UPDATE pwa_install_devices SET install_advice_last_auto_shown_at=%s,
                      install_advice_lease_until=NULL, updated_at=NOW()
               WHERE user_id=%s AND installation_id=%s AND installed_at IS NULL""",
            (now, user_id, iid),
        )
    else:
        row = _ensure_state(cur, user_id)
        state = _json_state(row)
        item = state["states"].setdefault(advice_code, {})
        item["last_auto_shown_at"] = now.isoformat()
        item["lease_until"] = None
        _save_state(cur, user_id, state)
    return {"ok": True, "shown_at": now.isoformat()}


def _ensure_state(cur, user_id: int) -> dict:
    cur.execute(
        "INSERT INTO tim_advice_state (user_id) VALUES (%s) ON CONFLICT (user_id) DO NOTHING",
        (user_id,),
    )
    row = _get_state(cur, user_id)
    return row or {"user_id": user_id, "auto_enabled": True, "state": {}, "showcase_last_visited_at": None, "video_material_version": None}


def _save_state(cur, user_id: int, state: dict, *, showcase=None, video_version=None, auto_enabled=None) -> None:
    cur.execute(
        """UPDATE tim_advice_state SET state=%s,
               showcase_last_visited_at=COALESCE(%s, showcase_last_visited_at),
               video_material_version=COALESCE(%s, video_material_version),
               auto_enabled=COALESCE(%s, auto_enabled), updated_at=NOW()
           WHERE user_id=%s""",
        (Json(state), showcase, video_version, auto_enabled, user_id),
    )


def apply_event(cur, user_id: int, installation_id: Optional[str], action_id: str, code: str, action: str, payload: Optional[dict] = None) -> dict:
    try:
        aid = str(uuid.UUID(str(action_id)))
    except (ValueError, TypeError):
        raise ValueError("action_id must be UUID")
    # Serialize the same idempotency key inside the transaction.  This keeps
    # two parallel tabs from both mutating state before the unique constraint
    # is reached.
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"tim-advice:{user_id}:{aid}",))
    cur.execute("SELECT payload FROM tim_advice_actions WHERE user_id=%s AND action_id=%s", (user_id, aid))
    previous = cur.fetchone()
    if previous:
        return previous.get("payload") or {"ok": True, "already": True}
    row = _ensure_state(cur, user_id)
    state = _json_state(row)
    details = _candidate_details(cur, user_id, installation_id, row)
    device = _get_device(cur, user_id, installation_id)
    if action == "later":
        order = _active_order(details, row, device)
        if code in order:
            order = reorder_after_later(order, code)
        state["order"] = order
        state["states"].setdefault(code, {})["defer_until"] = _tomorrow_moscow().isoformat()
        if code == "install_app" and installation_id:
            cur.execute(
                """INSERT INTO pwa_install_devices
                   (user_id, installation_id, installed_at, source, last_seen_at,
                    install_advice_defer_until, install_advice_defer_count)
                   VALUES (%s,%s,NULL,'automatic',NOW(),%s,1)
                   ON CONFLICT (user_id,installation_id) DO UPDATE SET
                     install_advice_defer_until=EXCLUDED.install_advice_defer_until,
                     install_advice_defer_count=pwa_install_devices.install_advice_defer_count+1,
                     last_seen_at=NOW(), updated_at=NOW()""",
                (user_id, str(uuid.UUID(str(installation_id))), _tomorrow_moscow()),
            )
        result = {"ok": True, "action": action, "order": order}
    elif action == "dismiss":
        state["states"].setdefault(code, {})["dismissed"] = True
        result = {"ok": True, "action": action}
    elif action == "video_opened":
        _save_state(cur, user_id, state, video_version=VIDEO_VERSION)
        result = {"ok": True, "action": action}
    elif action == "showcase_visited":
        _save_state(cur, user_id, state, showcase=datetime.now(timezone.utc))
        result = {"ok": True, "action": action}
    elif action == "toggle_auto":
        result = {"ok": True, "action": action, "auto_enabled": bool((payload or {}).get("enabled", True))}
    else:
        result = {"ok": True, "action": action}
    if action == "toggle_auto":
        _save_state(cur, user_id, state, auto_enabled=result["auto_enabled"])
    elif action not in ("video_opened", "showcase_visited"):
        _save_state(cur, user_id, state)
    cur.execute("INSERT INTO tim_advice_actions (user_id, installation_id, action_id, advice_code, action, payload) VALUES (%s,%s,%s,%s,%s,%s)", (user_id, installation_id, aid, code, action, Json(result)))
    return result


def unread_news(cur, user_id: int, news_id: int) -> None:
    cur.execute("INSERT INTO tim_system_news_reads (user_id, news_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (user_id, news_id))
