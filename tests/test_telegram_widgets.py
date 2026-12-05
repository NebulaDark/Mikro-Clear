"""Read-only Telegram Widgets regression tests; no real Telegram or RouterOS API."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from mikroclear.bot.auth import BotAuth
from mikroclear.bot.settings import BotSettings
from mikroclear.settings import Settings
from mikroclear.telegram.notify import TelegramSendResult
from mikroclear.telegram.polling import TelegramUpdatePoller
from mikroclear.telegram.widgets import (
    STATUS_WIDGET_HTML,
    TelegramStatusWidgetHandler,
    answer_status_widget_query,
    edit_status_widget_data,
    send_status_widget,
    status_widget_data,
    validate_widget_html,
)


def snapshot():
    return SimpleNamespace(
        uptime_seconds=3661,
        routeros_connected=True,
        monitor_only=False,
        managed_whitelist_count=7,
        router_ip="192.168.10.1",
        state_dir="/var/lib/mikroclear",
        bot_settings=BotSettings(),
    )


def make_handler(*, enabled=True):
    settings = BotSettings(
        enable=True,
        modules=("status", "widgets") if enabled else ("status",),
        allowed_chat_ids=("100",),
        admin_chat_ids=("200",),
    )
    send_widget = Mock(return_value=TelegramSendResult(ok=True))
    answer_query = Mock(return_value=TelegramSendResult(ok=True))
    edit_data = Mock(return_value=TelegramSendResult(ok=True))
    handler = TelegramStatusWidgetHandler(
        bot_settings=settings,
        status_snapshot_factory=snapshot,
        log=Mock(),
        send_widget=send_widget,
        answer_query=answer_query,
        edit_data=edit_data,
    )
    return handler, BotAuth(settings), send_widget, answer_query, edit_data


class StatusWidgetTests(TestCase):
    def test_snapshot_is_allowlisted_and_excludes_internal_details(self):
        state = status_widget_data(snapshot())
        parsed = json.loads(state)
        self.assertEqual(
            parsed,
            {"v": 1, "router": True, "uptime": 3661,
             "monitor": False, "exceptions": 7, "collected_at": None},
        )
        self.assertNotIn("192.168.", state)
        self.assertNotIn("/var/lib/", state)

    def test_widget_template_respects_official_size_limits(self):
        validate_widget_html(STATUS_WIDGET_HTML)
        self.assertIn('W.request("status:v1")', STATUS_WIDGET_HTML)
        self.assertNotIn("fetch(", STATUS_WIDGET_HTML)
        self.assertNotIn("XMLHttpRequest", STATUS_WIDGET_HTML)

    def test_html_validator_rejects_oversized_input(self):
        with self.assertRaises(ValueError):
            validate_widget_html("x" * 32769)

    @patch("mikroclear.telegram.widget_transport._post_telegram_method")
    def test_send_uses_widget_api_and_protects_content(self, post):
        post.return_value = TelegramSendResult(ok=True)
        state = status_widget_data(snapshot())
        send_status_widget("fake", "100", state)
        args = post.call_args.args
        self.assertEqual(args[1], "sendWidget")
        self.assertEqual(args[2]["chat_id"], "100")
        self.assertEqual(args[2]["chat_data"], state)
        self.assertEqual(args[2]["protect_content"], "true")
        self.assertEqual(args[2]["allow_queries"], "true")
        self.assertEqual(args[2]["is_shared"], "false")

    @patch("mikroclear.telegram.widget_transport._post_telegram_method")
    def test_query_response_and_state_update_use_correct_methods(self, post):
        post.return_value = TelegramSendResult(ok=True)
        answer_status_widget_query("fake", "qid", '{"v":1}')
        self.assertEqual(post.call_args.args[1], "answerWidgetQuery")
        self.assertEqual(post.call_args.args[2]["widget_query_id"], "qid")
        edit_status_widget_data("fake", "100", 42, '{"v":1}')
        self.assertEqual(post.call_args.args[1], "editMessageWidgetData")
        self.assertEqual(post.call_args.args[2]["message_id"], 42)

    @patch("mikroclear.telegram.notify.requests.post")
    def test_transport_checks_bot_api_envelope_and_retry_after(self, post):
        response = Mock(status_code=200, text="synthetic", headers={"Retry-After": "41"})
        response.json.return_value = {
            "ok": False, "error_code": 429, "parameters": {"retry_after": 25},
        }
        post.return_value = response
        result = answer_status_widget_query("fake", "qid", "{}")
        self.assertFalse(result.ok)
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.retry_after, 41)

    def test_rejected_send_falls_back_to_allowlisted_text(self):
        handler, auth, send, _, _ = make_handler()
        send.return_value = TelegramSendResult(ok=False, status_code=404)
        handler.send_text = Mock(return_value=TelegramSendResult(ok=True))
        handler.handle_message(
            text="/widget", chat_id="100", user_id="100", chat_type="private",
            auth=auth, token="fake", timeout=10,
        )
        text = handler.send_text.call_args.kwargs["text"]
        self.assertIn("RouterOS API", text)
        self.assertNotIn("192.168.", text)

    def test_widget_command_in_private_allowlisted_chat(self):
        handler, auth, send, _, _ = make_handler()
        handled = handler.handle_message(
            text="/widget@MikroClearBot",
            chat_id="100", user_id="100", chat_type="private",
            auth=auth, token="fake", timeout=10,
        )
        self.assertTrue(handled)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["chat_id"], "100")

    def test_widget_rejects_group_and_unauthorized_private_chat(self):
        handler, auth, send, _, _ = make_handler()
        for chat_id, user_id, chat_type in (
            ("100", "100", "group"),
            ("100", "999", "private"),
            ("999", "999", "private"),
            ("200", "999", "private"),
        ):
            self.assertTrue(handler.handle_message(
                text="/widget", chat_id=chat_id, user_id=user_id,
                chat_type=chat_type, auth=auth, token="fake", timeout=10,
            ))
        send.assert_not_called()

    def test_feature_disabled_does_not_consume_command(self):
        handler, auth, send, _, _ = make_handler(enabled=False)
        self.assertFalse(handler.handle_message(
            text="/widget", chat_id="100", user_id="100", chat_type="private",
            auth=auth, token="fake", timeout=10,
        ))
        send.assert_not_called()

    def test_status_query_answers_before_editing_data(self):
        handler, auth, _, answer, edit = make_handler()
        events = []
        answer.side_effect = lambda **kwargs: (
            events.append("answer") or TelegramSendResult(ok=True)
        )
        edit.side_effect = lambda **kwargs: (
            events.append("edit") or TelegramSendResult(ok=True)
        )
        handled = handler.handle_query({
            "id": "q1", "from": {"id": 100},
            "chat": {"id": 100, "type": "private"},
            "message_id": 25, "type": {"type": "data"}, "data": "status:v1",
        }, auth=auth, token="fake", timeout=10)
        self.assertTrue(handled)
        self.assertEqual(events, ["answer", "edit"])
        state = json.loads(answer.call_args.kwargs["data"])
        self.assertEqual(state["exceptions"], 7)
        self.assertEqual(edit.call_args.kwargs["message_id"], 25)

    def test_query_rejects_unmanaged_actions_and_unauthorized_users(self):
        handler, auth, _, answer, edit = make_handler()
        for chat_id, user_id, data, kind in (
            (999, 999, "status:v1", "data"),
            (100, 999, "status:v1", "data"),
            (100, 100, "block:1.2.3.4", "data"),
            (100, 100, "status:v1", "sign_data"),
        ):
            self.assertTrue(handler.handle_query({
                "id": "q2", "from": {"id": user_id},
                "chat": {"id": chat_id, "type": "private"},
                "message_id": 25,
                "type": {"type": kind}, "data": data,
            }, auth=auth, token="fake", timeout=10))
        self.assertEqual(answer.call_count, 4)
        edit.assert_not_called()


    def test_widget_query_does_not_accept_wallet_context(self):
        handler, auth, _, answer, edit = make_handler()
        self.assertTrue(handler.handle_query({
            "id": "q-wallet",
            "from": {"id": 100},
            "chat": {"id": 100, "type": "private"},
            "type": {"type": "data", "wallet_card": {"address": "test"}},
            "data": "status:v1",
            "message_id": 25,
        }, auth=auth, token="fake", timeout=10))
        self.assertEqual(json.loads(answer.call_args.kwargs["data"]),
                         {"error": "unsupported"})
        edit.assert_not_called()

    def test_unavailable_snapshot_opens_card_with_null_values(self):
        handler, auth, send, _, _ = make_handler()
        handler.status_snapshot_factory = Mock(side_effect=RuntimeError)
        handler.handle_message(
            text="/widget", chat_id="100", user_id="100", chat_type="private",
            auth=auth, token="fake", timeout=10,
        )
        state = json.loads(send.call_args.kwargs["state"])
        self.assertIsNone(state["router"])
        self.assertIsNone(state["collected_at"])

    def test_rate_limited_query_is_consumed_and_cools_down(self):
        handler, auth, _, answer, edit = make_handler()
        answer.return_value = TelegramSendResult(
            ok=False, status_code=429, retry_after=60, retryable=True,
        )
        query = {
            "id": "q-rate", "from": {"id": 100},
            "chat": {"id": 100, "type": "private"},
            "message_id": 25, "type": {"type": "data"}, "data": "status:v1",
        }
        for query_id in ("q-rate", "q-next"):
            self.assertTrue(handler.handle_query(
                dict(query, id=query_id), auth=auth, token="fake", timeout=10,
            ))
        answer.assert_called_once()
        edit.assert_not_called()

    def test_malformed_identity_is_rejected_without_snapshot(self):
        handler, auth, _, answer, edit = make_handler()
        handler.status_snapshot_factory = Mock()
        self.assertTrue(handler.handle_query({
            "id": "q-malformed", "from": {"id": 100}, "chat": "bad",
            "message_id": True, "type": {"type": "data"}, "data": "status:v1",
        }, auth=auth, token="fake", timeout=10))
        handler.status_snapshot_factory.assert_not_called()
        edit.assert_not_called()
        self.assertEqual(json.loads(answer.call_args.kwargs["data"]),
                         {"error": "unauthorized"})

    def test_failed_edit_is_best_effort_only(self):
        handler, auth, _, answer, edit = make_handler()
        edit.side_effect = TimeoutError("offline")
        self.assertTrue(handler.handle_query({
            "id": "q3", "from": {"id": 100},
            "chat": {"id": 100, "type": "private"},
            "message_id": 25, "type": {"type": "data"}, "data": "status:v1",
        }, auth=auth, token="fake", timeout=10))
        answer.assert_called_once()


class WidgetPollerTests(TestCase):
    def build_poller(self, widget_handler, http_get=None):
        return TelegramUpdatePoller(
            Settings(enable_telegram=True, telegram_token="fake", telegram_chatid="100"),
            bot_settings=widget_handler.bot_settings,
            status_snapshot_factory=snapshot,
            handle_unblock_action=Mock(),
            answer_callback=Mock(),
            send_system_notification=Mock(),
            log=Mock(),
            now=Mock(return_value=100.0),
            widget_handler=widget_handler,
            http_get=http_get or Mock(),
        )

    def test_enabled_poller_subscribes_to_widget_queries(self):
        handler, _, _, _, _ = make_handler()
        response = Mock(status_code=200)
        response.json.return_value = {"ok": True, "result": []}
        poller = self.build_poller(handler, http_get=Mock(return_value=response))
        poller.fetch_updates()
        allowed = json.loads(poller.http_get.call_args.kwargs["params"]["allowed_updates"])
        self.assertEqual(allowed, ["callback_query", "message", "widget_query"])

    def test_disabled_poller_preserves_previous_update_subscription(self):
        handler, _, _, _, _ = make_handler(enabled=False)
        response = Mock(status_code=200)
        response.json.return_value = {"ok": True, "result": []}
        poller = self.build_poller(handler, http_get=Mock(return_value=response))
        poller.fetch_updates()
        allowed = json.loads(poller.http_get.call_args.kwargs["params"]["allowed_updates"])
        self.assertEqual(allowed, ["callback_query", "message"])

    def test_polling_ignores_already_acknowledged_widget_command(self):
        handler, _, sent, _, _ = make_handler()
        poller = self.build_poller(handler)
        update = {
            "update_id": 1,
            "message": {
                "text": "/widget", "chat": {"id": 100, "type": "private"},
                "from": {"id": 100},
            },
        }
        poller.process_update(update)
        poller.acknowledge_update(update)
        poller.process_update(update)
        sent.assert_called_once()

    def test_polling_routes_command_and_query_to_existing_handler(self):
        handler, _, sent, answer, _ = make_handler()
        poller = self.build_poller(handler)
        poller.process_update({
            "update_id": 1,
            "message": {
                "text": "/widget", "chat": {"id": 100, "type": "private"},
                "from": {"id": 100},
            },
        })
        poller.process_update({
            "update_id": 2,
            "widget_query": {
                "id": "qid", "from": {"id": 100},
                "chat": {"id": 100, "type": "private"},
                "type": {"type": "data"}, "data": "status:v1", "message_id": 25,
            },
        })
        sent.assert_called_once()
        answer.assert_called_once()


if __name__ == "__main__":
    import unittest
    unittest.main()
