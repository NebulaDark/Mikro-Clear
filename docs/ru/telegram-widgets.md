# Telegram Widgets — Mikro-Clear (MVP, только чтение)

> Статус: экспериментальная функция в отдельной ветке. На SELKS не развёрнута.
> Никаких изменений RouterOS, firewall, NAT, Mangle и address-list не выполняет.

## Активация

Включение выполняется существующим механизмом BotSettings, через явно заданный
список модулей. По умолчанию widgets **отключён**.

Пример (подставить свои значения, реальные ID и токены не коммитить):

```dotenv
MIKROCLEAR_TELEGRAM_ENABLE=true
MIKROCLEAR_BOT_ENABLE=true
MIKROCLEAR_BOT_ALLOWED_CHAT_IDS=<telegram-user-id>
MIKROCLEAR_BOT_MODULES=status,asset_resolver,mangle_control,parental_control,whitelist_control,widgets
```

Перечисляйте только действительно необходимые действующие модули. В частности,
наличие mangle_control в списке не должно заменять отдельные существующие
предохранители записи. Дополнительные параметры Telegram и бота должны быть
настроены согласно действующей документации.

## Как работает

1. Пользователь открывает личный чат с ботом и отправляет команду `/widget`.
2. Бот проверяет, что чат личный, chat_id совпадает с user_id, а пользователь
   включён в существующий список разрешённых чатов.
3. Бот отправляет защищённый, нерасшариваемый HTML Widget.
4. Виджет показывает только данные уже существующего snapshot:
   доступность API RouterOS, uptime Mikro-Clear, monitor-only и количество
   управляемых исключений.
5. Нажатие «Обновить статус» вызывает `TelegramWidget.request("status:v1")`.
6. Существующий polling обрабатывает `widget_query`, проверяет права доступа,
   тип и содержимое запроса, отвечает через `answerWidgetQuery`.
7. При успешном ответе выполняется best-effort `editMessageWidgetData`,
   чтобы состояние открытой карточки обновилось.

Сетевые запросы виджет напрямую не выполняет. В браузере не используется
WebView: Telegram предоставляет ограниченную среду QuickJS.

## Файлы

- `src/mikroclear/telegram/widgets.py` — HTML-шаблон, JSON snapshot, Bot API
  транспорт и проверка прав пользователя.
- `src/mikroclear/telegram/polling.py` — маршрутизация в текущем polling.
- `src/mikroclear/runtime/providers.py` — внедрение обработчика в runtime.
- `tests/test_telegram_widgets.py` — тесты с mock Telegram, без реального
  RouterOS и SELKS.

Размеры ограничены API: HTML 32768 байт, zlib(level=9) 4096 байт;
`chat_data` — не более 1024 байт UTF-8.

**Это не фоновый мониторинг по расписанию.** Обновление выполняется по запросу.
Для периодического обновления потребуется реестр message_id, планировщик,
контроль частоты и политика хранения состояния.

## Проверки

```bash
PYTHONPATH=src python -m unittest discover -s tests -p test_telegram_widgets.py
PYTHONPATH=src python -m unittest discover -s tests
python -m unittest discover -s tests -p test_telegram_widget_smoke.py
python -m compileall -q src tests
```

В тестах запрещены реальные вызовы Telegram API и RouterOS.

## Локальный smoke-тест на Codex VM — без доступа к SELKS

В этом режиме используется **отдельный тестовый Telegram-бот**. Скрипт не
читает production-токены из конфигурации Mikro-Clear, не подключается к
RouterOS и не запускает сервис. Реальный smoke-тест запускается вручную,
после явного подтверждения.

На VM Codex отдельным worktree, не переключая рабочую ветку проекта:

    cd ~/Projects/Mikro-Clear
    git status --short
    git fetch origin
    git worktree add ../Mikro-Clear-Widgets --detach \
      origin/feature/telegram-widgets-readonly-v1
    cd ../Mikro-Clear-Widgets
    python3 -m venv .venv-widget-smoke
    source .venv-widget-smoke/bin/activate
    python -m pip install -e .
    python -m mikroclear.telegram.widget_smoke

Последняя команда — только offline: проверяет HTML и демонстрационный
snapshot без каких-либо сетевых запросов.

Для реального Telegram-тестирования:

1. Создать **нового временного** бота через @BotFather и открыть личный
   чат с ним, отправить /start.
2. Убедиться, что ни один процесс не использует его getUpdates/webhook.
3. Ввести токен **только локально в SSH-терминале**. Не передавать его в чат,
   GitHub, Pull Request или логи.
4. Запустить команду ниже. Она отправит виджет и начнёт ожидать нажатия
   «Обновить статус». Показатели тестовые, а не реальные метрики SELKS.

    read -rsp 'Токен нового тестового бота: ' MIKROCLEAR_WIDGET_TEST_BOT_TOKEN
    echo
    read -rp 'Ваш личный Telegram chat ID: ' MIKROCLEAR_WIDGET_TEST_CHAT_ID
    export MIKROCLEAR_WIDGET_TEST_BOT_TOKEN
    export MIKROCLEAR_WIDGET_TEST_CHAT_ID
    export MIKROCLEAR_WIDGET_TEST_CONFIRM=YES

    python -m mikroclear.telegram.widget_smoke --live --seconds 120

    unset MIKROCLEAR_WIDGET_TEST_BOT_TOKEN
    unset MIKROCLEAR_WIDGET_TEST_CHAT_ID
    unset MIKROCLEAR_WIDGET_TEST_CONFIRM

Успех end-to-end означает, что реально пришло сообщение Widget,
кнопка «Обновить статус» вызвала widget_query, бот ответил
answerWidgetQuery, а клиент отобразил обновлённые данные. После выхода
из smoke-теста нажатие кнопки больше не будет обслуживаться: тестовый
listener остановлен. Продакшен-бот пока не тестируется.

**Скрипт откажется работать**, если не указан явный тестовый токен, указан
не личный chat ID, токен совпадает с заданным production-токеном, не
установлен флаг подтверждения или у тестового бота уже настроен webhook.
Он не удаляет webhook и не меняет bot settings.

Если getUpdates сообщает HTTP 409, значит с тем же тестовым ботом
уже работает другой poller; остановите конфликтующий тестовый процесс,
а не меняйте текущий production Mikro-Clear.

## Развёртывание

Перед развёртыванием необходимо проверить feature-ветку, весь набор unit-тестов,
совместимость Telegram-клиента и протестировать Widget на отдельном тестовом
боте в личном чате.

Деплой на SELKS, перезапуск systemd и изменение production-конфигурации —
отдельная операция, требующая явного подтверждения.

## Откат

1. Убрать `widgets` из `MIKROCLEAR_BOT_MODULES`.
2. Вернуть утверждённый пакет через штатный rollback.
3. Проверить работу Telegram-уведомлений.

RouterOS менять не требуется.

## Ограничения

- Bot API 10.4+, поддерживаемый клиент Telegram.
- В production Telegram Widgets пока работают только в личных чатах.
- HTML уже отправленного виджета не изменяется — новая версия требует нового
  сообщения.
- Все данные являются отображаемыми пользователю, поэтому токены, пароли
  и конфиденциальный inventory передавать нельзя.
- Обработка запросов проходит через существующий poller; второго getUpdates нет.

Документация: https://core.telegram.org/bots/widgets
Справочник: https://core.telegram.org/bots/api
