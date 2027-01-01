# Embudo de bienvenida Telegram — Mercado 930

Bot de `/start` en 3 pasos para `@mercado930`. Corre solo, con la API HTTP de Telegram y la biblioteca estándar de Python. No usa Grok Bot.

Sitio: [https://andygold777.github.io/mercado930/](https://andygold777.github.io/mercado930/)

## Qué hace

1. **Paso 1 (`/start` o `step_1`)** — regla de riesgo máximo 1% y botón a la calculadora con UTM:
   `https://andygold777.github.io/mercado930/es/calculadora/?utm_source=telegram&utm_medium=welcome_bot&utm_campaign=step1_calc`
2. **Paso 2 (`step_2`)** — cómo confirmar SPX con NAS100 y US30, y el uso educativo de ATM / VG del Coach Zuri. Cero garantías de ganancia.
3. **Paso 3 (`step_3`)** — invitación a la sesión en vivo, botones de afiliado y el canal `@mercado930`.

Copy en español. Cierre: `Solo educativo.`

## Requisitos

- Python 3.9+
- Token de BotFather en `MERCADO930_BOT_TOKEN`
- El bot puede escribir a quien pulse `/start`

El brief diario (`bot/bot.py`) y este embudo pueden compartir el mismo token. No lances dos `getUpdates` a la vez sobre el mismo bot: Telegram entrega cada update a un solo consumidor. Si el brief usa `sendMessage` al canal y este proceso usa `getUpdates`, pueden convivir.

## Prueba local

```bash
python3 bot/welcome_funnel.py --dry-run
export MERCADO930_BOT_TOKEN="123:abc"
python3 bot/welcome_funnel.py --once
python3 bot/welcome_funnel.py
```

`--dry-run` imprime los 3 pasos y no llama a Telegram.

## systemd (VPS 24/7)

Copia el repo a `/opt/mercado930`. Crea `/etc/mercado930/welcome-funnel.env` con permisos `600`:

```
MERCADO930_BOT_TOKEN=pega_el_token_aqui
```

Unidad `/etc/systemd/system/mercado930-welcome-funnel.service`:

```
[Unit]
Description=Mercado 930 Telegram welcome funnel
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=mercado930
Group=mercado930
WorkingDirectory=/opt/mercado930
EnvironmentFile=/etc/mercado930/welcome-funnel.env
ExecStart=/usr/bin/python3 /opt/mercado930/bot/welcome_funnel.py
Restart=always
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

Activar:

```bash
sudo useradd --system --home /opt/mercado930 --shell /usr/sbin/nologin mercado930
sudo mkdir -p /etc/mercado930
sudo chown -R mercado930:mercado930 /opt/mercado930
sudo systemctl daemon-reload
sudo systemctl enable --now mercado930-welcome-funnel.service
sudo systemctl status mercado930-welcome-funnel.service
```

Logs: `journalctl -u mercado930-welcome-funnel.service -f`

## Afiliados (paso 3)

- Vector Games / Whop: `https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera`
- Crucial Markets: `https://dashboard.crucialmarkets.com/r/401491`
- Canal: `https://t.me/mercado930`

Solo educativo. No es asesoría financiera.

## Guía gratuita por referido

- `/guia`, `/start guia` o el botón de la guía en `/start` crea un enlace personal de invitación a `@mercado930` y lo reutiliza.
- `/mireferido` muestra el avance.
- El bot recibe `chat_member`. Cuando 1 persona nueva entra con ese enlace, envía automáticamente `bot/assets/guia_5_reglas_zuri.pdf` por privado, una sola vez.
- Cualquier miembro del canal puede usar el mismo flujo. Si no se puede crear el enlace del canal, se ofrece un enlace alternativo al bot; solo cuenta cuando la persona nueva se une al canal.
- Datos en la base de eventos de Telegram (`/var/lib/mercado930/telegram_events.sqlite` en el VPS): `referrals`, `referral_links`, `referral_channel_members` y `referral_pending`.
- El bot debe ser administrador del canal con permiso para invitar usuarios.
- Para regenerar el documento: instalar `weasyprint` y `Pillow` y ejecutar `python3 automation/build_referral_guide.py`.
