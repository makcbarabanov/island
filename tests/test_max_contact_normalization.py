import pytest

from main import _normalize_max_contact, contact_format_error


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://max.ru/u/ABC-123", "https://max.ru/u/ABC-123"),
        (
            "Я пользуюсь мессенджером MAX. Присоединяйся! https://max.ru/u/ABC-123",
            "https://max.ru/u/ABC-123",
        ),
        ("https://max.ru/u/ABC-123/", "https://max.ru/u/ABC-123/"),
        ("+79991234567", "+79991234567"),
    ],
)
def test_normalize_max_contact(raw, expected):
    assert _normalize_max_contact(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "http://max.ru/u/ABC-123",
        "https://www.max.ru/u/ABC-123",
        "https://max.ru/profile/ABC-123",
        "текст без ссылки",
        "https://max.ru/u/ABC-123/other",
    ],
)
def test_reject_invalid_max_links(raw):
    assert contact_format_error("contact_max", raw)
