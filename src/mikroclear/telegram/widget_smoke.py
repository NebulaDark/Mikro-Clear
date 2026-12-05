"""Офлайн-проверка HTML и состояния Telegram Widgets."""

import argparse
from types import SimpleNamespace

from mikroclear.telegram.widget_presentation import STATUS_WIDGET_HTML
from mikroclear.telegram.widget_transport import _check_utf8_limit, validate_widget_html
from mikroclear.telegram.widgets import status_widget_data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    validate_widget_html(STATUS_WIDGET_HTML)
    state = status_widget_data(SimpleNamespace(
        uptime_seconds=3661,
        routeros_connected=True,
        monitor_only=True,
        managed_whitelist_count=7,
        collected_at=1700000000,
    ))
    _check_utf8_limit("chat_data", state, 1024)
    print("Mikro-Clear Widgets — офлайн-проверка пройдена")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
