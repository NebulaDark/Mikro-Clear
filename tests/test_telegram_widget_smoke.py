"""Offline regression tests for the manually invoked widget smoke runner."""

from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from mikroclear.telegram import widget_smoke


class WidgetSmokeTests(TestCase):
    def test_offline_never_calls_telegram(self):
        with patch.object(widget_smoke.requests, "get") as get, patch.object(
            widget_smoke, "send_status_widget"
        ) as send:
            self.assertEqual(widget_smoke.main([]), 0)
        get.assert_not_called()
        send.assert_not_called()

    def test_live_requires_explicit_opt_in(self):
        env = {
            widget_smoke.TEST_TOKEN_ENV: "123456:dedicated_test_token",
            widget_smoke.TEST_CHAT_ENV: "100",
        }
        with self.assertRaises(widget_smoke.SmokeConfigError):
            widget_smoke.load_live_config(env)

    def test_live_rejects_production_bot_token(self):
        token = "123456:shared_token"
        env = {
            widget_smoke.TEST_CONFIRM_ENV: "YES",
            widget_smoke.TEST_TOKEN_ENV: token,
            widget_smoke.TEST_CHAT_ENV: "100",
            "MIKROCLEAR_TELEGRAM_TOKEN": token,
        }
        with self.assertRaises(widget_smoke.SmokeConfigError):
            widget_smoke.load_live_config(env)

    def test_live_rejects_group_chat_id(self):
        env = {
            widget_smoke.TEST_CONFIRM_ENV: "YES",
            widget_smoke.TEST_TOKEN_ENV: "123456:dedicated_test_token",
            widget_smoke.TEST_CHAT_ENV: "-100111",
        }
        with self.assertRaises(widget_smoke.SmokeConfigError):
            widget_smoke.load_live_config(env)

    def test_live_accepts_explicit_dedicated_test_bot(self):
        env = {
            widget_smoke.TEST_CONFIRM_ENV: "YES",
            widget_smoke.TEST_TOKEN_ENV: "123456:dedicated_test_token",
            widget_smoke.TEST_CHAT_ENV: "100",
        }
        self.assertEqual(
            widget_smoke.load_live_config(env),
            ("123456:dedicated_test_token", "100"),
        )

    def test_get_telegram_does_not_log_bot_token_when_network_fails(self):
        token = "123456:secret_token"
        with patch.object(
            widget_smoke.requests, "get",
            side_effect=requests.Timeout(
                "https://api.telegram.org/bot123456:secret_token/getUpdates"
            ),
        ):
            with self.assertRaises(RuntimeError) as raised:
                widget_smoke._get_telegram(token, "getUpdates")
        self.assertNotIn(token, str(raised.exception))
        self.assertIn("Timeout", str(raised.exception))

    def test_get_telegram_rejects_non_ok_json(self):
        response = Mock(status_code=200)
        response.json.return_value = {"ok": False, "description": "secret"}
        with patch.object(
            widget_smoke.requests, "get",
            return_value=response,
        ):
            with self.assertRaises(RuntimeError) as raised:
                widget_smoke._get_telegram("123456:token", "getWebhookInfo")
        self.assertNotIn("secret", str(raised.exception))

    def test_live_rejects_existing_webhook_without_removing_it(self):
        env = {
            widget_smoke.TEST_CONFIRM_ENV: "YES",
            widget_smoke.TEST_TOKEN_ENV: "123456:dedicated_test_token",
            widget_smoke.TEST_CHAT_ENV: "100",
        }
        with patch.dict(widget_smoke.os.environ, env, clear=True), patch.object(
            widget_smoke, "_get_telegram",
            return_value={"result": {"url": "https://example.test/webhook"}},
        ), patch.object(
            widget_smoke, "send_status_widget"
        ) as send:
            with self.assertRaises(widget_smoke.SmokeConfigError):
                widget_smoke.run_live(seconds=15)
        send.assert_not_called()


if __name__ == "__main__":
    import unittest
    unittest.main()
