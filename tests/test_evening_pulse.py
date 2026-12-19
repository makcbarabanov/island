import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from bloom.evening_pulse import _choose, _plural, target_date_for_run


class EveningPulseTest(unittest.TestCase):
    def test_plural_forms(self):
        forms = ("шаг", "шага", "шагов")
        self.assertEqual(_plural(1, *forms), "шаг")
        self.assertEqual(_plural(2, *forms), "шага")
        self.assertEqual(_plural(5, *forms), "шагов")
        self.assertEqual(_plural(11, *forms), "шагов")

    def test_moscow_date_at_2359(self):
        now = datetime(2026, 12, 19, 23, 59, tzinfo=ZoneInfo("Europe/Moscow"))
        self.assertEqual(target_date_for_run(now).isoformat(), "2026-12-19")

    def test_moscow_date_after_midnight_is_current_calendar_day(self):
        now = datetime(2026, 12, 20, 0, 1, tzinfo=ZoneInfo("Europe/Moscow"))
        self.assertEqual(target_date_for_run(now).isoformat(), "2026-12-20")

    def test_fallback_has_link_and_rotation(self):
        key, text = _choose({}, None, datetime(2026, 12, 19).date())
        self.assertTrue(key.startswith("fallback:"))
        self.assertIn("https://islanddream.ru", text)
        next_key, _ = _choose({}, key, datetime(2026, 12, 19).date())
        self.assertNotEqual(key, next_key)

    def test_steps_are_preferred_over_new_users(self):
        key, text = _choose(
            {"completed_steps": 3, "new_residents": 2, "total_residents": 100},
            None,
            datetime(2026, 12, 19).date(),
        )
        self.assertTrue(key.startswith("steps:"))
        self.assertIn("3", text)

    def test_install_reminder_is_periodic_not_daily(self):
        from bloom.evening_pulse import INSTALL_REMINDERS

        _, weekly_text = _choose({}, None, datetime(2026, 12, 20).date())
        _, next_day_text = _choose({}, None, datetime(2026, 12, 21).date())
        weekly_has_reminder = any(item in weekly_text for item in INSTALL_REMINDERS)
        next_day_has_reminder = any(item in next_day_text for item in INSTALL_REMINDERS)
        self.assertNotEqual(weekly_has_reminder, next_day_has_reminder)

    def test_evening_pulse_uses_existing_bloom_env_loader(self):
        import bloom.evening_pulse as pulse

        self.assertEqual(pulse._load_bloom_env.__name__, "_load_bloom_env")
        self.assertEqual(pulse._load_bloom_env.__module__, "send_digest")


if __name__ == "__main__":
    unittest.main()
