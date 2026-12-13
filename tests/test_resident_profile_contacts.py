"""Regression checks for public resident contact URLs."""

from resident_profile import _public_contact_url


def test_vk_host_is_not_duplicated():
    assert _public_contact_url("vk", "vk.com/mtashk") == "https://vk.com/mtashk"
    assert _public_contact_url("vk", "https://vk.com/mtashk") == "https://vk.com/mtashk"
    assert _public_contact_url("vk", "vk.ru/mtashk") == "https://vk.ru/mtashk"

