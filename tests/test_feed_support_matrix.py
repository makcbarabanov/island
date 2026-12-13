from pathlib import Path

from support_phrases import HARD_SUPPORT, SOFT_SUPPORT, SUPPORT_PHRASES, REACTION_CATEGORY


def test_canonical_support_matrix_is_14_by_7():
    assert len(SOFT_SUPPORT) == 7
    assert len(HARD_SUPPORT) == 7
    assert sum(len(v) for v in SOFT_SUPPORT.values()) == 49
    assert sum(len(v) for v in HARD_SUPPORT.values()) == 49
    canonical = set(REACTION_CATEGORY) - {"with_you"}
    assert len(canonical) == 14
    assert all(len(SUPPORT_PHRASES[key]) == 7 for key in canonical)


def test_migration_keeps_legacy_and_all_new_reactions():
    sql = Path("_sql/mig_feed_reactions_14.sql").read_text(encoding="utf-8")
    for key in {"together", "proud", "believe", "with_you"} | (set(REACTION_CATEGORY) - {"with_you"}):
        assert "'" + key + "'" in sql


def test_feed_ui_has_two_independent_groups_and_help_context():
    js = Path("assets/ui/feed-cards.js").read_text(encoding="utf-8")
    assert "feed-reaction-group" in js
    assert "data-feed-help=\"dream\"" in js
    assert "data-feed-help=\"final\"" in js


def test_day_post_actions_share_one_row_and_selected_label_is_synced():
    js = Path("assets/ui/feed-cards.js").read_text(encoding="utf-8")
    html = Path("index.html").read_text(encoding="utf-8")
    assert "reactionActionRow(post, helpButton(dream))" in js
    assert "feed-reactions-inline" in js
    assert "var footerReactions = post.type === 'day' ? ''" in js
    assert "data-reaction-group" in js
    assert "syncFeedReactionGroup(button, optimistic)" in html
    assert "other.open = false" in html
