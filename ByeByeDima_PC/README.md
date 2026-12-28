# ByeByeDima_PC — System32_cmd (v2.0.0)

Фоновая программа для Windows 10/11 (x64), превращающая компьютер в управляемый сервер для Android-приложения ByeByeDima.
Не имеет окон управления и не показывает приветствий. Сопряжение с телефоном происходит **автоматически и безопасно, без какого-либо подтверждения на ПК**. Единственное окно, которое может появиться на экране — полноэкранная блокировка **ByeByeDima Lock** (и всплывающие сообщения чата), запускаемая только по команде с сопряжённого телефона.

## Возможности v2

| Функция | Реализация |
|---|---|
| Автозапуск | HKCU `Run` (ставится установщиком; отключается `--disable-autostart` / снятием галочки в установщике) |
| Обнаружение | UDP broadcast `47821`: запрос `discover` → unicast `offer` с портом, версией, `auto_pair: true` и TLS-отпечатком |
| Автосопряжение | общий 256-битный секрет устройства (`keys/link_secret.txt`): `GET /ping?nonce=` с HMAC-подтверждением, привязанным к TLS-сертификату и `pc_id`, затем `POST /pair/auto` с HMAC-подтверждением устройства. Никаких диалогов на ПК. Неверные попытки ограничиваются (8 за 10 минут → 429) |
| Защита | TLS 1.2/1.3 (постоянный самоподписанный ECDSA P-256 сертификат), пиннинг отпечатка на телефоне, bearer-токен на устройство (хранится только SHA-256) |
| ByeByeDima Lock («Сон») | полноэкранная блокировка по расписанию (`start_delay_sec` + `duration_sec`), PIN родителя 4–6 цифр (PBKDF2), аварийный код владельца в `RECOVERY.txt`, отмена с телефона, переживание перезагрузки, fail-safe от запирания владельца |
| Чат | произвольный текст до 600 символов; несколько сообщений одновременно, 120 секунд каждое, случайные непересекающиеся позиции, градиентный текст, статусы «Доставлено»/«Показано» |
| Экранное время | локальный учёт в SQLite (приложение на переднем плане / простой ≥60 с / оболочка / locked исключается), периоды, топ приложений, запуски, графики по дням/неделям/месяцам/годам |
| Заморозка | приостановка **только исходных** процессов (`ntdll!NtSuspendProcess`) + скрытие окон; новые запуски замороженного приложения немедленно завершаются (`TerminateProcess`), не приостанавливаются и не ставятся в очередь; single-flight на приложение; разморозка возобновляет только исходные процессы и не запускает ничего |
| Играть | запускает установленный **Roblox Player** (не браузер): реестр `roblox-player`/`roblox`, `%LOCALAPPDATA%\Roblox\Versions\*\RobloxPlayerBeta.exe`, Program Files; ждёт окно Roblox, сворачивает остальные окна, выводит Roblox на передний план; «Вернуть окна» не закрывает Roblox |
| Обновление | независимый GitHub Releases → `RELEASE.json` → SHA-256 + подпись ECDSA P-256 → `System32_cmd_updater.exe` → замена **трёх** exe (`System32_cmd.exe`, `System32_cmd_updater.exe`, `System32_cmd_lock.exe`) с откатом при сбое |
| Безопасная остановка | `System32_cmd.exe --stop` / `--uninstall`: снимает все заморозки, активную блокировку (освобождает экран и панель задач), восстанавливает окна |
| Аварийный доступ владельца | `System32_cmd.exe --emergency-unlock` (онлайн через control-канал или офлайн: очищает состояние в SQLite, возвращает панель задач, завершает `System32_cmd_lock.exe`) |
| Удаление | штатный деинсталлятор Inno Setup: останавливает службу, удаляет автозапуск, файлы и данные |

## Нейтральный вид в Диспетчере задач

Все три exe (`System32_cmd.exe`, `System32_cmd_updater.exe`, `System32_cmd_lock.exe`) собираются с нейтральными системными иконками (синее окно консоли) и метаданными версии: `FileDescription`/`ProductName` — «System32 Command Service» (для updater — «System32 Update Service»), `CompanyName` — «System32 Components». Поэтому в Диспетчере задач, его вкладке «Автозагрузка» и в свойствах файла не отображаются название и логотип ByeByeDima. Это именно маскировка отображения: процессы не скрываются и остаются видимыми как `System32_cmd*.exe`. Установщик, деинсталлятор, экран блокировки и Android-приложение по-прежнему используют имя ByeByeDima.

## Установка

1. Запустите `dist/ByeByeDima_PC_Setup_2.0.0.exe` (установка per-user, права администратора не нужны).
2. Оставьте галочку «Запускать System32_cmd вместе с Windows».
3. После установки программа сразу запускается в фоне. Иконки в трее нет — это сделано намеренно.
4. Установочные файлы: `%LOCALAPPDATA%\Programs\System32_cmd\System32_cmd.exe`, `System32_cmd_updater.exe`, `System32_cmd_lock.exe`.
5. Данные и логи: `%LOCALAPPDATA%\System32_cmd\` (`config.json`, `devices.json`, `data.db`, `RECOVERY.txt`, `tls\`, `logs\`, `lock\`).

Для неустановленной (портативной) сборки автозапуск не настраивается автоматически; используйте `System32_cmd.exe --enable-autostart` / `--disable-autostart`.

## Команды CLI

```powershell
System32_cmd.exe                      # запустить фоновый сервер (то же, что --autostart)
System32_cmd.exe --status             # JSON-статус запущенного экземпляра
System32_cmd.exe --stop               # безопасно остановить (снимает все ограничения и активную блокировку)
System32_cmd.exe --emergency-unlock   # аварийно снять ByeByeDima Lock (работает и при остановленной службе)
System32_cmd.exe --uninstall          # остановить и убрать автозапуск
System32_cmd.exe --uninstall --purge  # + удалить %LOCALAPPDATA%\System32_cmd
System32_cmd.exe --disable-autostart  # не запускаться с Windows
System32_cmd.exe --enable-autostart   # запускаться с Windows
System32_cmd.exe --version
```

`--data-dir <path>` перед командой переопределяет каталог данных (удобно для тестов и второго экземпляра).
Переменные для тестов/разработки: `BYEBYEDIMA_TEST_MODE=1`, `BYEBYEDIMA_LOCK_EXE` (путь к `System32_cmd_lock.exe`), `BYEBYEDIMA_MESSAGE_TTL_SEC` (TTL сообщений чата), `BYEBYEDIMA_LOCK_FAILSAFE_RESTARTS`, `BYEBYEDIMA_NO_OVERLAY=1` (не запускать оверлей чата), `BYEBYEDIMA_ROBLOX_EXE` / `BYEBYEDIMA_ROBLOX_FORCE_MISSING=1`, `BYEBYEDIMA_IDLE_THRESHOLD_SEC`.

## Устройство кода

```
src/system32_cmd/
  __main__.py        точка входа, разбор CLI
  server_main.py     жизненный цикл сервера, control-канал, CLI-команды
  application.py     оркестрация: ping/auto-pair, state/info/apps/freeze/play/lock/chat/screentime/update
  api_server.py      HTTPS API (TLS) + loopback control-сервер (CLI и System32_cmd_lock.exe)
  security.py        TLS-сертификат, устройства/токены, HMAC-связка устройств, PBKDF2, ECDSA-подписи, SemVer
  storage.py         SQLite (WAL): kv, apps, usage_segments, launch_events, chat_messages
  screentime.py      трекер активности (1 с) и отчёты/графики
  lock_manager.py    расписание ByeByeDima Lock, PIN/аварийный код, запуск lock UI, fail-safe
  lock_ui.py         отдельный процесс System32_cmd_lock.exe: экран блокировки и оверлей чата
  discovery.py       UDP-ответчик обнаружения
  updater.py         GitHub Releases: выбор релиза, загрузка, проверка, staging (3 exe)
  updater_main.py    отдельный процесс-обновлятор (замена файлов + откат + health-check)
  win32/native.py    ctypes-обёртки Win32 (процессы, окна, NtSuspendProcess, иконки, ввод, панель задач)
  win32/apps.py      перечисление пользовательских приложений и группировка helper-процессов
  win32/freezer.py   менеджер заморозки v2 (suspend originals + reject launches + single-flight)
  win32/play.py      запуск Roblox Player и восстановление окон
  autostart.py       HKCU Run
  embedded_keys.py   встроенный публичный ключ обновлений и LINK_SECRET_B64 (генерируется сборкой)
  config.py, protocol.py, version.py, logging_setup.py
```

## ByeByeDima Lock: как это работает

1. Телефон вызывает `POST /api/v1/lock/schedule {start_delay_sec, duration_sec, pin}`. Служба сохраняет расписание в SQLite (`kv.lock_state`), а хэш PIN — PBKDF2-HMAC-SHA256.
2. Когда наступает время, служба запускает отдельный процесс `System32_cmd_lock.exe --mode lock`. Он рисует полноэкранное topmost-окно на весь виртуальный экран: градиентный фон, анимированный заголовок «Дима, пора спать...», обратный отсчёт, экранная клавиатура PIN и поле для аварийного кода. Панель задач скрывается и удерживается скрытой; хук клавиатуры блокирует Win, Alt+Tab, Alt+Esc, Ctrl+Esc, Alt+F4, Ctrl+Shift+Esc.
3. **Ctrl+Alt+Del, экран безопасности Windows, диспетчер задач и восстановление системы не блокируются** — это осознанная защита от полной блокировки компьютера.
4. Выходы: PIN родителя, аварийный код из `RECOVERY.txt` (нормализуется без учёта регистра/дефисов), кнопка в приложении (`POST /lock/cancel`), окончание расписания, `System32_cmd.exe --emergency-unlock`, `--stop`/`--uninstall`. После 5 неверных PIN за 120 с ввод блокируется на 30 с.
5. Если UI блокировки падает более 8 раз за 60 с (или служба недоступна дольше 45 с), срабатывает fail-safe: блокировка снимается (`reason: failsafe_unlock`), панель задач возвращается.
6. Расписание переживает перезагрузку: при следующем запуске служба видит активное расписание в SQLite и снова включает блокировку. При завершении сеанса Windows ограничения приложений снимаются, но расписание блокировки сохраняется.

## Заморозка v2: что именно происходит

1. Приложение на ПК — группа процессов с одним exe (плюс дочерние helper-процессы без собственных окон, например `steamwebhelper.exe` у Steam). `id` = SHA-1 от пути exe.
2. Заморозка запоминает **только** исходные процессы и их окна: окна скрываются, процессы приостанавливаются `NtSuspendProcess`. Исходные процессы никогда не завершаются.
3. Наблюдатель каждые 100 мс ищет новые процессы замороженных приложений. Любой процесс, созданный после момента заморозки, считается попыткой запуска: его окна скрываются, а сам он немедленно завершается `TerminateProcess` и учитывается в `rejected_launches`. Такие процессы **не приостанавливаются и не ставятся в очередь**, поэтому разморозка не открывает десятки окон.
4. Разморозка возобновляет только записанные исходные процессы и возвращает их окна; **ничего не запускается**. Повторный запуск приложения после разморозки — обычное новое действие пользователя.
5. На приложение действует single-flight: одновременные запросы получают `409 operation_in_progress`; повторные запросы идемпотентны. Статусы: `active`, `frozen`, `unfreezing`, `error`.
6. Все ограничения снимаются при разморозке, `--stop`, `--uninstall`, завершении сеанса Windows и перед обновлением.

## Сборка

Требования: Windows 10/11 x64, Python 3.12, Inno Setup 6 (`ISCC.exe`; при отсутствии установщик пропускается).

```powershell
cd ByeByeDima_PC
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe tools\build.py --repo <логин>/ByeByeDima   # --repo вшивает репозиторий обновлений
```

`--repo` (или переменная `BYEBYEDIMA_REPO`) задаёт GitHub-репозиторий по умолчанию, который вшивается в `embedded_keys.py` как `DEFAULT_UPDATE_REPO`. Если в `config.json` остался плейсхолдер `OWNER/ByeByeDima`, служба автоматически использует вшитый репозиторий; явный `update.repo` в `config.json` и переменная `BYEBYEDIMA_UPDATE_REPO` имеют приоритет. Без `--repo` вшивается плейсхолдер (обновления сообщат «Репозиторий обновлений не настроен»).

Результат:
* `build_out\dist\System32_cmd.exe` (~20 МБ, onefile, GUI-подсистема);
* `build_out\dist\System32_cmd_updater.exe` (~12 МБ);
* `build_out\dist\System32_cmd_lock.exe` (~23 МБ, tkinter + Pillow + шрифт Manrope);
* `build_out\dist\ByeByeDima_PC-<версия>-win64.zip` — пакет для автообновления (3 exe);
* `..\dist\ByeByeDima_PC_Setup_<версия>.exe` — установщик.

Публичный ключ проверки обновлений берётся из `..\keys\update_signing_public.pem`, общий секрет устройства — из `..\keys\link_secret.txt` (создаются `tools/gen_update_keys.py` в корне проекта); оба автоматически вшиваются в `embedded_keys.py` при сборке.

## Тесты

```powershell
$env:PYTHONPATH="tests;src;..\tools"
.venv\Scripts\python.exe -m pytest tests -q
```

* `tests/test_unit.py` — SemVer, подписи, манифест, allowlist URL, HMAC-связка устройств, PBKDF2, восстановление кода, single-flight заморозки, классификация экранного времени, состояние ByeByeDima Lock и персистентность после перезапуска.
* `tests/test_integration.py` — реальный процесс сервера: автосопряжение без диалога (HMAC + отказ + rate-limit), UDP discovery, API расписания блокировки, сохранение расписания после аварийного перезапуска, заморозка v2 (12 попыток запуска немедленно завершаются, разморозка ничего не запускает), аварийное снятие при остановке, Roblox (fake exe: запуск, сворачивание окон, восстановление без закрытия; отсутствие Roblox), чат, обновление без репозитория, control-канал.
* `tests/test_screentime.py` — реальный учёт экранного времени: переднее окно, имитация ввода, простой после порога, отчёты по всем периодам.
* `tests/test_lock_e2e.py` — **реальный** полноэкранный `System32_cmd_lock.exe`: расписание, покрытие экрана, скрытие панели задач, чат (8 сообщений, статусы, непересекающиеся позиции, обход клавиатуры), хук Alt+Tab, неверный/верный PIN с экранной клавиатуры, автоматическое снятие по времени, отмена с телефона, `--emergency-unlock`, fail-safe при crash-loop, офлайн-аварийное снятие.
* `tests/test_update_e2e.py` — сборка версии 2.1.0, mock GitHub Releases, автообновление установленной копии 2.0.0→2.1.0 (3 exe), сохранение сопряжения и настроек, отклонение плохой подписи и неполного пакета, откат при нерабочем новом exe.

Для реальных UI-тестов нужен интерактивный рабочий стол; их можно отключить переменными `BBD_SKIP_PLAY=1`, `BBD_SKIP_LOCK_UI=1`.
