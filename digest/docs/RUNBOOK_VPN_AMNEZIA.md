# RUNBOOK: Amnezia VPN (XRay primary + AmneziaWG 2.0 backup)

Документ описывает, как Hermes управляет VPN-подключениями через XRay
(основной протокол) и AmneziaWG 2.0 (резервный) на одной машине с GUI
AmneziaVPN.

WireGuard (классический wg-quick) больше не используется и удалён из
пайплайна — все упоминания ниже относятся только к Amnezia-семейству.

## 1. Архитектура

```
+------------------------------+        +------------------------------+
| digest cron / web_render     |        | Hermes CLI / topic_brief     |
+--------------+---------------+        +--------------+---------------+
               |                                       |
               v                                       v
        +------+---------------------------------------+------+
        |          digest/scripts/vpn_controller.py           |
        |  prefer=auto: external_amnezia_gui ▶ XRay ▶ AWG     |
        +-----+--------------+-----------------+--------------+
              |              |                 |
              v              v                 v
   AmneziaVPN GUI    xray run -config    sudo -n awg-quick up
   socks5 :10808     <slug>.json         <slug>.conf
   (full-tun TUN)    SOCKS5/HTTP loopback AmneziaWG 2.0 TUN
              \              \              /
               \              \            /
                +-> runtime/vpn_proxy.json  (читают web_render и collect)
```

`prefer=auto` (значение по умолчанию) идёт по цепочке трёх backend-ов:

1. **`external_amnezia_gui`** — если AmneziaVPN GUI **уже работает** на
   машине, он держит SOCKS5 на `127.0.0.1:10808`. Hermes использует его
   как готовый прокси; собственный xray не запускается, конфликт на
   портах исключён.
2. **`xray` (self-managed)** — если GUI не запущен, Hermes сам поднимает
   `xray run -config <slug>.json` со стандартными inbound 10808/10809.
3. **`awg` (fallback)** — если оба XRay-пути не дали зелёный probe,
   поднимается AmneziaWG 2.0 через `awg-quick`.

Состояние всегда отражено в `digest/runtime/vpn_proxy.json` и
`digest/runtime/vpn_state.json`.

## 2. Установка инструментов

Первая часть требует sudo и выполняется однократно.

### 2.1. xray-core

```bash
sudo bash -c "$(curl -L https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
xray version
```

Hermes запускает xray от своего пользователя — systemd-юнит `xray.service`,
который ставит инсталлер, отключаем (Hermes сам управляет процессами):

```bash
sudo systemctl disable --now xray.service || true
```

Бинарь остаётся в `/usr/local/bin/xray` и используется напрямую.

### 2.2. amneziawg-tools и amneziawg-go

На Ubuntu 24.04 / Linux Mint 22 предпочтителен PPA от Amnezia:

```bash
sudo add-apt-repository ppa:amnezia/ppa
sudo apt update
sudo apt install amneziawg-dkms amneziawg-tools
```

Если PPA недоступен в регионе, используем сборку из исходников:

```bash
git clone https://github.com/amnezia-vpn/amneziawg-tools /tmp/awg-tools
cd /tmp/awg-tools/src
make
sudo make install

git clone https://github.com/amnezia-vpn/amneziawg-go /tmp/awg-go
cd /tmp/awg-go
make
sudo install -m 0755 amneziawg-go /usr/local/bin/
```

Проверка:

```bash
awg --version
awg-quick --help
```

### 2.3. sudoers (NOPASSWD только для awg)

Положить файл `/etc/sudoers.d/hermes-amnezia` следующего содержания
(требует sudo + visudo для безопасной правки):

```
# Hermes digest pipeline — non-interactive AmneziaWG control
maksim ALL=(root) NOPASSWD: /usr/bin/awg-quick *, /usr/bin/awg show, /usr/local/bin/awg-quick *, /usr/local/bin/awg show
```

Проверить:

```bash
sudo -n awg-quick --version
```

## 3. Извлечение профилей из AmneziaVPN GUI

GUI хранит профили в `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf` в виде
Qt-INI с QVariant-сериализованным списком серверов. Парсер на Python
без Qt-биндингов нестабилен, поэтому Hermes использует ручной импорт.
Поддерживаются три формата исходных файлов:

* **Нативный AmneziaVPN URL `vpn://<base64url>`** — самый удобный путь.
  В GUI: Settings → Servers → выбрать сервер → Share / Export connection
  → сохранить `<slug>.vpn`. Внутри лежит JSON со всеми контейнерами
  сразу (XRay + AmneziaWG), Hermes извлекает оба в один профиль.
* **Готовый Xray-core JSON** (XRay → Export native config →
  `<slug>.json`).
* **Готовый AmneziaWG INI** (AmneziaWG → Export →`<slug>.conf`).

Раскладка `imports/`:

```
digest/vpn_profiles/imports/
├── *.vpn        ← нативный Amnezia URL-формат (предпочтительно)
├── xray/*.json  ← готовые Xray-core конфиги
└── awg/*.conf   ← готовые AmneziaWG INI
```

Запустить экстрактор:

```bash
~/.hermes/hermes-agent/venv/bin/python \
    ~/.hermes/digest/scripts/extract_amnezia_profiles.py
```

Экстрактор:

- декодирует `*.vpn` (`vpn://` → base64url → 4-byte BE size + zlib JSON);
- объединяет XRay и AWG из разных `.vpn` для одного сервера в один slug
  по правилу `<translit-description>_<two-last-host-octets>`
  (например, два файла с `description: Германия`, `hostName:
  93.185.156.118` дают slug `germaniya_156_118` с `primary=xray,
  fallback=awg`);
- нормализует Xray-конфиги (forced inbound `socks` :10808 + `http`
  :10809, добавляет `outbounds.direct` и базовое routing);
- собирает AmneziaWG 2.0 INI из `awg.last_config` JSON, проверяет
  наличие маркеров (Jc/Jmin/Jmax/S1..S4/H1..H4);
- архивирует обработанные `*.vpn` в `imports/processed/` (повторный
  запуск не дублирует);
- генерирует `digest/vpn_profiles/index.json`.

Пример вывода:

```
[*] импорт из /home/maksim/.hermes/digest/vpn_profiles/imports
  [vpn->awg ] NootBokLinux_config.vpn -> germaniya_156_118.conf
  [vpn->xray] hermesXray.vpn -> germaniya_156_118.json
{ "imports_processed": {"vpn_xray": 1, "vpn_awg": 1, "xray": 0, "awg": 0},
  "total_profiles": 1, "primary_xray": 1, "primary_awg_only": 0 }
```

Итоговая раскладка:

- `digest/vpn_profiles/xray/<slug>.json` — Xray-core конфиги (с
  inbound `socks` на 127.0.0.1:10808 и `http` на 127.0.0.1:10809).
- `digest/vpn_profiles/awg/<slug>.conf` — AmneziaWG 2.0 INI-конфиги.
- `digest/vpn_profiles/index.json` — карта `{slug: {primary, fallback,
  xray_path, awg_path, awg2_markers_ok}}`.

## 4. Использование

### 4.1. Список и подключение

```bash
~/.hermes/hermes-agent/venv/bin/python \
    ~/.hermes/digest/scripts/vpn_controller.py list-profiles

~/.hermes/hermes-agent/venv/bin/python \
    ~/.hermes/digest/scripts/vpn_controller.py connect --profile germaniya_156_118
```

По умолчанию (`--prefer auto`) `connect` идёт по цепочке backend-ов
**external_amnezia_gui → xray → awg**:

* если AmneziaVPN GUI **уже запущен** на машине, его SOCKS5 на
  `127.0.0.1:10808` будет использован как pass-through;
* иначе Hermes сам поднимает `xray-core` с тем же inbound;
* если probe-URL не открываются — поднимается AmneziaWG 2.0.

Принудительно зафиксировать backend:

```bash
# использовать только GUI (если он не активен — connected=false)
... vpn_controller.py connect --profile germaniya_156_118 --prefer external

# использовать только self-managed xray (несовместимо с активным GUI)
... vpn_controller.py connect --profile germaniya_156_118 --prefer xray

# использовать только AmneziaWG 2.0
... vpn_controller.py connect --profile germaniya_156_118 --prefer awg
```

### 4.2. Текущее состояние

```bash
cat ~/.hermes/digest/runtime/vpn_proxy.json
cat ~/.hermes/digest/runtime/vpn_state.json
```

Пример при активном AmneziaVPN GUI (pass-through):

```json
{
  "backend": "external_amnezia_gui",
  "slug": "germaniya_156_118",
  "socks5": "socks5://127.0.0.1:10808",
  "http": null,
  "exit_ip": "93.185.156.118",
  "exit_country": "DE",
  "since": "2026-04-30T21:07:45+00:00"
}
```

Пример при self-managed XRay:

```json
{
  "backend": "xray",
  "slug": "germaniya_156_118",
  "socks5": "socks5://127.0.0.1:10808",
  "http": "http://127.0.0.1:10809",
  "since": "2026-04-30T20:11:32+00:00"
}
```

`web_render` и `collect_sources` читают этот файл при каждом запросе и
автоматически проксируют исходящий трафик:

* для `xray` — через `http://127.0.0.1:10809` (предпочтительно для
  Playwright) или `socks5://127.0.0.1:10808`;
* для `external_amnezia_gui` — через `socks5h://127.0.0.1:10808` (схема
  `socks5h` гарантирует, что DNS тоже идёт через прокси, без leak);
* для `awg` прокси не нужен — TUN-туннель работает на уровне ОС.

## 5. Диагностика

| Симптом | Действие |
|---|---|
| `xray: command not found` | Повторить п. 2.1 |
| `awg-quick: command not found` | Повторить п. 2.2 |
| `sudo: a password is required` | Проверить `/etc/sudoers.d/hermes-amnezia`, файл-шаблон в `digest/sudoers/hermes-amnezia` |
| `bind: address already in use` на :10808 при `prefer=xray` | На машине запущен AmneziaVPN GUI, держит SOCKS5; используйте `prefer=auto` или `prefer=external`, либо закройте GUI |
| `vpn_controller.py status` показывает `connected:false` после connect | См. `runtime/xray_<slug>.log`, `journalctl --user -t hermes-vpn` |
| Hermes-collect ходит без прокси при активном XRay | Проверить `runtime/vpn_proxy.json` и логи `web_render` (рестарт `systemctl --user restart hermes-web-render` после смены backend) |
| Профили не появляются в `index.json` | Проверить `imports/*.vpn` или `imports/{xray,awg}/`; запустить `extract_amnezia_profiles.py --dry-run` |
| `external_amnezia_gui` без `exit_ip` | GUI не подключен ни к одному серверу — открыть GUI и нажать Connect, либо использовать `prefer=xray` |
| `extract_amnezia_profiles.py` пишет `cannot decode vpn://` | Файл повреждён или это не Amnezia-формат; проверить начало: должно быть `vpn://AAA…` |

## 6. Безопасность

- Sudoers ограничен только `awg-quick` и `awg show` — никаких других
  привилегированных команд от имени Hermes. Шаблон лежит в
  `digest/sudoers/hermes-amnezia`, копируется в `/etc/sudoers.d/`
  через `sudo install -m 0440 -o root -g root`.
- Xray процессы крутятся под пользователем `maksim`, без root.
- При активном AmneziaVPN GUI Hermes **не запускает** свой xray и не
  трогает GUI-процесс (disconnect для `external_amnezia_gui` — no-op).
- Конфиги в `digest/vpn_profiles/` содержат приватные ключи серверов;
  директория защищена правами `chmod 700` (создаётся экстрактором),
  файлы — `chmod 600`. Архив `imports/processed/` тоже под 600.
- При коммите репозитория `digest/vpn_profiles/` должен быть в
  `.gitignore` — это уже отражено в основном .gitignore проекта.

## 7. Cold-start чек-лист

После переустановки машины / нового пользователя:

```bash
# 1. Бинари
sudo bash -c "$(curl -L https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install
sudo systemctl disable --now xray.service     # Hermes сам управляет
sudo apt install amneziawg-dkms amneziawg-tools

# 2. Sudoers без пароля для awg-quick
sudo install -m 0440 -o root -g root \
    ~/.hermes/digest/sudoers/hermes-amnezia /etc/sudoers.d/hermes-amnezia
sudo visudo -c -f /etc/sudoers.d/hermes-amnezia

# 3. Профили: положить .vpn в imports/, запустить экстрактор
cp ~/Downloads/*.vpn ~/.hermes/digest/vpn_profiles/imports/
~/.hermes/hermes-agent/venv/bin/python \
    ~/.hermes/digest/scripts/extract_amnezia_profiles.py

# 4. Проверка статуса (должен показать одну активную capability vpn_runtime)
~/.hermes/hermes-agent/venv/bin/python \
    ~/.hermes/digest/scripts/agent_capability_audit.py
```
