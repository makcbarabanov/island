"""Дополняет только шесть сверенных снимков пилота I-21 за 1–2 декабря."""
from datetime import date

from feed_core import day_groups, journey_day_number


VERIFIED_POSTS = (
    (4, 1, 1, 6), (7, 1, 2, 9),
    (3, 29, 1, 2), (6, 29, 2, 2),
    (5, 17, 1, 4), (11, 17, 2, 3),
)


def backfill(cur):
    for post_id, user_id, number, verified_completed in VERIFIED_POSTS:
        day = date(2026, 12, number)
        cur.execute("""
            SELECT payload FROM feed_posts
            WHERE id=%s AND user_id=%s AND post_date=%s AND post_type='day' AND status='published'
            FOR UPDATE
        """, (post_id, user_id, day))
        row = cur.fetchone()
        if not row:
            raise ValueError(f"Пост {post_id} не совпадает с проверенной записью")
        payload = row["payload"]
        saved = payload.get("journey_day_number")
        if saved is not None:
            if saved != number:
                raise ValueError(f"Пост {post_id} уже содержит другой номер")
            continue
        groups = day_groups(cur, user_id, day)
        completed = lambda dreams: sum(step["completed"] for dream in dreams for step in dream["steps"])
        if (completed(groups) != verified_completed or completed(payload["dreams"]) != verified_completed
                or journey_day_number(cur, user_id, day, groups) != number):
            raise ValueError(f"Данные сверки для поста {post_id} изменились")
        cur.execute("""
            UPDATE feed_posts SET payload = jsonb_set(payload, '{journey_day_number}', to_jsonb(%s::integer))
            WHERE id=%s
        """, (number, post_id))
