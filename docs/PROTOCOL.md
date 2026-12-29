# ByeByeDima — протокол взаимодействия PC ↔ Mobile (v2.3.0, API v2)

## 1. Сеть и обнаружение

| Компонент | Порт / протокол | Назначение |
|---|---|---|
| UDP discovery | `47821/udp` | Обнаружение ПК в локальной сети (broadcast) |
| HTTPS API | `47822/tcp` | Управление компьютером (TLS 1.2/1.3, JSON) |
| Loopback control | `127.0.0.1:<эфемерный>` | Локальные команды CLI и канал `WinSysHostUI.exe`; токен в `runtime.json` |

### UDP discovery

Запрос телефона: `{ "app": "bye_bye_dima", "type": "discover", "v": 1, "nonce": "<random>" }`.

Ответ ПК (unicast отправителю):

```json
{
  "app": "bye_bye_dima", "type": "offer", "v": 1, "nonce": "<echo>",
  "pc_id": "<uuid>", "name": "<hostname>", "port": 47822,
  "tls_fp": "<sha256 hex сертификата TLS>", "version": "2.0.0", "api": 2,
  "auto_pair": true, "product": "ByeByeDima"
}
```

## 2. Транспорт и доверие

* ПК при первом запуске генерирует постоянный самоподписанный сертификат **ECDSA P-256** (`%LOCALAPPDATA%\WinSysHost\tls\cert.pem`).
* После автоматического сопряжения телефон **пинит** сертификат по SHA-256 (`X509TrustManager`); подключение к другому сертификату невозможно (`tls_mismatch`).
* Каждое сопряжённое устройство получает случайный bearer-токен (256 бит). На ПК хранится только его `SHA-256(token)` в `devices.json`.
* Все защищённые запросы: `Authorization: Bearer <token>`.
* Мутирующие команды: `X-Request-Id: <uuid>` — ПК кэширует ответ, повторная отправка не выполняет команду второй раз.
* Ответы: успех `{"ok": true, "result": {...}}`, ошибка `{"ok": false, "error": {"code": "...", "message": "..."}}`.

## 3. Автоматическое сопряжение (без подтверждения на ПК)

Обе программы собираются с одним и тем же 256-битным секретом устройства (`keys/link_secret.txt`, в ПК — `embedded_keys.LINK_SECRET_B64`, в Android — `BuildConfig.LINK_SECRET_B64`). Секрет не передаётся по сети.

1. **Идентификация ПК.** Телефон вызывает `GET /api/v1/ping?nonce=<nonce>` без авторизации и видит сертификат TLS в рукопожатии (отпечаток `tls_fp`). ПК возвращает:

```json
{
  "app": "WinSysHost", "product": "ByeByeDima", "api": 2, "version": "2.3.0",
  "pc_id": "<uuid>", "name": "<hostname>", "auto_pair": true, "pair_protocol": 2,
  "nonce": "<echo>", "proof": "<hex>"
}
```

`proof = HMAC-SHA256(link_secret, "bbd-ping-v2|{nonce}|{tls_fp}|{pc_id}")`.

Телефон проверяет `proof`, вычислив его со своим секретом и **наблюдаемым** отпечатком сертификата. Совпадение доказывает, что ПК знает секрет, а сертификат не подменён. При наличии discovery-offer дополнительно сверяются `tls_fp` и `pc_id`.

2. **Регистрация устройства.** Телефон вызывает `POST /api/v1/pair/auto` (без токена):

```json
{
  "device_id": "<uuid>", "device_name": "Pixel 9",
  "nonce": "<nonce>", "proof": "<hex>"
}
```

`proof = HMAC-SHA256(link_secret, "bbd-pair-v2|{device_id}|{pc_id}|{tls_fp}|{nonce}")`.

3. ПК проверяет `proof` (сравнение за постоянное время), при успехе регистрирует устройство и возвращает `{"token", "device_id", "pc_name", "pc_version", "pc_id", "tls_fp", "api": 2}`. **Никаких окон и подтверждений на ПК не показывается.**
4. Телефон сохраняет `token + tls_fp + host + port`. При последующем `401 unauthorized` (например, после переустановки ПК) `ConnectionManager` автоматически выполняет повторное сопряжение с тем же `pc_id`/`tls_fp`; при смене сертификата требуется подключить компьютер заново.
5. Ошибки: `pairing_denied` (403, неверный `proof`), `invalid_request` (400), `pairing_rate_limited` (429: 8 неудач за 10 минут → блокировка IP на 5 минут). Старый `POST /api/v1/pair/request` отвечает `410 pairing_removed`.

## 4. Эндпоинты

| Метод | Путь | Авторизация | Описание |
|---|---|---|---|
| GET | `/api/v1/ping?nonce=` | нет | Сведения о ПК; с `nonce` — HMAC-подтверждение подлинности |
| POST | `/api/v1/pair/auto` | нет | Автоматическое сопряжение по HMAC-подтверждению устройства |
| POST | `/api/v1/pair/request` | нет | Удалён в v2 → `410 pairing_removed` |
| GET | `/api/v1/info` | да | Имя, версия, `api_version`, `locked`, `frozen_count`, `play_active`, `lock_state`, `tls_fp_short` |
| GET | `/api/v1/state` | да | `pc_version`, `locked`, `workstation_locked`, `frozen`, `play_active`, `play`, `lock`, `server_time` |
| GET | `/api/v1/apps?include_icons=1` | да | Пользовательские приложения с иконками и статусами |
| POST | `/api/v1/apps/{id}/freeze` | да | `{"frozen": true\|false}` — заморозить/разморозить (single-flight) |
| POST | `/api/v1/play` | да | Roblox: `{"mode":"launch"}` / `{"mode":"place","place":"..."}` / `{"mode":"account_place","username":"..."}`; свернуть остальные окна |
| GET | `/api/v1/play/profile` | да | Сохранённый на ПК профиль Roblox: `{username, place}` |
| POST | `/api/v1/play/restore` | да | Вернуть свёрнутые окна; Roblox остаётся открыт |
| GET | `/api/v1/screamers` | да | 12 вариантов скримеров (`id`, `name`, `duration_sec`) и `active` |
| POST | `/api/v1/screamers/trigger` | да | `{"id": "..."}` — скример на весь экран + звук ПК на максимум |
| GET | `/api/v1/lock/state` | да | Состояние ByeByeDima Lock |
| POST | `/api/v1/lock/schedule` | да | `{"start_delay_sec", "duration_sec", "pin"}` — создать/заменить расписание |
| POST | `/api/v1/lock/cancel` | да | Отменить расписание или снять активную блокировку с телефона |
| POST | `/api/v1/sleep` | — | Удалён в v1.0 → `410 gone` |
| GET | `/api/v1/chat/messages?limit=&since=` | да | История сообщений (хронологически) со статусами |
| POST | `/api/v1/chat/messages` | да | Сообщение на экран ПК / блокировки: текст, стикер или фото |
| GET | `/api/v1/chat/media/{id}` | да | Бинарное фото сообщения (`image/jpeg`, `image/png`, `image/webp`) |
| GET | `/api/v1/chat/settings` | да | Настройки чата: TTL по умолчанию, лимиты, список стикеров |
| POST | `/api/v1/chat/settings` | да | `{"ttl_sec"}` — сохранить TTL по умолчанию на ПК |
| GET | `/api/v1/screentime/report?period=&from=&to=` | да | Статистика экранного времени, приложений и графиков |
| POST | `/api/v1/update/check` | да | Проверить обновление ПК через GitHub Releases |
| POST | `/api/v1/update/apply` | да | Запустить фоновое обновление ПК |
| GET | `/api/v1/update/status` | да | `{state, progress, version, error, code}` |

### Приложения и заморозка v2

`GET /apps` возвращает элементы:

```json
{
  "id": "497477dfb16d", "name": "Roblox", "exe": "RobloxPlayerBeta.exe",
  "icon": "<base64 png>", "icon_mime": "image/png",
  "pids": [2452, 4776], "frozen": true, "status": "frozen",
  "title": "...", "frozen_app_id": "497477dfb16d",
  "rejected_launches": 4, "error": null
}
```

* `status`: `active` | `frozen` | `unfreezing` | `error`.
* Заморозка приостанавливает **только исходные** процессы, скрывает их окна и запоминает их. Наблюдатель (интервал 100 мс) считает любой новый процесс того же приложения попыткой запуска: скрывает окна и немедленно завершает процесс (`TerminateProcess`). Попытки запуска **никогда не приостанавливаются и не ставятся в очередь**, поэтому после разморозки не открывается «пачка» окон.
* Разморозка возобновляет только записанные исходные процессы и восстанавливает их окна; ничего не запускает.
* Одновременно с приложением выполняется только одна операция: повторный запрос во время операции получает `409 operation_in_progress`. Повторный `{"frozen": true}` для уже замороженного приложения идемпотентен (`changed: false`).
* Защищённые процессы (`WinSysHost.exe`, `WinSysHostUI.exe`, оболочка, антивирусы, `WindowsApps`) никогда не показываются и не замораживаются.
* Ошибки: `app_not_found` (404), `protected_app` (403), `access_denied` (403, приложение запущено от администратора), `operation_in_progress` (409), `freeze_failed` (500).

### ByeByeDima Lock

`GET /lock/state` (и поле `lock` в `/state`):

```json
{
  "state": "scheduled", "schedule_id": "<uuid>",
  "start_at": 1798476000.0, "end_at": 1798479600.0,
  "until_start_sec": 600.0, "remaining_sec": 3600.0,
  "locked": false, "pin_len": 4, "reason": null,
  "server_time": 1798475400.0, "recovery_available": true, "message_ttl_sec": 120.0
}
```

`state`: `idle` | `scheduled` | `locked` | `finished` | `cancelled`. `reason` для `finished`: `unlocked_pin`, `unlocked_recovery`, `cancelled_by_phone`, `cancelled_by_control`, `emergency_owner`, `failsafe_unlock`, `service_stop`, `finished` (истекло время).

`POST /lock/schedule`:

```json
{ "start_delay_sec": 600, "duration_sec": 3600, "pin": "1234" }
```

* `start_delay_sec`: 0..604800 (0 — блокировка сразу); `duration_sec`: 5..86400 (блокировка всегда конечна); `pin`: 4–6 цифр (хранится как PBKDF2-HMAC-SHA256, 120 000 итераций, случайная соль). Публичное состояние никогда не содержит хэш/соль.
* Если блокировка уже активна (`locked`) — `409 lock_active`. Запланированную блокировку можно заменить новым расписанием.
* Ошибки: `invalid_request`, `invalid_schedule`, `invalid_pin`, `lock_active`.

`POST /lock/cancel` — отменяет запланированную блокировку или снимает активную (`finished`, `reason=cancelled_by_phone`).

**Исполнение на ПК.** Служба `WinSysHost.exe` хранит расписание в SQLite (`kv.lock_state`) и запускает отдельный процесс `WinSysHostUI.exe --mode lock`. Экран блокировки:
* полноэкранное topmost-окно на весь виртуальный экран в стиле «ночной стол»: тёмный фон с мерцающими звёздами и полумесяцем, серифный заголовок «Пора спать.» (Playfair Display, кириллица), круговая шкала с 60 делениями, янтарная дуга прогресса и бегущая метка, крупный табличный обратный отсчёт (Manrope), PIN-панель с круглыми клавишами; сообщения чата — текст, стикеры и фото — появляются как отдельные карточки поверх фона;
* скрывает панель задач и не даёт переключиться (хук клавиатуры блокирует Win, Alt+Tab, Alt+Esc, Ctrl+Esc, Alt+F4, Ctrl+Shift+Esc); **не блокирует Ctrl+Alt+Del, экран безопасности Windows и восстановление системы**;
* экранная клавиатура PIN + ввод с физической клавиатуры (PIN или аварийный код владельца из `RECOVERY.txt`, нормализуется без учёта регистра и дефисов);
* 5 неверных попыток за 120 с → блокировка ввода на 30 с;
* переживает перезагрузку: при следующем запуске служба видит активное расписание в SQLite и снова включает блокировку;
* аварийные выходы: PIN, код из `RECOVERY.txt`, команда с телефона, окончание расписания, `WinSysHost.exe --emergency-unlock` (онлайн или офлайн), `--stop`/`--uninstall`;
* fail-safe: если UI блокировки падает более 8 раз за 60 с (или служба недоступна дольше 45 с), блокировка снимается автоматически (`failsafe_unlock`), чтобы владелец никогда не остался заперт.

**Loopback-канал для `WinSysHostUI.exe`** (заголовок `X-Control-Token` из `runtime.json`): `GET /lock/ui-state`, `GET /lock/state`, `POST /lock/ui-unlock {secret}`, `POST /lock/ui-shown {ids}`, `POST /lock/emergency-unlock`, `POST /lock/cancel`, `POST /stop`, `POST /uninstall`, `GET /status`.

### Чат (v2.1: текст, стикеры, фото, настраиваемый TTL)

`POST /chat/messages` принимает один объект:

```json
{ "kind": "text", "text": "Дима, ложись спать!", "text_scale": 1.2, "ttl_sec": 120 }
{ "kind": "sticker", "sticker": "moon", "text": "Спокойной ночи", "ttl_sec": 300 }
{ "kind": "photo", "image_base64": "<jpeg/png/webp>", "text": "Подпись", "text_scale": 1.0, "ttl_sec": 60 }
```

* `kind`: `text` (по умолчанию) | `sticker` | `photo`.
* `text`: обрезается по краям, 0..600 символов; для `text` — обязательно, для `sticker`/`photo` — необязательная подпись.
* `sticker`: одно из `moon`, `zzz`, `no_phone`, `alarm`, `heart`, `star`, `cloud`, `lamp` (общий набор `tools/make_stickers.py`: `ByeByeDima_PC/assets/stickers/*.png` и `res/drawable-nodpi/sticker_*.png`).
* `photo`: `image_base64` (можно с префиксом `data:image/...;base64,`), после декодирования до 2,4 МБ; проверяется сигнатура JPEG/PNG/WebP. Файл хранится в `<data_dir>/chat_media/<id>.<ext>`, отдаётся только с авторизацией по `GET /chat/media/{id}` (без JSON-обёртки). Из истории фото доступно по `image_url`.
* `text_scale`: 0.6..1.8 (по умолчанию 1.0) — размер текста относительно экрана ПК. На экране блокировки базовый кегль = 5% меньшей стороны экрана × `text_scale`; подписи к стикерам/фото — 3.4% × `text_scale`.
* `ttl_sec`: 5..86400 (по умолчанию — сохранённый на ПК TTL из `/chat/settings`, изначально 120 с). У каждого сообщения свой срок жизни; TTL хранится в БД (`chat_messages.ttl_sec`).
* `id` — 32 hex; `delivered_at = created_at`; `status: "delivered"`.
* `GET /chat/settings` → `{ttl_sec, ttl_min, ttl_max, text_scale_min, text_scale_max, stickers}`. `POST /chat/settings {"ttl_sec": N}` сохраняет TTL по умолчанию в `kv.chat_ttl_sec`; это значение также в `message_ttl_sec` у `/lock/state` и `/lock/ui-state`.
* Когда процесс отображения реально создал окно сообщения, он отправляет `POST /lock/ui-shown {ids}` → `shown_at` заполняется, `status: "shown"`.
* Вне активной блокировки сообщения показывает topmost-оверлей `WinSysHostUI.exe --mode messages` (прозрачное окно на сообщение). Во время активной блокировки сообщения рисует основной экран блокировки: тёмный «ночной» фон, круглая шкала-таймер, PIN-панель; текст/стикеры/фото размещаются в колонках слева и справа от PIN-панели, не перекрывая её и друг друга; у каждого сообщения собственный TTL и плавное появление/исчезновение.
* `GET /chat/messages?limit=200&since=<unix>` возвращает сообщения в хронологическом порядке: `{id, kind, text, sticker, text_scale, ttl_sec, has_image, image_url, created_at, delivered_at, shown_at, status, image_url}`; старые текстовые клиенты читают `text`/`status`/`ttl_sec`.
* Миграция v2.0.0 → v2.1: при открытии SQLite-базы колонки `kind, sticker, media_file, text_scale, ttl_sec` добавляются в существующую `chat_messages` автоматически (старые сообщения получают `kind='text'`, `ttl_sec=120`).
* Ошибки: `invalid_request` (400), `invalid_ttl` (400), `not_found` (404), `unauthorized` (401).

### Roblox: выбор входа / плейс аккаунта (v2.2)

`GET /play/profile` → `{"username": "Nick", "place": "https://www.roblox.com/games/..."}` (хранится в `kv.roblox_profile`).

`POST /play`:

```json
{ "mode": "launch", "username": "Nick" }
{ "mode": "place", "username": "Nick", "place": "https://www.roblox.com/games/920587237/Adopt-Me" }
{ "mode": "account_place", "username": "Nick" }
```

* `mode` по умолчанию `launch` (совместимость с 2.0/2.1): обычный запуск Roblox Player; вход в аккаунт выполняет сам Roblox (сохранённая сессия на ПК). `username` сохраняется в профиль.
* `place`: ID плейса берётся из ссылки `roblox.com/games/<id>/...`, `roblox.com/games/start?placeId=<id>`, `roblox://...placeId=<id>`, `roblox-player:...+placeId=<id>` или простого числа. Если `place` не передан, используется сохранённый в профиле. Плейс должен содержать 4–20 цифр, иначе `400 place_required`. ПК запускает `RobloxPlayerBeta.exe "roblox://experiences/start?placeId=<id>"` (или протокол `roblox://`, если exe не найден) — без браузера.
* `account_place`: ник 3–20 символов `[A-Za-z0-9_]` (`400 invalid_username`), иначе `400 username_required`. ПК вызывает публичные API Roblox: `POST https://users.roblox.com/v1/usernames/users` (`{"usernames":[nick],"excludeBannedUsers":false}`), затем `GET https://games.roblox.com/v2/users/{userId}/games?accessFilter=Public&limit=10&sortOrder=Desc`, берёт первый публичный плейс (`rootPlace.id`). Ошибки: `404 roblox_user_not_found`, `404 roblox_no_places`, `502 roblox_lookup_failed`. Найденные `username` (канонический) и `place_id` сохраняются в профиль; ПК сразу подключается к плейсу.
* Ответ: прежние поля (`playing, app, exe, method, foreground, minimized, total_minimized`) + `mode, username, place_id, place_name`; для `place`/`account_place` также `launch_url`.
* Базовые URL API можно подменить для тестов: `BYEBYEDIMA_ROBLOX_USERS_API`, `BYEBYEDIMA_ROBLOX_GAMES_API`.

### Скримеры (v2.2, расширено в 2.3)

`GET /screamers` → `{"items": [{"id":"red_eyes","name":"Красные глаза","duration_sec":3.4,"source":"generated"}, ...], "active": false, "last": null}`. Всего **24** варианта:

* 12 сгенерированных (`source: "generated"`, id без префикса): `red_eyes, grin, skull, ghost, doll, clown, static, maw, shadow, glitch, banshee, abyss`;
* 12 скачанных из интернета (`source: "internet"`, id `net_*`): `net_orlok, net_phantom, net_caligari, net_haxan, net_scream, net_ghost_photo, net_goya, net_nightmare, net_demon, net_skull, net_clown, net_zombies`.

`POST /screamers/trigger` → `{"id": "skull"}`:

* Неизвестный id → `404 screamer_not_found`; отсутствие `WinSysHostUI.exe` → `503 screamer_unavailable`.
* Служба запускает отдельный процесс `WinSysHostUI.exe --mode screamer --id <id> --data-dir ...` (предыдущий скример останавливается, два одновременно не работают). Ответ: `{id, name, duration_sec, source, started_at, volume_max: true, fullscreen: true, pid}`; `screamer_active` есть в `/info` и `/state`.
* Процесс скримера: сохраняет текущую громкость, переводит основной аудиовыход Windows в 100 % и снимает mute (Win32 Core Audio, `IAudioEndpointVolume`), проигрывает WAV (44.1 кГц, моно) и показывает topmost-окно на весь виртуальный экран: кадры `assets/screamers/<id>.jpg` с зумом, инверсией, красной вспышкой, дрожанием и стробом; через `duration_sec` (2.8–4.2 с) звук останавливается, громкость и mute восстанавливаются, окно закрывается. `Esc` или клик закрывают досрочно. Файл-маркер `<data_dir>/screamer_active.json` (`expires_at`) не даёт экрану блокировки перехватывать фокус у скримера.
* В тестовом режиме (`BYEBYEDIMA_TEST_MODE=1` сервиса) дочернему процессу передаётся `BYEBYEDIMA_SCREAMER_TEST=1`: длительность укорачивается до 1,5 с, звук и изменение громкости пропускаются (окно и маркер реальные).
* 12 собственных ассетов генерируются `tools/make_screamers.py` + `tools/scream_synth.py` (формантный синтез крика, без внешних файлов). 12 интернет-ассетов скачиваются и обрабатываются `tools/fetch_internet_screamers.py` (Wikimedia Commons PD/CC0 + OpenGameArt CC0; источники — `docs/SCREAMER_SOURCES.md`). Мобильные превью — `res/drawable-nodpi/screamer_<id>.jpg`.

### Экранное время

`GET /screentime/report?period=today` — периоды: `today`, `yesterday`, `7d`, `30d`, `this_month`, `last_month`, `this_year`, `last_year`, `all`, `custom` (с `from`/`to` в Unix-секундах). Неизвестный период → `400 invalid_period`.

Учёт ведётся локально в SQLite (`usage_segments`, `apps`, `launch_events`) с дискретизацией 1 с:
* `locked` — рабочая станция Windows заблокирована или активна блокировка ByeByeDima Lock (**в статистику не входит**);
* `idle` — нет ввода с клавиатуры/мыши ≥ 60 с (`BYEBYEDIMA_IDLE_THRESHOLD_SEC` для тестов);
* `app` — на переднем плане отслеживаемое пользовательское приложение (время засчитывается только приложению на переднем плане);
* `shell` — пользователь активен, но на переднем плане рабочий стол/оболочка/системное окно.
* Запуск засчитывается, когда группа приложений появляется впервые (первичное сканирование при старте службы не считается запусками).
* Сегменты сбрасываются на диск не реже раза в ~8 с, при смене состояния и при остановке службы, поэтому статистика переживает перезагрузку.

Ответ:

```json
{
  "period": "today", "from": 1798470000.0, "to": 1798475400.0,
  "prev_from": 1798464600.0, "prev_to": 1798470000.0,
  "server_time": 1798475400.0,
  "summary": {
    "total_seconds": 5400, "active_seconds": 4800, "idle_seconds": 600,
    "app_seconds": 4200, "shell_seconds": 600, "locked_seconds": 1800,
    "launches": 14,
    "top_app": {"id": "...", "name": "Roblox", "seconds": 2400, "icon": "<base64|null>"},
    "avg_per_day_seconds": 5400, "change_percent": 12.5,
    "prev_total_seconds": 4800, "days": 1
  },
  "apps": [
    {"id": "...", "name": "Roblox", "exe": "RobloxPlayerBeta.exe", "icon": "<base64|null>",
     "seconds": 2400, "percent": 57.1, "launches": 3}
  ],
  "charts": {
    "granularity": "day",
    "series": [{"key": "2026-12-28", "label": "28.12", "start": 1798470000.0, "end": 1798475400.0,
                "total_seconds": 5400, "active_seconds": 4800, "idle_seconds": 600,
                "app_seconds": 4200, "current": true}],
    "weekly": [ /* 8 недель */ ], "monthly": [ /* 6 месяцев */ ], "yearly": [ /* 5 лет */ ]
  }
}
```

`total_seconds = active_seconds + idle_seconds`, `active_seconds = app_seconds + shell_seconds`. `change_percent` сравнивает с предыдущим периодом такой же длины; `null`, если предыдущих данных нет. `series` — точки выбранного периода (дни / месяцы / годы), `weekly`/`monthly`/`yearly` — сравнительные ряды для графиков.

### Roblox (Play)

`POST /play`:

```json
{ "playing": true, "app": "Roblox", "exe": "C:\\Users\\...\\RobloxPlayerBeta.exe",
  "method": "exe", "foreground": true, "minimized": 2, "total_minimized": 2 }
```

* Поиск установленного клиента: тестовый override `BYEBYEDIMA_ROBLOX_EXE`, затем зарегистрированные обработчики `roblox-player`/`roblox`, затем `%LOCALAPPDATA%\Roblox\Versions\*\RobloxPlayerBeta.exe` и `Program Files\Roblox\...`. Браузеры исключены.
* Клиент запускается напрямую; служба ждёт появления его окна до 25 с, сворачивает остальные обычные пользовательские окна и выводит Roblox на передний план.
* Ошибки: `roblox_not_installed` (404, Roblox Player не установлен), `roblox_launch_failed` (502), `roblox_window_not_found` (504/404 — окно не появилось).
* `POST /play/restore` → `{ "restored": N, "playing": false }`; Roblox не закрывается.

### Обновления (v2.3: новые имена + миграция)

`POST /update/check` → `{configured, available, current_version, latest_version, release_tag, notes, published_at, size}` либо `update_check_failed` (502). `POST /update/apply` → `{ "accepted": true, "state": "checking" }`. `GET /update/status` → `{state, progress, version, error, code}`.

`state`: `idle` | `checking` | `downloading` | `verifying` | `installing` | `failed`. Пакет обновления ПК v2.3.0 содержит **три** exe: `WinSysHost.exe`, `WinSysHostUpd.exe`, `WinSysHostUI.exe`. Внутри ZIP 2.3.0 записи названы по-старому (`System32_cmd*.exe`) только для совместимости с обновлятором 2.2.0; обновлятор 2.3.0+ распаковывает их сразу в `WinSysHost*`. После `installing` ПК заменяет файлы, перезапускается и снова появляется в сети; при ошибке откатывается на предыдущую версию; настройки, сопряжение и TLS-сертификат сохраняются. При обновлении с 2.2.0 новый код переносит файлы в `Programs\WinSysHost`, данные — в `%LOCALAPPDATA%\WinSysHost`, переписывает автозагрузку/задачу/удаление и удаляет старые exe и папки.

## 5. Коды ошибок

| Код | HTTP | Значение |
|---|---|---|
| `unauthorized` | 401 | Токен отсутствует/недействителен |
| `invalid_request`, `invalid_json` | 400 | Некорректный запрос |
| `not_found` | 404 | Маршрут не найден |
| `payload_too_large` | 413 | Тело > 256 КБ |
| `pairing_denied` | 403 | Неверный ключ устройства (HMAC) |
| `pairing_rate_limited` | 429 | >8 неудачных попыток за 10 минут |
| `pairing_removed` / `gone` | 410 | Удалённые эндпоинты v1 (`/pair/request`, `/sleep`) |
| `invalid_schedule` / `invalid_pin` / `lock_active` | 400 / 400 / 409 | Ошибки расписания ByeByeDima Lock |
| `operation_in_progress` | 409 | Операция с приложением уже выполняется |
| `protected_app` / `access_denied` | 403 | Запрещённое приложение / недостаточно прав |
| `app_not_found` | 404 | Приложение не запущено |
| `freeze_failed` | 500 | Не удалось приостановить приложение |
| `roblox_not_installed` | 404 | Roblox Player не установлен |
| `roblox_launch_failed` | 502 | Не удалось запустить клиент Roblox |
| `roblox_window_not_found` | 504 | Окно Roblox не появилось за 25 с |
| `invalid_period` | 400 | Неизвестный период статистики |
| `update_not_configured` | 400 | Репозиторий обновлений не настроен |
| `update_not_available` | 409 | Обновление не требуется |
| `update_not_supported` | 409 | Автообновление доступно только установленной сборке |
| `update_check_failed` | 502 | Ошибка обращения к GitHub |
| `internal_error` | 500 | Внутренняя ошибка (подробности в логе ПК) |

## 6. Формат `RELEASE.json`

Один репозиторий GitHub, независимые каналы с префиксами тегов `pc-v<version>` и `mobile-v<version>`. В каждый Release прикрепляются `RELEASE.json` и один артефакт (`ByeByeDima_PC-<version>-win64.zip` с тремя exe или `ByeByeDima_Mobile_<version>.apk`).

```json
{
  "schema": 1,
  "channel": "pc",
  "version": "2.0.0",
  "tag": "pc-v2.0.0",
  "published_at": "2026-12-28T12:00:00Z",
  "notes": "Что нового...",
  "assets": {
    "pc": {
      "name": "ByeByeDima_PC-2.0.0-win64.zip",
      "url": "https://github.com/<owner>/<repo>/releases/download/pc-v2.0.0/ByeByeDima_PC-2.0.0-win64.zip",
      "size": 56000000,
      "sha256": "<64 hex>",
      "sig": "<base64 DER ECDSA P-256 SHA-256 подписи файла>",
      "signature_algorithm": "ECDSA-P256-SHA256"
    }
  }
}
```

* Для Android: `"channel": "mobile"`, ключ `"assets": {"mobile": {...apk...}}`.
* Подпись — ECDSA P-256 над SHA-256 всего файла (эквивалентно `SHA256withECDSA`). Публичный ключ встроен в обе программы.
* Разрешённые хосты загрузки: `github.com`, `api.github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`, `github-releases.githubusercontent.com` (только HTTPS). Локальные HTTP-хосты (`127.0.0.1`, `localhost`, `10.0.2.2`) разрешены только если `api_base` сам локальный (тестовый режим).
* Выбор релиза: среди `releases` берётся самый высокий SemVer с нужным префиксом тега, не draft/prerelease, с валидным `RELEASE.json`.
