"""Read-only Telegram HTML widget support (Bot API 10.4+).

All RouterOS/SELKS data is supplied by an existing in-process status snapshot.
Widgets never call a network endpoint directly or perform infrastructure writes.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from time import monotonic
from typing import Any, Callable

from mikroclear.bot.auth import BotAuth
from mikroclear.bot.settings import BotSettings
from mikroclear.telegram.notify import TelegramSendResult, send_telegram_message
from mikroclear.telegram.widget_presentation import STATUS_WIDGET_HTML
from mikroclear.telegram.widget_transport import (
    answer_status_widget_query,
    edit_status_widget_data,
    send_status_widget,
    validate_widget_html,
)


def status_widget_data(snapshot: Any) -> str:
    """Сформировать состояние только из разрешённых полей снимка."""
    state: dict[str, int | bool | None] = {"v": 1}
    for key, field, expected_type in (
        ("router", "routeros_connected", bool),
        ("uptime", "uptime_seconds", int),
        ("monitor", "monitor_only", bool),
        ("exceptions", "managed_whitelist_count", int),
        ("collected_at", "collected_at", int),
    ):
        value = getattr(snapshot, field, None)
        state[key] = value if type(value) is expected_type else None
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"))


class TelegramStatusWidgetHandler:
    """Feature-gated private-chat control plane for read-only status widgets."""

    def __init__(
        self,
        *,
        bot_settings: BotSettings,
        status_snapshot_factory: Callable[[], Any],
        log: Callable[[str], None],
        send_widget: Callable[..., TelegramSendResult] = send_status_widget,
        answer_query: Callable[..., TelegramSendResult] = answer_status_widget_query,
        send_text: Callable[..., TelegramSendResult] = send_telegram_message,
        edit_data: Callable[..., TelegramSendResult] = edit_status_widget_data,
    ) -> None:
        self.bot_settings = bot_settings
        self.status_snapshot_factory = status_snapshot_factory
        self.log = log
        self.send_widget = send_widget
        self.answer_query = answer_query
        self.edit_data = edit_data
        self.send_text = send_text
        self._retry_at = 0.0

    def _deliver(
        self, method: str, send: Callable[..., TelegramSendResult], **kwargs: Any
    ) -> TelegramSendResult | None:
        if monotonic() < self._retry_at:
            return None
        try:
            result = send(**kwargs)
        except Exception as exc:
            self.log(f"Telegram {method} failed: {type(exc).__name__}")
            return None
        if result.status_code == 429:
            delay = max(1, result.retry_after)
            self._retry_at = monotonic() + delay
            self.log(f"Telegram {method} rate limited for {delay}s")
        elif not result.ok:
            self.log(f"Telegram {method} failed: HTTP {result.status_code}")
        return result

    def _read_state(self) -> str:
        try:
            return status_widget_data(self.status_snapshot_factory())
        except Exception as exc:
            self.log(f"Telegram widget snapshot error: {type(exc).__name__}")
            return status_widget_data(None)

    def _send_text_status(self, token: str, chat_id: str, state: str, timeout: int) -> None:
        data = json.loads(state)
        stamp = data["collected_at"]
        collected = datetime.fromtimestamp(stamp, timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        ) if stamp is not None else "Нет данных"
        router = {True: "Подключён", False: "Не подключён"}
        mode = {True: "Наблюдение", False: "Блокировка"}
        uptime, count = data["uptime"], data["exceptions"]
        lines = [
            "Mikro-Clear",
            f'RouterOS API — {router.get(data["router"], "Нет данных")}',
            f'Время работы — {str(uptime) + " с" if uptime is not None else "Нет данных"}',
            f'Режим — {mode.get(data["monitor"], "Нет данных")}',
            f'Управляемые исключения — {count if count is not None else "Нет данных"}',
            f"Снимок — {collected}",
        ]
        self._deliver(
            "sendMessage", self.send_text,
            token=token, chat_id=chat_id, text="\n".join(lines), timeout=timeout,
        )

    @property
    def enabled(self) -> bool:
        return self.bot_settings.enable and "widgets" in self.bot_settings.modules

    @staticmethod
    def private_authorized(
        chat_id: str, user_id: str, chat_type: Any, auth: BotAuth
    ) -> bool:
        return bool(
            chat_type == "private"
            and chat_id.isascii()
            and chat_id.isdecimal()
            and not chat_id.startswith("0")
            and chat_id == user_id
            and auth.can_read(chat_id)
        )

    def handle_message(
        self,
        *,
        text: Any,
        chat_id: str,
        user_id: str,
        chat_type: str,
        auth: BotAuth,
        token: str,
        timeout: int,
    ) -> bool:
        command, _, argument = str(text or "").strip().partition(" ")
        if command.split("@", 1)[0].lower() != "/widget" or not self.enabled:
            return False
        if not self.private_authorized(chat_id, user_id, chat_type, auth):
            self.log("Rejected unauthorized or non-private Telegram widget request")
            return True

        state = self._read_state()
        timeout = min(max(1, timeout), 5)
        if argument.strip() == "text":
            self._send_text_status(token, chat_id, state, timeout)
            return True
        result = self._deliver(
            "sendWidget", self.send_widget, token=token, chat_id=chat_id,
            state=state, timeout=timeout,
        )
        if result is not None and not result.ok and result.status_code in {400, 404}:
            self._send_text_status(token, chat_id, state, timeout)
        return True

    def handle_query(
        self,
        query: dict[str, Any],
        *,
        auth: BotAuth,
        token: str,
        timeout: int,
    ) -> bool:
        if not self.enabled:
            return False
        query_id = query.get("id")
        if not isinstance(query_id, str) or not query_id:
            return True

        chat = query.get("chat")
        user = query.get("from")
        chat_id = str(chat.get("id", "")) if isinstance(chat, dict) else ""
        user_id = str(user.get("id", "")) if isinstance(user, dict) else ""
        chat_type = chat.get("type") if isinstance(chat, dict) else ""
        request_type = query.get("type")
        message_id = query.get("message_id")
        state = None
        if not self.private_authorized(chat_id, user_id, chat_type, auth):
            self.log("Rejected unauthorized Telegram widget query")
            answer = '{"error":"unauthorized"}'
        elif (
            query.get("data") != "status:v1"
            or request_type != {"type": "data"}
            or "inline_message_id" in query
            or "widget_id" in query
            or type(message_id) is not int
            or message_id <= 0
        ):
            answer = '{"error":"unsupported"}'
        else:
            state = answer = self._read_state()

        # Срок жизни запроса составляет 15 секунд. Повторы через очередь
        # обычных команд могут прийти после истечения срока.
        response = self._deliver(
            "answerWidgetQuery", self.answer_query, token=token, query_id=query_id,
            data=answer, timeout=min(max(1, timeout), 3),
        )
        if state is not None and response is not None and response.ok:
            self._deliver(
                "editMessageWidgetData", self.edit_data, token=token, chat_id=chat_id,
                message_id=message_id, state=state, timeout=min(max(1, timeout), 2),
            )
        return True


__all__ = [
    "STATUS_WIDGET_HTML",
    "TelegramStatusWidgetHandler",
    "answer_status_widget_query",
    "edit_status_widget_data",
    "send_status_widget",
    "status_widget_data",
    "validate_widget_html",
]
