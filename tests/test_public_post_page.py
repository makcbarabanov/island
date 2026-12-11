from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_guest_post_page_is_light_and_keeps_share_meta():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    page = (ROOT / "assets/ui/public-post.html").read_text(encoding="utf-8")
    script = (ROOT / "assets/ui/public-post.js").read_text(encoding="utf-8")
    assert "def _public_post_light_html" in source
    assert "_session_user_id(request, required=False)" in source.split("def public_island_post_page", 1)[1].split("def public_island_resident_page", 1)[0]
    assert "list_visible_posts(cur, None, public=True, post_id=post_id)" in source
    assert "index.html" not in page
    assert "fulfillment.js" not in page
    assert "{{POST_JSON}}" in page
    assert "/?stay=1&amp;login=1" in page
    assert "/?stay=1&amp;register=1" in page
    assert "'feed'" in script
    assert "dataset.fullSrc" in script


def test_service_worker_does_not_store_public_post_as_cabinet():
    source = (ROOT / "sw.js").read_text(encoding="utf-8")
    assert 'cache.put("/index.html", copy)' in source
    assert 'navPath === "/" || navPath === "/index.html"' in source
    assert "if (cabinetNav && res && res.ok)" in source
