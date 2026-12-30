# Motor automático de X + Shorts (Mercado 930 / Vector Games)

Guía corta para dejar el autopost en marcha. Costo de runtime: **cero**. No usa APIs de pago.

El sitio (`site/`), la verificación de Google Search Console y el brief de Telegram de las 9:00 AM **no cambian**.

---

## Horario semanal (hora de Nueva York)

| Día | Hora ET | Qué sale |
|---|---|---|
| Lun–Vie | **8:45 AM** | X · slot `morning` · LVL 9:30 / Boss Fight |
| Lun–Vie | **1:30 PM** | X · slot `midday` |
| Lun–Vie | **6:30 PM** | X · slot `evening` |
| Sábado | **11:00 AM** | X · slot `weekend` · Score Recap |
| Lun–Vie | **9:41 AM–2:41 PM AST** | Short vertical: sondeo cada 30 min en minutos `:11`/`:41`. Publica cuando termina el live de Coach Zuri y hay subtítulos; si no, espera. Fallback a las **1:30 PM AST**. `--character-scene studio\|office\|levels\|arrows` fuerza la escena; `--no-talking-character` vuelve al modo PNG/TTS v5 Pro |
| Sáb–Dom | **12:11 PM AST** | Mismo Short diario (fallback de fin de semana) para no romper la racha |

Los workflows de X disparan en UTC con pareja EDT/EST. El script de X solo publica cuando el reloj de `America/New_York` cae en la ventana. El Short diario usa crons en minutos fuera de pico (`:11` / `:41`, `America/Puerto_Rico`, sin horario de verano). En días laborables sondea desde las 9:41 AM hasta las 2:41 PM AST y solo publica antes de la 1:30 PM AST si el live de hoy ya terminó y tiene subtítulos. Un run retrasado sigue publicando hasta las 11:59 PM AST, y el guardia de 1 Short por día evita duplicados.

---

## Secretos de GitHub

Abre **Settings → Secrets and variables → Actions → New repository secret**.

### X (obligatorio para publicar de verdad)

| Secreto | Qué es |
|---|---|
| `X_API_KEY` | API Key de la app de X |
| `X_API_SECRET` | API Secret |
| `X_ACCESS_TOKEN` | Access Token de la cuenta |
| `X_ACCESS_TOKEN_SECRET` | Access Token Secret |

La app necesita permiso de **lectura y escritura**. Si faltan estos secretos, el workflow hace dry-run, guarda PNG + texto en el artifact y termina en verde.

### YouTube Shorts (opcional)

| Secreto | Qué es |
|---|---|
| `YT_CLIENT_ID` | OAuth client ID de Google |
| `YT_CLIENT_SECRET` | OAuth client secret |
| `YT_REFRESH_TOKEN` | Refresh token con scope `youtube.upload`. Para el primer comentario automático hace falta también `youtube.force-ssl`. Si falta ese permiso, el Short se publica igual y el comentario se omite con un aviso. |
| `YT_COOKIES_TXT` | Cookies Netscape de YouTube (opcional). Ayuda a `yt-dlp` cuando YouTube pide login anti-bot. Si falta, el motor arma el Short con el RSS, el título y la miniatura reales del último video. |

Si faltan, el Short igual se genera y queda en el artifact.

### Assets del motor viral (Shorts)

El checkout de `shorts-autopost.yml` ya encuentra en el repo:

- `assets/andres_talking/` — hooks de Andres (7 camisetas, logo VG, ojos marrón oscuro)
- `assets/opus_broll/` — 10 B-rolls OpusClip
- el CTA de cierre se genera en código (`VECTOR GAMES + CALCULADORA 1% GRATIS`)

Estos clips limpios de seis paneles están guardados en git, con el audio original y sus subtítulos verificados en `automation/zuri_clip_pool.json`:

- `assets/class_clips/Or3PKqruydQ_nas_atm.mp4`
- `assets/class_clips/Or3PKqruydQ_spx_pair.mp4`
- `assets/class_clips/Or3PKqruydQ_demo_practice.mp4`

Se necesitan más clips limpios de seis paneles para tener variedad diaria. Cuando se han usado todos, el sistema reutiliza el que lleva más tiempo sin publicarse.

La clase completa `assets/zuri/uoEznOQXQfI.mp4` no está en git; GitHub Actions la descarga de la release `viral-assets-v1`.

Detalle: [`assets/VIRAL_CLIPPING_ASSETS.md`](../assets/VIRAL_CLIPPING_ASSETS.md). Sin esos archivos el motor intenta `yt-dlp` y, si YouTube bloquea el runner, arma el Short viral en formato `candle_breakdown` con los B-rolls del repo.

### TikTok por Telegram (opcional)

| Secreto | Qué es |
|---|---|
| `MERCADO930_BOT_TOKEN` | El mismo token del bot (ya lo usas para el canal) |
| `TIKTOK_DELIVERY_CHAT_ID` | Chat ID donde quieres recibir el `.mp4` + caption para pegarlo en TikTok a 1 tap |

Siempre se escribe `caption_tiktok.txt` junto al video.

---

## Cómo probar a mano

1. **Actions → Mercado 930 X autopost → Run workflow**  
   Elige `slot` y marca `dry_run` si solo quieres ver la carta.
2. **Actions → Mercado 930 Shorts engine → Run workflow**  
   `mode=faceless` + `dry_run` genera un MP4 1080×1920 sin YouTube.
3. Descarga el artifact del run.

Local:

```bash
pip install -r automation/requirements.txt
sudo apt-get install -y ffmpeg   # solo para Shorts
python3 automation/x_autopost.py --dry-run --slot morning
python3 automation/shorts_engine.py --mode auto --dry-run --lang es
python3 -m automation.shorts_engine --lang es --dry-run
python3 automation/shorts_engine.py --mode faceless --lang es --dry-run --no-talking-character
python3 automation/shorts_engine.py --mode faceless --lang es --dry-run --character-scene office
python3 automation/shorts_engine.py --lang es --dry-run --character-scene arrows --hook-variant arrows
python3 -m pytest automation/tests -q
```

---

## Voz de marca

- Apertura NY 9:30 = **Nivel 9:30**
- Cuenta 400% = **Modo 5×**
- PAMM = **Piloto automático** (~15% mensual aprox., siempre con aviso de riesgo)
- Calculadora = **Escudo 1%**
- Vector Games / Coach Zuri = **clase de hoy del Coach Zuri**
- Voz de Shorts = **masculina** (`es-MX-JorgeNeural` +12% / `en-US-AndrewNeural` +8%); en español el intro, el corte de riesgo y el outro usan los clips hablados Muse (`studio`, `office`, `levels` o `arrows`, rotación diaria)
- Clip-sync v8 = ventanas reales de 6–8 s del video de Coach Zuri, recortadas sin la UI inglesa de TradingView, con narración Vector Games alineada al tema detectado
- Shorts en español = **100% español** (nunca se pega el título en inglés del video de YouTube)
- Pie persistente = `Link en bio · No es asesoría financiera`

Enlaces fijos: [sitio ES](https://andygold777.github.io/mercado930/es/) · [sitio EN](https://andygold777.github.io/mercado930/) · `@mercado930` · [YouTube](https://youtube.com/@vectorgames_) · [Crucial](https://dashboard.crucialmarkets.com/r/401491) · [Whop](https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera)

Contenido educativo. No es consejo financiero. El trading y el PAMM pueden hacerte perder capital.
