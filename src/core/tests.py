from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from .services import BusinessDateService, NowService


class BusinessDateServiceTests(SimpleTestCase):
    def test_resolve_before_closing_hour_returns_previous_day(self):
        dt = datetime(2026, 3, 21, 1, 30, tzinfo=ZoneInfo("Asia/Tokyo"))
        self.assertEqual(str(BusinessDateService.resolve(dt)), "2026-03-20")

    def test_resolve_after_closing_hour_returns_same_day(self):
        dt = datetime(2026, 3, 21, 10, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
        self.assertEqual(str(BusinessDateService.resolve(dt)), "2026-03-21")


@override_settings(DEMO_TIME_ALLOWED=True)
class DemoTimeServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="demo-admin", password="pass")

    def test_advance_demo_time(self):
        runtime_setting = NowService.get_runtime_setting()
        runtime_setting.demo_now = datetime(2026, 3, 23, 20, 0, tzinfo=ZoneInfo("Asia/Tokyo"))
        runtime_setting.save(update_fields=["demo_now", "updated_at"])
        NowService.advance_demo_time(minutes=15, operated_by=self.user)
        runtime_setting.refresh_from_db()
        local = runtime_setting.demo_now.astimezone(ZoneInfo("Asia/Tokyo"))
        self.assertTrue(runtime_setting.demo_time_enabled)
        self.assertEqual(local.hour, 20)
        self.assertEqual(local.minute, 15)

    def test_jump_next_day_evening(self):
        runtime_setting = NowService.get_runtime_setting()
        runtime_setting.demo_now = datetime(2026, 3, 23, 23, 30, tzinfo=ZoneInfo("Asia/Tokyo"))
        runtime_setting.demo_time_enabled = True
        runtime_setting.save(update_fields=["demo_now", "demo_time_enabled", "updated_at"])
        NowService.jump_next_day_evening(operated_by=self.user)
        runtime_setting.refresh_from_db()
        local = runtime_setting.demo_now.astimezone(ZoneInfo("Asia/Tokyo"))
        self.assertEqual(str(local.date()), "2026-03-24")
        self.assertEqual(local.hour, 19)
        self.assertEqual(local.minute, 0)
