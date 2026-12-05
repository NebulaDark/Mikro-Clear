"""Методы Bot API для виджетов и проверка ограничений протокола."""

import zlib

from mikroclear.telegram.notify import TelegramSendResult, _post_telegram_method
from mikroclear.telegram.widget_presentation import STATUS_WIDGET_HTML


def _check_utf8_limit(name: str, value: str, limit: int) -> None:
    if "\x00" in value or len(value.encode("utf-8")) > limit:
        raise ValueError(f"{name} exceeds Telegram widget limit or contains NUL")


def validate_widget_html(html: str) -> None:
    """Enforce both documented size limits before talking to Telegram."""
    _check_utf8_limit("html", html, 32768)
    if len(zlib.compress(html.encode("utf-8"), level=9)) > 4096:
        raise ValueError("html exceeds compressed Telegram widget limit")


def send_status_widget(
    token: str,
    chat_id: str,
    state: str,
    timeout: int = 10,
    *,
    caption: str = "Mikro-Clear · оперативное состояние. Текстовая версия: /widget text",
) -> TelegramSendResult:
    validate_widget_html(STATUS_WIDGET_HTML)
    _check_utf8_limit("chat_data", state, 1024)
    return _post_telegram_method(
        token,
        "sendWidget",
        {
            "chat_id": chat_id,
            "html": STATUS_WIDGET_HTML,
            "chat_data": state,
            "allow_queries": "true",
            "is_shared": "false",
            "protect_content": "true",
            "caption": caption,
        },
        timeout,
        validate_envelope=True,
    )


def answer_status_widget_query(
    token: str,
    query_id: str,
    data: str,
    timeout: int = 5,
) -> TelegramSendResult:
    _check_utf8_limit("data", data, 1024)
    return _post_telegram_method(
        token,
        "answerWidgetQuery",
        {"widget_query_id": query_id, "data": data},
        timeout,
        validate_envelope=True,
    )


def edit_status_widget_data(
    token: str,
    chat_id: str,
    message_id: int,
    state: str,
    timeout: int = 10,
) -> TelegramSendResult:
    _check_utf8_limit("chat_data", state, 1024)
    return _post_telegram_method(
        token,
        "editMessageWidgetData",
        {
            "chat_id": chat_id,
            "message_id": int(message_id),
            "chat_data": state,
        },
        timeout,
        validate_envelope=True,
    )
