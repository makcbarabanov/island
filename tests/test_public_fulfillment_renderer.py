from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_public_route_repaints_after_tz009_renderer_loads():
    """A direct /island/post/:id load must not keep the legacy day renderer."""
    source = (ROOT / "assets/ui/fulfillment.js").read_text(encoding="utf-8")
    assert "isPublicIsland()" in source
    assert "initPublicIsland();" in source
    assert "post.type!=='fulfillment'" in source


def test_public_renderer_asset_has_cache_busting_version():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<span class="app-version" aria-hidden="true">524</span>' in html
    assert '/assets/ui/fulfillment.js?v=524' in html

