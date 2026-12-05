# Telegram Widgets: read-only MVP

This feature is experimental. It is not deployed to SELKS and does not change
RouterOS rules, Mangle, firewall, NAT or address lists.

## Enable

Set existing Telegram and bot settings and explicitly opt in to the module:

    MIKROCLEAR_TELEGRAM_ENABLE=true
    MIKROCLEAR_BOT_ENABLE=true
    MIKROCLEAR_BOT_ALLOWED_CHAT_IDS=<your-personal-chat-id>
    MIKROCLEAR_BOT_MODULES=status,asset_resolver,mangle_control,parental_control,whitelist_control,widgets

Do not paste any real chat ID, token or device credentials into Git.
The "widgets" module is absent from the default list, so this feature remains
off in existing deployments. Retain all other desired modules explicitly when
setting MIKROCLEAR_BOT_MODULES.

## User flow

1. Open a private chat with the bot using a supported Telegram client.
2. Send /widget (or /widget@BotName).
3. The bot checks BotAuth.can_read and that chat ID equals sender user ID.
4. The bot sends a small, protected, non-shared read-only HTML widget.
5. The widget shows RouterOS API connection, Mikro-Clear service uptime,
   monitor-only mode, and count of managed whitelist exceptions.
6. Press "Обновить статус" to call TelegramWidget.request("status:v1").
7. The existing getUpdates worker receives a widget_query.
8. The handler verifies the private chat, user identity, authorization,
   query type and exact request data before serializing a fresh snapshot.
9. It responds via answerWidgetQuery within Telegram's 15-second deadline,
   then best-effort edits the message's chat_data.

No command from the widget directly calls RouterOS API, and it cannot modify
RouterOS or SELKS state. The HTML has no external network access.

## Implementation

- src/mikroclear/telegram/widgets.py: HTML, compact data format, Bot API
  transport functions, allowlisted command/query handler
- src/mikroclear/telegram/polling.py: existing message / widget_query dispatch
- src/mikroclear/runtime/providers.py: inject widget handler into poller
- tests/test_telegram_widgets.py: mocked Bot API tests

The runtime snapshot factory is the existing Mikro-Clear status provider.
chat_data is compact JSON limited to 1024 UTF-8 bytes.
HTML must be <=32768 bytes uncompressed and <=4096 bytes with zlib level 9.

This is NOT a periodic push monitor. Users can refresh on demand. A future
separate scheduler could update stored widget messages, but that would need a
persistent message registry and rate-limit policy.

## Checks before any deployment

    PYTHONPATH=src python -m unittest tests.test_telegram_widgets
    PYTHONPATH=src python -m unittest discover -s tests
    python -m compileall -q src tests

No live Telegram or RouterOS API should be used by unit tests. Test with a
separate bot account in a private chat before enabling the production bot.

## Rollback

Remove "widgets" from MIKROCLEAR_BOT_MODULES, redeploy the approved package
through the existing safe deployment process, and restore the previous
configuration if needed. No RouterOS rollback is required.

## Boundaries and limitations

- Bot API 10.4+ is required; check Telegram client support.
- Production supports private chats only as documented by Telegram.
- Never put secrets, private inventory or credentials in widget state.
- Widget access and all data requests are authorized server-side.
- Changes to the HTML require sending a new widget message.
- This module does not add a separate getUpdates loop or new Python runtime
  dependencies.
- Changing SELKS production is an independent, explicitly approved step.

Sources:
- https://core.telegram.org/bots/widgets
- https://core.telegram.org/bots/api#sendwidget
- https://core.telegram.org/bots/api#answerwidgetquery
- https://core.telegram.org/bots/api#editmessagewidgetdata
