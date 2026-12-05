# Telegram Widgets в действующем Mikro-Clear Bot

> Проект: feature/telegram-widgets-readonly-v1, PR #22.
> На SELKS ещё не развёрнуто. RouterOS, SELKS, mangle, NAT и firewall не меняются.
> Telegram Widgets (Bot API 10.4+) в production работают только в личном чате с ботом.

## Решение: один существующий Telegram-бот

Новый @BotFather-бот **не нужен**. Используем действующий
`MIKROCLEAR_TELEGRAM_TOKEN`, уже настроенные уведомления о Suricata-атаках,
RouterOS, /status, Mangle и меню. Вся интеграция использует
**тот же** TelegramUpdatePoller / TelegramPollingWorker.

Доступ к панели:
- Личное сообщение действующему боту: `/widget`.
- Либо `/menu` → `🛡 Mikro-Clear` → `📊 Живая панель`.
- Кнопка `↻ Обновить статус` внутри виджета отправляет widget_query в
  существующий polling, который отвечает через answerWidgetQuery.

Никаких отдельных процессов с getUpdates для production-токена! Это создаёт
конкуренцию за Telegram updates и может нарушить другие команды / уведомления.
Не запускайте `widget_smoke --live` с действующим токеном; этот изолированный
инструмент специально требует отдельного тестового бота.

## Флаги и авторизация

В конфигурации действующего сервиса
`/etc/mikroclear/mikroclear.env` используются его прежние Telegram token
и Chat ID. **Не заменять** `MIKROCLEAR_TELEGRAM_TOKEN` или
`MIKROCLEAR_TELEGRAM_CHATID`: второй может быть ID группы уведомлений.

Проверить и при необходимости **добавить** личный Telegram user ID в
`MIKROCLEAR_BOT_ALLOWED_CHAT_IDS`. Наличие идентификатора группы в
`MIKROCLEAR_TELEGRAM_CHATID` не даёт прав пользователю в личном чате.

Опциональная настройка, при сохранении всех существующих модулей:

```dotenv
MIKROCLEAR_BOT_ENABLE=true
MIKROCLEAR_BOT_ALLOWED_CHAT_IDS=<existing-ids>,<personal-telegram-user-id>
MIKROCLEAR_BOT_MODULES=<existing-module-list>,widgets
```

Здесь `<...>` — обозначения, а не значения для копирования в production.
Нужно добавить один `widgets` к фактически используемому списку модулей, не
перезаписывая Mangle, whitelist, parental и status. При использовании прав
администратора разрешённый личный ID может находиться в
`MIKROCLEAR_BOT_ADMIN_CHAT_IDS` вместо `MIKROCLEAR_BOT_ALLOWED_CHAT_IDS`.
Нет необходимости добавлять admin-права ради read-only панели.

Если `MIKROCLEAR_BOT_ENABLE=false` и текущий бот используется только для
уведомлений, включение Bot control — отдельное изменение функциональности;
проверьте его предохранители и действующие списки разрешённых чатов.

`widgets` отсутствует в default modules: функция отключена до явного включения
в env. Никаких изменений в настройках RouterOS не требуется.

## Что увидит пользователь

Панель отображает только 4 величины из существующего snapshot:
- доступность RouterOS API;
- uptime процесса Mikro-Clear;
- monitor-only / рабочий режим;
- количество управляемых исключений.

Пока нет CPU, VPN, IDS-счётчиков или IP-адресов: это последующие отдельно
спроектированные read-only поля. Никаких команд изменения mangle или снятия
блокировки внутри текущего виджета нет.

Для группы Telegram продолжают приходить обычные уведомления. Сам Widget
доступен только в личном чате и не пересылается.

## Read-only preflight на Codex VM и SELKS

Первый шаг на Codex VM, без доступа к production:

```bash
cd ~/Projects/Mikro-Clear-Widgets
git status --short
git fetch origin
git log -1 --oneline origin/feature/telegram-widgets-readonly-v1
PYTHONPATH=src .venv-widget-smoke/bin/python -m unittest discover -s tests -p 'test_telegram_widget*.py'
.venv-widget-smoke/bin/python -m mikroclear.telegram.widget_smoke
```

Если worktree отстаёт от origin, обновлять его только после проверки
`git status --short` и исключения незакоммиченных изменений.

На SELKS только чтение до согласованного deploy:

```bash
systemctl show mikroclear.service \
  -p ActiveState -p SubState -p ExecStart -p EnvironmentFiles -p NRestarts \
  --no-pager
systemctl cat mikroclear.service
/opt/mikroclear-venv/bin/python -c 'import mikroclear; print(mikroclear.__file__)'
```

Проверить **наличие**, но не печатать значения секретов Telegram. Не копировать
env-файл в терминальный вывод, issue, chat или PR. Текущие параметры
`BOT_ENABLE`, `BOT_MODULES`, `BOT_ALLOWED_CHAT_IDS`,
`BOT_ADMIN_CHAT_IDS` и `TELEGRAM_CHATID` проверяются локально оператором.

## Деплой действующего бота (только после явного разрешения)

1. Провести read-only preflight и убедиться, что работает ровно один poller.
2. Зафиксировать точный SHA tested commit и создать rollback anchor (wheel,
   прежний конфиг, существующий systemd unit и venv).
3. Собрать candidate wheel из указанного SHA, не менять SELKS в процессе.
4. Проверить candidate в отдельном окружении и все тесты.
5. По согласованному окну обновить runtime штатным
   `scripts/install-selks.sh` (см. `docs/ru/install-from-github.md`).
6. В конфиге только дополнить allowlist user ID и modules, сохраняя текущие
   токен, группу уведомлений, все прежние modules и safety-gates.
7. Выполнить один согласованный restart `mikroclear.service`.
8. Проверить `active/running`, `NRestarts=0`, отсутствие новых ошибок,
   прежние Telegram-уведомления и работу `/status`.
9. В личном чате с **тем же** ботом отправить `/widget`, открыть панель,
   нажать «Обновить статус», проверить ответ и логи без секретов.
10. При любых проблемах выполнить штатный rollback прежнего wheel/env/unit.

Шаги с рестартом, изменениями production-конфига и установкой выполняются
только после отдельного явного разрешения оператора. Никаких изменений
`/ip firewall`, прав MikroTik или SELKS Suricata не требуется.

## Проверки и откат

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_telegram_widget*.py'
PYTHONPATH=src python -m unittest discover -s tests
python -m compileall -q src tests
```

При проблемах:
- удалите только `widgets` из `MIKROCLEAR_BOT_MODULES` с сохранением
  исходных значений;
- восстановите прежний wheel/config штатным rollback;
- проверьте `/status`, worker, alert notifications, Mangle и whitelist.

Нельзя запускать второй getUpdates на production-токене ни для smoke-теста,
ни для диагностики. Нельзя включать write-action в ходе тестирования панели.

## Ограничения

HTML виджета не изменяется после отправки; для нового HTML нужно новое
сообщение. HTML до 32768 UTF-8 bytes / 4096 zlib(level=9), chat_data до 1024
bytes. Запрос widget_query должен получить ответ за 15 секунд; всё
отображаемое состояние не содержит паролей, IP inventory или токенов.

Документация: https://core.telegram.org/bots/widgets
Bot API: https://core.telegram.org/bots/api
