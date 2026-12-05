# Telegram Widgets в Mikro-Clear

## Архитектура

Команда `/widget` и пункт **🛡 Mikro-Clear → 📊 Живая панель** открывают карточку
в личном чате с действующим ботом. Команда `/menu` показывает кнопку запуска меню.
Существующий `TelegramPollingWorker` получает все обновления этого бота и
передаёт их обработчикам в основном потоке. Уведомления Suricata, команды
Mangle, whitelist и parental control продолжают работать через свои модули.

```mermaid
flowchart LR
    W["Telegram Widget"] -->|"request: status:v1"| API["Telegram Bot API"]
    API -->|"widget_query"| P["TelegramPollingWorker"]
    P --> H["Маршрут и BotAuth"]
    R["Снимок runtime"] --> H
    H --> T["Telegram transport"]
    T -->|"answerWidgetQuery / editMessageWidgetData"| API
    API --> W
```

- `widget_presentation.py` отображает HTML и inline JavaScript в песочнице Telegram.
  Отображаемые значения назначаются через `textContent`.
- `widget_transport.py` вызывает `sendWidget`, `answerWidgetQuery` и
  `editMessageWidgetData` через общий HTTP-транспорт. Он ограничивает размеры
  UTF-8 и проверяет Telegram JSON envelope.
- `widgets.py` проверяет тип запроса, фиксированное действие `status:v1` и
  совпадение положительных ID пользователя и чата. Каждый запрос
  авторизуется через `BotAuth.can_read`. Общие, пересланные и inline-виджеты
  находятся вне этого маршрута.
- Снимок формируется из состояния процесса и локального whitelist в памяти.
  Статус RouterOS отражает известное процессу состояние клиента `librouteros`.
  Нажатие кнопки обходится без RouterOS-запроса. Карточка показывает uptime,
  режим, количество исключений, время локального снимка UTC и его возраст.
  Через 60 секунд карточка просит обновить данные. При сбое снимка поля
  показывают «Нет данных».

Бот отвечает на `widget_query` с состоянием в `answer.result` для немедленной
перерисовки. Затем он отдельно сохраняет состояние сообщения через
`editMessageWidgetData`. HTML остаётся прежним. Telegram даёт на ответ 15 секунд.
Таймаут ответа ограничен 3 секундами, сохранения 2 секундами. Очередь основного
потока и сеть тоже расходуют этот бюджет. При истечении времени пользователь
может нажать кнопку заново. Обработчик Widgets завершает обработку при сетевой
ошибке, а при 429 пропускает отправки Widgets до истечения `retry_after`.
Подтверждённые в текущем процессе updates пропускаются по offset.

Telegram разрешает HTML до 32768 байт и до 4096 байт после zlib уровня 9,
`chat_data` и ответ до 1024 байт UTF-8, данные запроса от 1 до 64 байт.
В production доступен личный чат с ботом. [Telegram Widgets](https://core.telegram.org/bots/widgets),
[Telegram Bot API](https://core.telegram.org/bots/api).

## Конфигурация и доступ

- Добавьте `widgets` к действующему `MIKROCLEAR_BOT_MODULES`. По умолчанию
  модуль выключен. Требуется работающий Telegram и `MIKROCLEAR_BOT_ENABLE`.
- Сохраните `MIKROCLEAR_TELEGRAM_TOKEN`, `MIKROCLEAR_TELEGRAM_CHATID`, текущие
  модули, параметры уведомлений и предохранители записи.
- Для панели подходят личные ID из `MIKROCLEAR_BOT_ALLOWED_CHAT_IDS`,
  `MIKROCLEAR_BOT_ADMIN_CHAT_IDS` или действующего личного
  `MIKROCLEAR_TELEGRAM_CHATID`. Группа уведомлений прав на панель не даёт.
  Если оператору нужен доступ, используйте существующий список читателей
  после согласования изменения доступа.
- В карточке доступны только агрегаты из снимка. Операции RouterOS, имена
  внутренних ресурсов, IP и секреты в протокол Widgets не входят.

## Проверки на Codex VM

```bash
source .venv-widget-smoke/bin/activate
python -m pip install -e '.[web]' 'mcp==1.28.1' 'setuptools>=68' wheel
PYTHONPATH=src python -m unittest discover -s tests -p 'test_telegram*.py'
PYTHONPATH=src python -m unittest discover -s tests
python -m compileall -q src tests
python -m mikroclear.telegram.widget_smoke
```

Smoke проверяет HTML и сериализацию локально. Реальный клиент проверяется
действующим ботом после согласованного обновления сервиса.

## Read-only preflight на SELKS

Используйте MCP `mikroclear-selks` для статуса, параметров запуска,
маскированной конфигурации и журнала. Проверка импорта через MCP также
создаёт объект runtime. Если ей мешают права на каталог состояния,
отдельно проверяйте простой импорт и версию пакета. Сравните состояние
и журнал с baseline перед обновлением.

```bash
systemctl show mikroclear.service -p ActiveState -p SubState -p MainPID \
  -p NRestarts -p TasksCurrent -p ExecStart -p FragmentPath -p DropInPaths
/opt/mikroclear-venv/bin/python -B -c 'from importlib.metadata import version; import mikroclear; print(version("mikro-clear")); print(mikroclear.__file__)'
sudo journalctl -u mikroclear.service -n 100 --no-pager
```

Проверяйте настройки локально на SELKS. В отчёт переносите только
разрешённые флаги без значений токенов, паролей и ID. Для диагностики
polling используйте состояние процесса и журнал. Вызов `getUpdates`
вторым процессом с токеном действующего бота запрещён.

## Установка после разрешения оператора

1. Зафиксируйте SHA коммита, версию текущего пакета, конфигурацию запуска
   и baseline `NRestarts`. Из чистого checkout проверенного SHA соберите
   контрольный wheel командой `python -m pip wheel --no-deps --no-build-isolation -w "$OUTPUT" .`,
   запустите `scripts/validate_wheel_artifact.py` с путём к wheel и сохраните
   SHA-256 через `sha256sum`.
2. В окне работ оператор сохраняет исходные env, unit и manifest (при наличии)
   вместе с атрибутами в отдельном каталоге `root:root` с режимом `0700` под
   `/var/backups/mikroclear`. Зафиксируйте состояние службы и доступность
   предыдущего venv. При наличии drop-in включите его в копию.
3. Допишите `widgets` в env, сохранив остальные значения, владельца и режим
   файла. Из checkout **того же SHA** запустите `sudo ./scripts/install-selks.sh`
   без аргументов. Установщик собирает wheel на SELKS из Git snapshot. Сверяйте
   SHA исходников и фиксируйте фактический SHA wheel из нового install-manifest.
   Контрольный wheel Codex VM и сборка установщика могут иметь разные хэши
   из-за окружения сборки.
4. Установщик проверяет конфигурацию и доступ к EVE, готовит отдельный venv,
   создаёт резервную копию unit, env, CA и manifest, заменяет venv, активирует
   сервис и проверяет его запуск. Прежний venv сохраняется в каталоге
   резервной копии. Запишите путь, указанный установщиком.
   [Инструкция штатной установки](install-from-github.md).

## Приёмка

- [ ] Сервис `active/running`, число `NRestarts` стабильно. В журнале виден
  запуск polling и обработка команд текущим PID, отсутствует новый конфликт 409.
- [ ] `/status` отвечает, RouterOS API подключён, реальные уведомления Suricata
  приходят в настроенный чат.
- [ ] С тем же ботом в личном чате проверить `/start`, `/menu`,
  `🛡 Mikro-Clear`, `📊 Живая панель`, `/widget` и «Обновить статус».
  Сверить uptime, режим и исключения с runtime. Проверить новую отметку времени.
- [ ] Проверить доступные ранее экраны Mangle, whitelist и parental control,
  используя просмотр. Подтвердить текстовую карточку командой `/widget text`.

Журнал после обновления

```bash
sudo journalctl -u mikroclear.service --since '15 minutes ago' --no-pager
sudo journalctl -fu mikroclear.service
```

## Откат

Повторные рестарты, потеря связи с RouterOS или polling, регрессия уведомлений,
команд либо нарушение проверки доступа требуют отката. При несовместимом
Telegram-клиенте проверьте текстовую карточку перед решением о выкладке.

Установщик автоматически восстанавливает прежний venv и сохранённые файлы
при ошибке активации. Если отказ обнаружен во время приёмки, остановите
сервис, переместите новый venv в карантин на SELKS и верните прежний
`venv` из каталога, указанного установщиком, в `/opt/mikroclear-venv`.
Восстановите unit и install-manifest вместе с атрибутами. Восстановите
**env из копии до включения widgets**, поскольку копия установщика могла
сохранить уже дополненный список модулей. Затем выполните
`systemctl daemon-reload` и `systemctl start mikroclear.service`.
Сверьте статус, RouterOS, рабочие команды и обычные уведомления с baseline.

## Типичные ошибки

| Симптом | Проверка |
| --- | --- |
| HTTP 400 / 404 при отправке | Сверить Bot API, тип чата и лимиты HTML. Бот отправляет текстовую карточку. |
| Карточка не отображается | Проверить версию клиента и доступность Widgets. Для текста отправить `/widget text`. |
| 409 | Проверить, какой процесс выполняет polling с этим токеном. |
| 429 / `RATE_LIMITED` | Дождаться `retry_after`, проверить частоту нажатий и редактирования сообщений. |
| 502 / таймаут / `Network is unreachable` | Проверить журнал, DNS и маршрут SELKS до Telegram. |
| `TIMEOUT` / `query is too old` | Проверить задержку очереди, доступность Bot API и загрузку процесса. |
| Ответ пришёл, состояние после открытия прежнее | Проверить отказ `editMessageWidgetData`. Карточка уже могла отобразить `answer.result`. |
| «Нет данных» / RouterOS отключён | Проверить статус runtime, доступ к локальному состоянию и журнал подключения RouterOS. |
