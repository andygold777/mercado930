# Mercado 930 en Vultr (sin retraso de GitHub Actions)

Paquete systemd para correr el bot, el rastreador de clics, el brief de las 9:15 AST y el disparo del Short diario en un VPS.

Zona horaria de los timers: `America/Puerto_Rico` (AST, UTC-4, sin horario de verano).

## Qué instala

| Unidad | Función |
|---|---|
| `mercado930-bot.service` | `bot/welcome_funnel.py` 24/7 (`/start` y `/lotaje`) |
| `mercado930-tracker.service` | `bot/click_tracker.py` en `127.0.0.1:8787` |
| `mercado930-premarket.timer` | Lun–Vie 09:15 AST → brief en `@mercado930` |
| `mercado930-dispatch.timer` | Diario 08:45, 12:00 y 18:00 AST → `workflow_dispatch` con `slot` |
| `mercado930-weekly-digest.timer` | Domingos 11:15 AST → resumen ejecutivo por Telegram |
| `mercado930-shorts.timer` | Lun–Vie cada 10 min de 09:35 a 14:35 AST (render local; no usar en VPS de 1 GB) |

En el VPS de 1 vCPU / ~1 GB RAM, `mercado930-dispatch.timer` reemplaza el timer pesado `mercado930-shorts.timer`. El watcher (`bot/live_dispatch_trigger.py`) dispara `shorts-autopost.yml` en las tres ventanas pico (`morning_open` 08:45, `midday_recap` 12:00, `evening_zuri` 18:00 AST) y pasa el `slot` correspondiente. En `midday_recap` todavía espera a que termine el live de hoy (o usa el fallback). El render FFmpeg/Whisper corre en el runner de GitHub (~7 GB RAM), no en el VPS.

Ese disparo necesita `GITHUB_DISPATCH_TOKEN`: un PAT fine-grained con **Actions: Read and write** sobre `andygold777/mercado930`. El Short usa el mismo guardia `--scheduled` de 1 publicación por día (`scheduled_mode: true`). GitHub Actions `schedule:` puede seguir como respaldo.

## Instalación

En el VPS, con el repo en `/opt/mercado930` o desde un clon:

```bash
sudo bash deploy/vultr/install.sh
```

El script es idempotente:

- crea el usuario `mercado930` si falta
- crea o actualiza el venv e instala `bot/requirements.txt` y `automation/requirements.txt`
- copia las unidades systemd y recarga el daemon
- **no pisa** `/etc/mercado930.env` si ya existe

Edita secretos:

```bash
sudoedit /etc/mercado930.env
sudo systemctl restart mercado930-bot.service mercado930-tracker.service
sudo systemctl start mercado930-premarket.timer mercado930-dispatch.timer mercado930-weekly-digest.timer
```

En un VPS de 1 GB, deja apagado el render local:

```bash
sudo systemctl disable --now mercado930-shorts.timer
sudo systemctl enable --now mercado930-dispatch.timer
```

Variables útiles: `MERCADO930_BOT_TOKEN`, `GITHUB_DISPATCH_TOKEN`, `DISPATCH_STATE_PATH`, `CLICK_DB_PATH`, `FUNNEL_DB_PATH`, `MERCADO930_TRACKER_URL`, `CLICK_TRACKER_PUBLIC_URL`, `TG_DIGEST_CHAT_ID`, `TELEGRAM_ADMIN_CHAT_ID`, secretos de YouTube.

Los botones rastreados usan por defecto `https://207-246-95-46.sslip.io`. Caddy termina HTTPS y reenvía a `127.0.0.1:8787`; el servicio del rastreador sigue escuchando solo en local. `MERCADO930_TRACKER_URL` pisa esa base. `CLICK_TRACKER_PUBLIC_URL` queda como alias legado. El rastreador no es un redirect abierto: solo acepta `vg`, `cm`, `calc_es`, `calc_en` y `tg`.

El resumen del domingo (`bot/weekly_digest.py`) lee los clics de 7 días y, si existe, el estado del optimizador de hooks. `--dry-run` imprime el texto en español y no envía nada. El envío real usa `@mercado930_bot` (`MERCADO930_BOT_TOKEN`) hacia `TG_DIGEST_CHAT_ID`. Si ese chat no está configurado, el script omite el envío y no publica estadísticas internas en el canal público.

## Pruebas rápidas

```bash
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/premarket_brief.py --dry-run
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/live_dispatch_trigger.py --dry-run
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/welcome_funnel.py --dry-run
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/weekly_digest.py --dry-run
curl -sS http://127.0.0.1:8787/health
curl -sS https://207-246-95-46.sslip.io/health
systemctl list-timers 'mercado930-*'
```

Solo educativo.
