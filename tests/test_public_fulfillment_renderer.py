from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_public_route_repaints_after_tz009_renderer_loads():
    """A direct /island/post/:id load must not keep the legacy day renderer."""
    source = (ROOT / "assets/ui/fulfillment.js").read_text(encoding="utf-8")
    cards = (ROOT / "assets/ui/feed-cards.js").read_text(encoding="utf-8")
    assert "isPublicIsland()" in source
    assert "bootPublicIsland" in source
    assert "post.type === 'fulfillment'" in cards
    assert "Мечта сбылась!" in cards


def test_public_renderer_asset_has_cache_busting_version():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<span class="app-version" aria-hidden="true">573</span>' in html
    assert '/assets/ui/fulfillment.js?v=573' in html
    assert '/assets/ui/fulfillment.css?v=532' in html
    assert '/assets/ui/feed-cards.js?v=573' in html


def test_public_post_uses_current_feed_bundle():
    html = (ROOT / "assets/ui/public-post.html").read_text(encoding="utf-8")
    assert '/assets/ui/feed-cards.js?v=573' in html

