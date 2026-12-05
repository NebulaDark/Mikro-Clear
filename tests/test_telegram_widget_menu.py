"""Existing Mikro-Clear bot menu must be used for Widgets, with no second poller."""

import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from mikroclear.bot.auth import BotAuth
from mikroclear.bot.settings import BotSettings
from mikroclear.settings import Settings
from mikroclear.telegram.menu_handler import TelegramMenuHandler
from mikroclear.telegram.notify import TelegramSendResult


class WidgetMenuIntegrationTests(TestCase):
    def make_menu(self, *, enabled=True):
        bot_settings = BotSettings(
            enable=True,
            modules=("status", "widgets") if enabled else ("status",),
            allowed_chat_ids=("100", "-100"),
        )
        widget = SimpleNamespace(
            enabled=enabled,
            handle_message=Mock(return_value=True),
        )
        menu = TelegramMenuHandler(
            Settings(),
            bot_settings=bot_settings,
            status_snapshot_factory=lambda: object(),
            widget_handler=widget,
            log=Mock(),
        )
        return menu, BotAuth(bot_settings), widget

    def test_existing_bot_private_menu_shows_widget_entry(self):
        menu, auth, widget = self.make_menu()
        send = Mock(return_value=TelegramSendResult(ok=True))
        self.assertTrue(menu.handle_message(
            text="🛡 Mikro-Clear", chat_id="100", user_id="100", auth=auth, chat_type="private",
            send_message=send, token="test-token", timeout=7,
        ))
        markup = json.dumps(send.call_args.kwargs["reply_markup"])
        self.assertIn("menu:v1:widget", markup)
        widget.handle_message.assert_not_called()

    def test_group_menu_does_not_show_widget_entry(self):
        menu, auth, widget = self.make_menu()
        send = Mock(return_value=TelegramSendResult(ok=True))
        self.assertTrue(menu.handle_message(
            text="🛡 Mikro-Clear", chat_id="-100", user_id="100", auth=auth, chat_type="group",
            send_message=send, token="test-token", timeout=7,
        ))
        markup = json.dumps(send.call_args.kwargs["reply_markup"])
        self.assertNotIn("menu:v1:widget", markup)
        widget.handle_message.assert_not_called()

    def test_private_widget_callback_reuses_existing_handler(self):
        menu, auth, widget = self.make_menu()
        answer = Mock()
        edit = Mock()
        sent = Mock()
        result = menu.handle_callback(
            callback={
                "id": "q1",
                "data": "menu:v1:widget",
                "from": {"id": 100},
                "message": {
                    "message_id": 88,
                    "chat": {"id": 100, "type": "private"},
                },
            },
            auth=auth,
            answer_callback=answer,
            send_message=sent,
            edit_message=edit,
            telegram_token="test-token",
            timeout=7,
            now=100,
        )
        self.assertTrue(result)
        answer.assert_called_once_with("q1", "", False)
        widget.handle_message.assert_called_once_with(
            text="/widget",
            chat_id="100",
            user_id="100",
            chat_type="private",
            auth=auth,
            token="test-token",
            timeout=7,
        )
        edit.assert_not_called()
        sent.assert_not_called()

    def test_widget_callback_in_group_rejected(self):
        menu, auth, widget = self.make_menu()
        answer = Mock()
        self.assertTrue(menu.handle_callback(
            callback={
                "id": "q2",
                "data": "menu:v1:widget",
                "from": {"id": 100},
                "message": {
                    "message_id": 88,
                    "chat": {"id": -100, "type": "supergroup"},
                },
            },
            auth=auth,
            answer_callback=answer,
            send_message=Mock(),
            edit_message=Mock(),
            telegram_token="test-token",
            timeout=7,
            now=100,
        ))
        answer.assert_called_once_with(
            "q2", "Доступно только в личном чате", True
        )
        widget.handle_message.assert_not_called()

    def test_widget_callback_disabled_without_feature(self):
        menu, auth, widget = self.make_menu(enabled=False)
        answer = Mock()
        self.assertTrue(menu.handle_callback(
            callback={
                "id": "q3",
                "data": "menu:v1:widget",
                "from": {"id": 100},
                "message": {
                    "message_id": 88,
                    "chat": {"id": 100, "type": "private"},
                },
            },
            auth=auth,
            answer_callback=answer,
            send_message=Mock(),
            edit_message=Mock(),
            telegram_token="test-token",
            timeout=7,
            now=100,
        ))
        answer.assert_called_once_with("q3", "Функция недоступна", True)
        widget.handle_message.assert_not_called()
