# Mercado 930 — Multi-Clip Daily Agent Runbook

Automated OpusClip-style workflow for YouTube channel **Mercado 930** (`UCMMRqgos55yR-7Eu-t7Fd7A`).
Turns each Coach Zuri live session into **~3 viral-potential vertical Shorts** scheduled across the day (default **12:30 PM, 3:30 PM, 6:30 PM AST**).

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
