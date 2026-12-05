"""Проверки офлайн-команды Telegram Widgets."""

from unittest import TestCase
from unittest.mock import patch

from mikroclear.telegram import widget_smoke


class WidgetSmokeTests(TestCase):
    def test_offline_never_calls_telegram(self):
        with patch("requests.get") as get, patch("requests.post") as post:
            self.assertEqual(widget_smoke.main([]), 0)
        get.assert_not_called()
        post.assert_not_called()

    def test_cli_rejects_live_mode(self):
        with patch("sys.stderr"), self.assertRaises(SystemExit) as error:
            widget_smoke.main(["--live"])
        self.assertEqual(error.exception.code, 2)
