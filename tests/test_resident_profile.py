"""Resident profile keeps private data out and requires a signed-in viewer."""

from pathlib import Path

import resident_profile


ROOT = Path(__file__).parents[1]


def test_registration_line_uses_month_and_year_and_skips_missing_date():
    from datetime import date
    assert resident_profile.month_year_label(date(2026, 7, 5)) == "июля 2026 г."
    assert resident_profile.month_year_label(None) is None


def test_help_and_books_headings_agree_with_numbers():
    assert resident_profile.help_heading(1, 1, "m") == "Помог 1 человеку исполнить 1 мечту"
    assert resident_profile.help_heading(2, 3, "f") == "Помогла 2 людям исполнить 3 мечты"
    assert resident_profile.books_heading(1, "m") == "Прочитал 1 книгу"
    assert resident_profile.books_heading(5) == "Прочитал/Прочитала 5 книг"


def test_profile_is_modal_and_help_stays_a_stub():
    html = (ROOT / "assets/ui/public-profile.html").read_text(encoding="utf-8")
    modal = (ROOT / "assets/ui/resident-profile-modal.js").read_text(encoding="utf-8")
    css = (ROOT / "assets/ui/resident-profile-modal.css").read_text(encoding="utf-8")
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    cards = (ROOT / "assets/ui/feed-cards.js").read_text(encoding="utf-8")
    cabinet = (ROOT / "index.html").read_text(encoding="utf-8")
    assert "resident-profile-modal.js" in html
    assert "public-profile.js" in html
    assert 'data-signed-in="{{SIGNED_IN}}"' in html
    assert "index.html" not in html
    assert "IslandResidentProfile" in modal
    assert "Ведутся технические работы. Скоро эта функция будет доступна" in modal
    assert "profile-hero-bg" not in css
    assert "Остров" not in css or "irp-" in css
    assert ".irp-overlay" in css
    assert "padding: 8px" in css
    assert "Профиль жителя" not in (ROOT / "assets/ui/resident-profile-modal.js").read_text(encoding="utf-8").split("function renderInvite", 1)[0]
    assert "public_contact_channels" in (ROOT / "resident_profile.py").read_text(encoding="utf-8")
    assert "irp-close" in css
    assert "irp-back" not in modal
    assert "min-height: 44px" in css
    assert "width: 24px" in css
    assert "return _public_profile_invite_html(request, resident_id)" in source
    assert "return _public_profile_html(request, resident_id)" in source
    assert "_require_session_user(request)" in source.split("def public_island_resident_section", 1)[1].split("def public_island_resident(", 1)[0]
    assert "_require_session_user(request)" in source.split("def public_island_resident(", 1)[1].split("\n@app.", 1)[0]
    assert "avatar = '<a href=\"/island/resident/'" in cards
    assert "resident-profile-modal.js" in cabinet
    assert "Отображать список моих книг в профиле" in cabinet
    assert "profile_books_visible" in (ROOT / "_sql/mig_users_profile_books_visible.sql").read_text(encoding="utf-8")
    assert "_showcase_contact_fields" in source
    assert "IslandGuestInvite" in (ROOT / "assets/ui/guest-invite.js").read_text(encoding="utf-8")
    assert 'data-guest-tab="vitrine"' in cabinet


def test_guest_sees_registration_invite_and_can_continue_to_feed():
    script = (ROOT / "assets/ui/public-profile.js").read_text(encoding="utf-8")
    modal = (ROOT / "assets/ui/resident-profile-modal.js").read_text(encoding="utf-8")
    assert "state === 'invite'" in script
    assert "invite: true" in script
    assert 'href="/island/feed"' in script
    assert "Зарегистрироваться" in modal
    assert "Продолжить смотреть ленту" in modal
    assert "Дней в пути" not in script
    assert "Дней в пути" not in modal
    source = (ROOT / "resident_profile.py").read_text(encoding="utf-8")
    assert "days_on_path" not in source


def test_profile_queries_exclude_private_and_archived_dreams():
    source = (ROOT / "resident_profile.py").read_text(encoding="utf-8")
    assert "d.is_public IS TRUE" in source
    assert "COALESCE(d.archived, false) = false" in source
    assert "private_thanks" not in source
    assert "external_helpers" not in source
    assert "telegram" not in source
