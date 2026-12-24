# Mercado 930

Bilingual educational site + weekday 9:00 AM New York Telegram brief for [`@mercado930`](https://t.me/mercado930).

Sitio bilingüe + brief de Telegram de lunes a viernes a las 9:00 AM hora de Nueva York para [`@mercado930`](https://t.me/mercado930).

- Live site / Sitio: https://andygold777.github.io/mercado930/
- Spanish hub (primary): https://andygold777.github.io/mercado930/es/
- Runtime cost: **zero AI**. The bot uses Yahoo Finance + the ForexFactory weekly calendar, then posts a Pillow cover card to Telegram.

---

## English — two one-time GitHub clicks

After this repository is on `main`:

1. **Pages → Source: GitHub Actions**  
   Open **Settings → Pages**. Under **Build and deployment**, set **Source** to **GitHub Actions**.  
   The workflow `.github/workflows/pages.yml` publishes the `site/` folder.

2. **Secrets → Actions → add `MERCADO930_BOT_TOKEN`**  
   Open **Settings → Secrets and variables → Actions → New repository secret**.  
   Name: `MERCADO930_BOT_TOKEN`  
   Value: the Telegram bot token from BotFather.  
   The bot must be an admin of `@mercado930` with permission to post.

Then open **Actions → Mercado 930 Telegram brief → Run workflow** to send a manual Spanish test post.

The schedule fires twice each weekday (`13:00` and `14:00` UTC). `bot.py --scheduled` posts only when the hour in `America/New_York` is 9, so the channel gets **one post per weekday at 9:00 AM New York time** across daylight saving time.

### Local checks

```bash
pip install -r bot/requirements.txt
python3 bot/bot.py --dry-run --lang es
python3 bot/bot.py --dry-run --lang en
node site/tests/calculator.test.js
node site/tests/ny-open.test.js
python3 -m pytest site/tests/test_calculator_site.py
pip install -r automation/requirements.txt
python3 automation/x_autopost.py --dry-run --slot morning
python3 -m unittest discover -s automation/tests -v
```

Copy `bot/config.example.env` to `bot/.env` for a local send. Never commit `.env`.

The site PAMM Trader card is live. `pammUrl` in `site/assets/config.js` defaults to the Crucial Markets referral and can be swapped in one line. The Telegram bot PAMM button stays off until `SHOW_PAMM` / `PAMM_URL` are set in the bot workflow.

---

## Español — dos clics únicos en GitHub

Cuando este repositorio esté en `main`:

1. **Pages → Source: GitHub Actions**  
   Abre **Settings → Pages**. En **Build and deployment**, pon **Source** en **GitHub Actions**.  
   El workflow `.github/workflows/pages.yml` publica la carpeta `site/`.

2. **Secrets → Actions → añade `MERCADO930_BOT_TOKEN`**  
   Abre **Settings → Secrets and variables → Actions → New repository secret**.  
   Nombre: `MERCADO930_BOT_TOKEN`  
   Valor: el token del bot de Telegram que te dio BotFather.  
   El bot debe ser administrador de `@mercado930` con permiso para publicar.

Después abre **Actions → Mercado 930 Telegram brief → Run workflow** para enviar una prueba manual en español.

El horario se dispara dos veces cada día laborable (`13:00` y `14:00` UTC). `bot.py --scheduled` solo publica cuando en `America/New_York` es la hora 9, así el canal recibe **un post por día laborable a las 9:00 AM hora de Nueva York** durante todo el año, con o sin horario de verano.

### Comprobaciones locales

```bash
pip install -r bot/requirements.txt
python3 bot/bot.py --dry-run --lang es
node site/tests/calculator.test.js
node site/tests/ny-open.test.js
python3 -m pytest site/tests/test_calculator_site.py
pip install -r automation/requirements.txt
python3 automation/x_autopost.py --dry-run --slot morning
python3 -m unittest discover -s automation/tests -v
```

Copia `bot/config.example.env` a `bot/.env` para un envío local. No subas `.env` al repositorio.

La tarjeta PAMM Trader del sitio ya está activa. `pammUrl` en `site/assets/config.js` usa por defecto el referido de Crucial Markets y se puede cambiar en una línea. El botón PAMM del bot de Telegram sigue apagado hasta configurar `SHOW_PAMM` / `PAMM_URL` en el workflow del bot.

---

## Layout

```
site/                 GitHub Pages (EN + /es/)
bot/                  Telegram brief (stdlib + Pillow)
automation/           X autopost + Coach Zuri / faceless Shorts
.github/workflows/    Pages deploy + Telegram + X + Shorts
```

X + Shorts setup (Spanish): [`automation/SETUP.md`](automation/SETUP.md).

Exact-minute Shorts trigger (VPS / external cron): [`docs/exact-trigger.md`](docs/exact-trigger.md).

Educational content only. Not financial advice. Affiliate links are disclosed on every page.
