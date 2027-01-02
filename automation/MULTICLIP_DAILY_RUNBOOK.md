# Mercado 930 — Multi-Clip Daily Agent Runbook

Automated OpusClip-style workflow for YouTube channel **Mercado 930** (`UCMMRqgos55yR-7Eu-t7Fd7A`).
Turns each Coach Zuri live session into **~3 viral-potential vertical Shorts** scheduled across the day (default **12:30 PM, 3:30 PM, 6:30 PM AST**).

> **Standalone demo challenge:** reserve one of the 3 daily uploads for the separate challenge episode and follow `automation/CHALLENGE_DAILY_RUNBOOK.md`. Never mix challenge results into Zuri lessons.

## 1. Daily Steps

### Step 1 — Discover unclipped Coach Zuri sessions & dump transcripts
```bash
/workspace/mercado930-v4-venv/bin/python automation/multiclip_publish.py list-sessions \
  --limit 10 \
  --dump-dir /tmp/zuri_daily_transcripts
```
- Picks the newest Coach Zuri live with `unclipped_fresh: true`.
- **Weekends & holidays** (no live today): pick unclipped windows from recent past sessions listed by `list-sessions`.

### Step 2 — Write the Edit Plan JSON (LLM Editor)
Read the dumped `<video_id>_sentences.txt` and author an `edit_plan.json` following `automation/EDIT_PLAN_SCHEMA.md` with 3 clips (`Parte 1 de 3`, `Parte 2 de 3`, `Parte 3 de 3`):
- **Clip 1 (best moment)**: `render_mode: "host_zuri_clip"` using a cached lip-synced intro + matching blazer outro (`blazer_02`, `blazer_03`, or `blazer_04` ONLY — never `blazer_01` or `blazer_05`, intro & outro MUST share the same blazer).
- **Clips 2 & 3**: `render_mode: "zuri_pip_series"` using cached animated reaction loops (`reaction_loop_blazer_02_navy.mp4` / `reaction_loop_blazer_04_black.mp4`). **Zero new Higgsfield generations.**
- **Duration**: strictly **40–55 seconds** final rendered duration (never < 40s, never > 55s).
- **Sentence boundaries**: start and end every clip on a complete sentence (never mid-sentence like *"But..."*).

### Step 3 — Render & Visually Verify Before Publishing
```bash
/workspace/mercado930-v4-venv/bin/python automation/multiclip_engine.py \
  --edit-plan /tmp/daily_batch/edit_plan.json \
  --out-dir /tmp/daily_batch
```
**Mandatory visual + audio verification** before uploading:
1. Check `batch_manifest.json`: every clip must have `passed: true`, `40.0 <= duration_s <= 55.0`, `black_flashes: 0`, `dead_air_silences: []`, and `raw_pip_motion.passed: true`.
2. Visually inspect every rendered clip (video-watching model / extracted frames) to confirm:
   - Captions are **natural Spanish AND faithful to Coach Zuri's exact meaning** (never rewrite or invent what he said).
   - Opening hook & lesson match what Coach Zuri actually says and shows on the chart.
   - No dark/blank charts, no frozen PiP, no pauses > 0.8s, no English leaks.
   - Series badges (`PARTE 1 DE 3`, `2 DE 3`, `3 DE 3`) and end teasers flow in publish order.

### Step 4 — Publish Scheduled Batch (Single Command)
```bash
/workspace/mercado930-v4-venv/bin/python automation/multiclip_publish.py run \
  --edit-plan /tmp/daily_batch/edit_plan.json \
  --out-dir /tmp/daily_batch \
  --skip-render
```
*(Omit `--skip-render` to render + verify + publish in one shot, or pass `--start-offset-min 30 --spacing-hours 2` when running later in the afternoon.)*

What `run` does automatically:
1. Re-validates the edit plan, technical checks (40–55s, 0 black flashes, 0 dead-air > 0.8s, animated raw PiP, 0 English leaks), max **3 ES multiclip uploads/day**, idempotent clip-key + +/-5s overlap dedup, and **14-day no-repeat titles**.
2. Builds compliant Spanish YouTube titles, descriptions (single weekday-rotating CTA via `https://207-246-95-46.sslip.io/go/<slug>`), and tags.
3. Stages the verified clips to a temporary GitHub prerelease and dispatches `.github/workflows/multiclip-publish.yml`, which uploads each clip with YouTube `privacyStatus: "private"` + `publishAt` (UTC), commits `automation/state/multiclip_published.json`, and cleans up the prerelease.

## 2. Standing Editorial & Compliance Rules
- **Caption fidelity**: Translate meaning into natural, energetic Spanish — never word-for-word machine translation, and never alter or soften what Coach Zuri actually says.
- **Hook alignment**: Hook, on-screen lesson, and intro must match the exact clip content.
- **Zero profit promises / zero hype**: Filter out any clip promising returns (e.g. *"your account will grow 1% a day"*). No RPG words (`Guild`, `Quest`, `Raid`, `gremio`).
- **Strict Spanish**: Zero English leaks except standard trading tickers/terms (`SPX`, `NAS100`, `US30`, `ATM`, `VG`, `1%`, `9:30`). Coach Zuri's real English voice with Spanish captions is approved.
- **Links & CTA**: Single weekday-rotating CTA — **Mon/Wed** 1% calculator (`calc_es`), **Tue/Thu** Telegram (`tg`), **Fri** Vector Games (`vg`) + Crucial Markets (`cm`). Always say **"en el perfil"** (never *"en bio"*).
- **Disclosures**: Include affiliate disclosure (`"Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti."`) and a single `"Solo educativo."`.
- **Zero new Higgsfield credits**: Always reuse cached intros/outros and `assets/avatars/reaction_loop_blazer_02_navy.mp4` / `reaction_loop_blazer_04_black.mp4`.

## 3. Growth Hook & Retention Rules (Zero Higgsfield)
1. **Cold open at second 0**: Every clip opens immediately on Zuri's highest-tension or contradiction line with big hook text in the first 2 seconds (no dead air, no logo slate, no slow fade, no *"Hola / En este video"*). In Clip 1 (`host_zuri_clip`), place Andres's lip-synced intro **after** the 2–4 s cold open (`cold_open_at_zero: true`, `cold_open_s: 3.0`).
2. **Seamless loop ending**: Set `loop_ending: true` and end on a line that naturally leads back into second 0; no full-screen end slate that breaks the loop; keep CTA overlay short in the last ~3 seconds.
3. **Daily `hook_type` rotation**: Tag every clip with `hook_type` (`question` / `mistake` / `countdown` / `contradiction`) rotated daily via `suggest_next_hook_types`. Recorded automatically in `automation/state/multiclip_published.json` so `automation/weekly_report.py` compares views & retention by `hook_type`.
4. **EN path for TikTok EN via Buffer**: For verified clips with `render_en: true`, validate English-only captions/title/description (`"Educational only."` + English affiliate disclosure, zero Spanish) via `build_en_tiktok_metadata`.

---

## 5. Free-Traffic Growth Plays (Macro News, Viral Reaction, Winner Recycling)

### Play 1 — Macro News Priority Slot (CPI, NFP, FOMC, PCE, GDP, High-Impact Jobless Claims)
Before authoring `edit_plan.json`, check whether today is a high-impact US macro day:
```bash
/workspace/mercado930-v4-venv/bin/python automation/macro_calendar.py check
```
- If `is_macro_news_day: true`:
  - Replace 1 of the 3 daily slots (keep total strictly `<= 3/day`) with a priority Rank 1 macro-news clip using `macro_calendar.inject_macro_news_priority_slot(plan, macro_clip, max_clips=3)`.
  - Set `hook_type: "macro_news"`, `cold_open_at_zero: true`, and attach the `macro_news` object returned by `macro_calendar.py`.
  - Use the searchable Spanish title pattern (e.g. `"CPI hoy: así lo leyó Coach Zuri a las 9:30"`, `"NFP hoy: así lo leyó Coach Zuri a las 9:30"`).
  - Clip Coach Zuri's real live reaction/framing of the news at 9:30 NY (or, if he did not mention the release directly, a faithful Zuri risk/confirmation rule for high-volatility opens).

### Play 2 — Viral-Trend Reaction Mode (`render_mode: "reaction"`)
Use this optional slot (at most 1 of the 3 daily clips) when a trading claim is trending on X or YouTube Shorts:
```bash
/workspace/mercado930-v4-venv/bin/python automation/viral_trends.py youtube --query "day trading mistake shorts" --limit 8
# Or rank an X search_posts_all JSON export:
/workspace/mercado930-v4-venv/bin/python automation/viral_trends.py rank-x --input /tmp/x_posts.json --limit 5
```
- **Copyright rule**: NEVER download or repost third-party videos wholesale.
- Set `render_mode: "reaction"`, `hook_type: "reaction"`, `cold_open_at_zero: true`, and include a `reaction_card` object:
  ```json
  "reaction_card": {
    "source_platform": "X",
    "author_handle": "@Handle",
    "claim_es": "Afirmación viral en español (<=120 caracteres, sin promesas).",
    "credit_line": "Post viral en X · @Handle",
    "response_label_es": "REACCIÓN • REGLA DE ZURI"
  }
  ```
- The engine overlays the credited quote card for ~3.2s and transitions straight into Coach Zuri's real live footage & rule.

### Play 4 — Winner Recycling (>=14 Days, New Hook & Title, Max 1 Every 3 Days)
Once batches are at least 14 days old, check for a top-retaining clip eligible to recycle:
```bash
/workspace/mercado930-v4-venv/bin/python automation/multiclip_publish.py recycle-candidates
# Optionally pass Buffer TikTok avg watch time / YouTube views JSON:
/workspace/mercado930-v4-venv/bin/python automation/multiclip_publish.py recycle-candidates --metrics-json /tmp/perf_metrics.json
```
- Ranking prefers **TikTok average watch time** (Buffer) when available, otherwise **YouTube views**.
- To recycle a winner in `edit_plan.json`, set `is_recycle: true`, `recycle_of: "<original_clip_key>"`, pick a **different** `hook_type` from `suggested_new_hook_types`, write a **new** `hook_es` cold-open, and a **new** Spanish title (never within the 14-day title no-repeat window).
- Enforced automatically by `verify_batch_ready`: `>=14 days` since original publish, max **1 recycled clip every 3 days**, max **1 per batch**, still capped at **3 total uploads/day**.

## 5. Biblioteca de Entrenamiento (Método Coach Zuri en español)
Cada clip publicado pasa a formar parte del currículo ordenado en `automation/state/training_library.json`, de las listas de reproducción de YouTube y de la página pública `/curso/`.
1. **Revisar brechas del currículo antes de escribir el `edit_plan.json`**:
   ```bash
   /workspace/mercado930-v4-venv/bin/python automation/training_library.py gaps
   ```
   Prioriza momentos reales de Coach Zuri que cubran los módulos con menos videos (sin forzar ni inventar reglas).
2. **Etiquetar cada clip en el `edit_plan.json`**:
   - `training_module`: uno de `modulo-1-mentalidad-riesgo`, `modulo-2-apertura-930`, `modulo-3-confirmacion-entradas`, `modulo-4-cuando-no-operar`, `modulo-5-operaciones-en-vivo`.
   - `training_level`: `básico`, `intermedio` o `avanzado`.
   - `lesson`: la regla concreta en una oración fiel a lo que dijo Coach Zuri (español limpio, sin promesas).
3. **Registro automático**: Al subir cada Short programado, `multiclip_publish.py` lo registra de forma idempotente en `automation/state/training_library.json` y lo añade a su lista del módulo y a la lista maestra del curso en YouTube (sin bloquear la publicación si falla).
4. **Regenerar `/curso/`**: Cuando se agreguen lecciones nuevas al archivo de estado, ejecuta `python automation/training_library.py render-site` para actualizar `site/curso/index.html` y `site/sitemap.xml`.
