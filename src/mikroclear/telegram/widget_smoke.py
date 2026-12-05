"""Manual Telegram Widget smoke test using an independent throwaway test bot.

This module never connects to RouterOS/SELKS. It does not import live
Mikro-Clear settings or read the production Bot API token.
Run with: python -m mikroclear.telegram.widget_smoke
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from types import SimpleNamespace
from typing import Any, Mapping

import requests

from mikroclear.bot.auth import BotAuth
from mikroclear.bot.settings import BotSettings
from mikroclear.telegram.widgets import (
    STATUS_WIDGET_HTML,
    TelegramStatusWidgetHandler,
    send_status_widget,
    status_widget_data,
    validate_widget_html,
)


TEST_TOKEN_ENV = "MIKROCLEAR_WIDGET_TEST_BOT_TOKEN"
TEST_CHAT_ENV = "MIKROCLEAR_WIDGET_TEST_CHAT_ID"
TEST_CONFIRM_ENV = "MIKROCLEAR_WIDGET_TEST_CONFIRM"


class SmokeConfigError(ValueError):
    """Missing or unsafe live smoke-test configuration."""


def load_live_config(
    env: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Fail closed: only a dedicated test bot can be used for live requests."""
    source = os.environ if env is None else env
    if source.get(TEST_CONFIRM_ENV, "") != "YES":
        raise SmokeConfigError(
            f"Set {TEST_CONFIRM_ENV}=YES to explicitly enable live test mode"
        )

    token = source.get(TEST_TOKEN_ENV, "").strip()
    if not re.fullmatch(r"[0-9]{5,}:[A-Za-z0-9_-]+", token):
        raise SmokeConfigError(
            f"Supply a valid dedicated test-bot token in {TEST_TOKEN_ENV}"
        )

    production_tokens = (
        source.get("MIKROCLEAR_TELEGRAM_TOKEN", "").strip(),
        source.get("MIKROCATA_TELEGRAM_TOKEN", "").strip(),
    )
    if token in tuple(value for value in production_tokens if value):
        raise SmokeConfigError("A production Telegram bot token is not allowed")

    chat_id = source.get(TEST_CHAT_ENV, "").strip()
    if not chat_id.isascii() or not chat_id.isdecimal() or int(chat_id) <= 0:
        raise SmokeConfigError(
            f"Supply a positive personal Telegram chat ID in {TEST_CHAT_ENV}"
        )
    return token, chat_id


def _get_telegram(
    token: str,
    method: str,
    *,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Read-only Bot API helper; never expose token-bearing URLs or responses."""
    try:
        response = requests.get(
            f"https://api.telegram.org/bot{token}/{method}",
            params=params,
            timeout=(3, 10),
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"Telegram test bot {method} returned HTTP {response.status_code}"
            )
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            raise RuntimeError(f"Telegram test bot {method} returned not-ok")
        return payload
    except requests.RequestException as exc:
        # requests exceptions can contain the token-bearing Bot API URL.
        raise RuntimeError(
            f"Telegram test bot {method} network error: {type(exc).__name__}"
        ) from None
    except ValueError:
        raise RuntimeError(f"Telegram test bot {method} returned invalid JSON") from None


def _snapshot(started_at: float) -> SimpleNamespace:
    """Synthetic status, entirely detached from production infrastructure."""
    return SimpleNamespace(
        uptime_seconds=max(0, int(time.monotonic() - started_at)),
        routeros_connected=False,
        monitor_only=True,
        managed_whitelist_count=0,
    )


def run_offline() -> int:
    """Validate widget markup and payload without any network requests."""
    validate_widget_html(STATUS_WIDGET_HTML)
    state = status_widget_data(_snapshot(time.monotonic()))
    print("Mikro-Clear widget: offline validation OK")
    print(f"HTML: {len(STATUS_WIDGET_HTML.encode('utf-8'))} bytes")
    print(f"Mock state: {len(state.encode('utf-8'))} bytes")
    print("No Telegram, RouterOS or SELKS requests were made")
    return 0


def run_live(*, seconds: int) -> int:
    """Send a synthetic widget to a dedicated test bot and answer tap queries."""
    token, chat_id = load_live_config()
    webhook = _get_telegram(token, "getWebhookInfo").get("result") or {}
    if not isinstance(webhook, dict) or webhook.get("url"):
        raise SmokeConfigError(
            "Test bot has a webhook configured; won't alter/delete its webhook"
        )

    started_at = time.monotonic()
    state = status_widget_data(_snapshot(started_at))
    result = send_status_widget(
        token,
        chat_id,
        state,
        timeout=10,
        caption="Mikro-Clear TEST · демонстрационные данные",
    )
    if not result.ok:
        raise RuntimeError(
            f"Telegram test bot sendWidget failed: HTTP {result.status_code}"
        )

    settings = BotSettings(
        enable=True,
        modules=("status", "widgets"),
        allowed_chat_ids=(chat_id,),
    )
    handler = TelegramStatusWidgetHandler(
        bot_settings=settings,
        status_snapshot_factory=lambda: _snapshot(started_at),
        log=lambda msg: print(f"[widget] {msg}"),
    )
    auth = BotAuth(settings)

    print(
        "TEST widget sent. Open the private chat, tap 'Обновить статус'. "
        "Only synthetic values are shown."
    )
    print("Listening for widget_query updates (Ctrl+C to stop)...")
    end = time.monotonic() + seconds
    offset = 0
    processed = 0

    while time.monotonic() < end:
        remaining = end - time.monotonic()
        if remaining <= 0:
            break

        payload = _get_telegram(
            token,
            "getUpdates",
            params={
                "offset": offset,
                "timeout": min(5, max(0, int(remaining))),
                "allowed_updates": '["widget_query"]',
            },
        )

        for update in payload.get("result") or []:
            if not isinstance(update, dict):
                continue
            update_id = update.get("update_id")
            if not isinstance(update_id, int):
                continue
            query = update.get("widget_query")
            if isinstance(query, dict):
                try:
                    if handler.handle_query(
                        query,
                        auth=auth,
                        token=token,
                        timeout=5,
                    ):
                        processed += 1
                        print("Widget query answered")
                except Exception as exc:
                    # Do not log request/response payloads or exceptions that
                    # might contain token-bearing HTTP URLs.
                    print(f"Widget query error: {type(exc).__name__}")
            offset = max(offset, update_id + 1)

    print(f"Smoke run complete, widget queries processed: {processed}")
    if not processed:
        print("No button interaction was observed; not an end-to-end pass")
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Safe, standalone Mikro-Clear Telegram Widget smoke test"
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send a widget with a dedicated test bot; requires test-only env",
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=120,
        help="Listen for button presses for 15-300 seconds (default: 120)",
    )
    args = parser.parse_args(argv)
    if not args.live:
        return run_offline()

    if not 15 <= args.seconds <= 300:
        parser.error("--seconds must be between 15 and 300 in --live mode")

    try:
        return run_live(seconds=args.seconds)
    except SmokeConfigError as exc:
        print(f"Live test configuration blocked: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        # Our RuntimeError messages contain no API tokens or response bodies.
        print(f"Live test failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nStopped by operator")
        raise SystemExit(130) from None
