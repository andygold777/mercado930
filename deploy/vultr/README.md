# Mercado 930 en Vultr (sin retraso de GitHub Actions)

Paquete systemd para correr el bot, el rastreador de clics, el brief de las 9:15 AST y el Short diario en un VPS.

Zona horaria de los timers: `America/Puerto_Rico` (AST, UTC-4, sin horario de verano).

## Qué instala

| Unidad | Función |
|---|---|
| `mercado930-bot.service` | `bot/welcome_funnel.py` 24/7 (`/start` y `/lotaje`) |
| `mercado930-tracker.service` | `bot/click_tracker.py` en `127.0.0.1:8787` |
| `mercado930-premarket.timer` | Lun–Vie 09:15 AST → brief en `@mercado930` |
| `mercado930-shorts.timer` | Lun–Vie cada 10 min de 09:35 a 14:35 AST |

El Short usa el mismo guardia `--scheduled` de 1 publicación por día. GitHub Actions puede seguir como respaldo.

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
sudo systemctl start mercado930-premarket.timer mercado930-shorts.timer
```

Variables útiles: `MERCADO930_BOT_TOKEN`, `CLICK_DB_PATH`, `CLICK_TRACKER_PUBLIC_URL`, `TELEGRAM_ADMIN_CHAT_ID`, secretos de YouTube.

Si `CLICK_TRACKER_PUBLIC_URL` queda vacío, los botones usan enlaces directos con UTM. El rastreador no es un redirect abierto: solo acepta `vg`, `cm`, `calc_es`, `calc_en` y `tg`.

## Pruebas rápidas

```bash
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/premarket_brief.py --dry-run
sudo -u mercado930 /opt/mercado930/.venv/bin/python /opt/mercado930/bot/welcome_funnel.py --dry-run
curl -sS http://127.0.0.1:8787/health
systemctl list-timers 'mercado930-*'
```

Solo educativo.
