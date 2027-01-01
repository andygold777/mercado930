# Mercado 930 Multi-Clip Edit Plan Schema (v1.0)

This document defines the **Edit Plan JSON** consumed by `automation/multiclip_engine.py --edit-plan <plan.json> --out-dir <dir>`.

Instead of relying on regex/machine translation to guess hooks, lessons, and captions, the daily routine (an LLM editor) runs a two-step editorial workflow:

1. **Propose candidates** (automatic):
   ```bash
   python automation/multiclip_engine.py \
     --video-id <YT_VIDEO_ID> \
     --propose-candidates /tmp/candidates.json \
     --max-clips 10
   ```
   This outputs the top ~10 candidate windows with raw English transcripts, timestamps, and suggested chart panels.

2. **Author the Edit Plan JSON** (editorial LLM step) and **render strictly from it**:
   ```bash
   python automation/multiclip_engine.py \
     --edit-plan /path/to/edit_plan.json \
     --out-dir /workspace/mercado930-samples/final-YYYY-MM-DD
   ```

---

## Top-Level Object

| Field | Type | Required | Description |
|---|---|---|---|
| `schema_version` | `"1.0"` | Yes | Schema version. |
| `batch_id` | `string` | Yes | Identifier for this batch (e.g. `"final-2027-01-01"`). |
| `language` | `"es"` | Yes | Output language (`"es"` for Mercado 930). |
| `clips` | `ClipPlan[]` | Yes | Ordered array of 1–9 clips (`rank: 1..N`). |

---

## `ClipPlan` Object

| Field | Type | Required | Description |
|---|---|---|---|
| `rank` | `integer` | Yes | 1-based rank (`1..N`). Rank 1 is typically `host_zuri_clip`. |
| `video_id` | `string` | Yes | Source Coach Zuri YouTube video ID (e.g. `"Or3PKqruydQ"`). |
| `start_s` | `number` | Yes | Exact start time in seconds on a **sentence boundary** in the source video. |
| `end_s` | `number` | Yes | Exact end time in seconds on a **sentence boundary** in the source video (`end_s > start_s`). |
| `source_segment_path` | `string` | No | Optional path to a pre-cached local MP4 segment covering `[start_s, end_s]`. |
| `source_segment_offset_s` | `number` | No | Start timestamp (seconds) in the source YouTube video where `source_segment_path` begins (default `0.0`). |
| `render_mode` | `"host_zuri_clip" | "zuri_pip_series"` | Yes | `host_zuri_clip` = lip-synced Andres intro + Zuri body with animated PiP + lip-synced Andres outro (same blazer). `zuri_pip_series` = Zuri body with animated PiP + hook flash + teaser. |
| `template_id` | `string` | No | Visual template ID (`"obsidian_emerald"`, `"midnight_gold"`, `"crimson_pulse"`, `"cobalt_ice"`, `"amber_noir"`). |
| `blazer_id` | `string` | Yes | Non-excluded blazer look (e.g. `"blazer_02_navy_black_knit"`, `"blazer_04_black_slate"`). |
| `intro_file` | `string` | Conditional | Required for `host_zuri_clip`: filename under `assets/avatars/` matching `blazer_id` and the clip's exact lesson. |
| `outro_file` | `string` | Conditional | Required for `host_zuri_clip`: filename under `assets/avatars/` with the **exact same** `blazer_id` as `intro_file`. |
| `reaction_pip_file` | `string` | No | Filename under `assets/avatars/` (e.g. `"reaction_loop_blazer_02_navy.mp4"`). Defaults to matching `reaction_loop_<blazer>_*.mp4`. |
| `top_panel` | `string` | Yes | Top TradingView crop key (`"spx_1m"`, `"nas_1m"`, `"us30_1m"`, etc.). |
| `bottom_panel` | `string` | Yes | Bottom TradingView crop key (`"nas_1m"`, `"nas_3m"`, `"us30_3m"`, etc.). |
| `hook_es` | `string` | Yes | Short, punchy opening hook in natural Latin-American Spanish matching what Zuri actually says. |
| `lesson_es` | `string` | Yes | Clear single-sentence trading lesson in natural Spanish matching the clip. |
| `apply_tomorrow_es` | `string` | Yes | Concrete actionable takeaway for the viewer's next 9:30 NY session. |
| `next_teaser_es` | `string` | No | Teaser shown at the end of the clip (full readable text, never truncated). |
| `cta_es` | `string` | No | Call-to-action line (always `"en el perfil"`, never `"en bio"`). |
| `summary_en` | `string` | No | Short factual English summary of what Zuri says from start to end (checked by promise filter). |
| `captions_es` | `CaptionLine[]` | Yes | Human-written natural Latin-American Spanish captions with timings relative to `start_s`. |

### `CaptionLine` Object

| Field | Type | Required | Description |
|---|---|---|---|
| `start_s` | `number` | Yes | Start offset in seconds relative to clip `start_s` (`>= 0`). |
| `end_s` | `number` | Yes | End offset in seconds relative to clip `start_s` (`> start_s`). |
| `text` | `string` | Yes | Natural Latin-American Spanish caption line (meaning-for-meaning, trading slang translated naturally, keeping `SPX`, `NAS100`, `US30`, `ATM`, `VG`, `stop loss`, `take profit`, `break even`, `pullback`). |

---

## Automated Quality Gates Enforced by the Engine

1. **Compliance & Promise Filter**: Rejects any clip containing profit/return guarantees (`"every day we win"`, `"we always win"`, `"never lose"`, `"1% a day"`, etc.).
2. **Strict Language Separation**: Rejects residual English words in Spanish captions/hooks/lessons (whitelisting standard trading terms/tickers).
3. **Blazer Lock**: For `host_zuri_clip`, intro, outro, and reaction PiP must use the exact same non-excluded blazer.
4. **Raw PiP Motion Check**: Runs frame differencing directly on the **raw PiP source video before overlays** — rejects static stills.
5. **Dead-Air Silence Check**: Runs `ffmpeg silencedetect (noise=-32dB, d=0.80s)` on the **final rendered audio** — fails if any speech-body gap exceeds `0.8s`.
6. **Natural Ending Hold**: Holds `1.5s` after the last spoken word with subtle room tone so the clip never cuts off abruptly.

## Optional Editorial Cuts and Single-Clip Re-rendering

- `editorial_cuts`: optional list of `{"start_s": ..., "end_s": ...}` intervals, relative to the clip's `start_s`. These intervals are physically removed before rendering; remaining editorial captions are remapped automatically. Remove or rewrite captions that cover an excluded interval so no caption describes missing audio.
- `audio_end_fade_s`: optional duration of the voice fade-out at the end of the body (default `0.28` seconds). Use a shorter fade when ending with a short tail after the last word.
- `--only-rank N`: render only one clip from an edit plan while preserving its original series badge. Use a separate output directory.

## Replacing a Held Upload

The staged `batch_payload.json` item may include `"replaces_youtube_video_id": "<old YouTube ID>"`. The uploader first confirms on YouTube that the old video is deleted or private and unscheduled. After the new upload succeeds, it replaces only that ledger entry and keeps an audit record under `replaced`, preserving the daily count.

For a review upload with no schedule, set `"private_unscheduled": true` and set both `publish_at_utc` and `publish_at_ast` to `null`.

## Growth Hook, Cold Open, Loop Ending & EN Render Path (v1.1)

To maximize 0–3s retention (benchmark: TikTok avg watch jumped from 2.37s to 4.24s when opening with clear tension/mistake) while staying 100% faithful to Coach Zuri and non-hype:

- **`hook_type`** (recommended on every clip, recorded in `multiclip_published.json` for weekly retention comparison): one of `"question"`, `"mistake"`, `"countdown"`, `"contradiction"`. Rotate daily via `suggest_next_hook_types(ledger, count=3)` and never repeat the same `hook_type` within one day's batch.
- **Cold open at second 0 (`cold_open_at_zero: true`, `cold_open_s: 2.0–4.0`)**:
  - Second `0.0s` starts immediately on Coach Zuri's most tense/contradiction line with bold pattern-interrupt hook text overlay (zero dead intro, zero logo slate, zero slow fade; first caption must start `<= 2.0s`, no weak openings like *"Hola"*, *"Bienvenidos"*, *"En este video"*).
  - For Clip 1 (`host_zuri_clip`), Andres's lip-synced intro moves **after** the cold open (`t = cold_open_s`), then Zuri's breakdown resumes seamlessly.
- **Seamless loop ending (`loop_ending: true`, optional `loop_bridge_es` / `loop_bridge_en`)**:
  - Choose an ending sentence that naturally loops back into the opening line so replay feels seamless.
  - Skips any end slate or hold that breaks the loop; keeps the CTA overlay short over the **last ~3 seconds** only.
- **EN render path (`render_en: true` with `hook_en`, `lesson_en`, `apply_tomorrow_en`, `captions_en`)**:
  - Validates strict English-only (zero Spanish leaks, zero profit promises), English affiliate disclosure (`"Some links are affiliate links, and I may earn a commission at no extra cost to you."`), and `"Educational only."` for TikTok EN via Buffer. Zero Higgsfield credits.

## Optional Daily Conversion Angle (1 of 3 Clips)

To help convert viewers into tracked Crucial Markets and Vector Games / SiFi signups without turning the channel into an ad, **at most 1 of the 3 daily clips** may use a conversion angle — **only when Coach Zuri genuinely discusses the topic inside that exact clip**.

- **Eligibility (strict):** Only select this angle when Zuri's actual words in the clip touch on using a broker account, practicing on demo vs. funded/live capital, or following his live community / tools. Never force a broker or community CTA onto an unrelated chart lesson.
- **Optional Edit Plan fields:**
  - `"conversion_angle": true`
  - `"conversion_topic": "broker_account" | "demo_practice" | "live_community"`
- **CTA & Compliance rules:**
  - End with a short, honest pointer to the single 3-step landing page (`/empieza/` for ES, `/start/` for EN) using `"el link está en el perfil"` (never `"en bio"`).
  - Zero profit guarantees, zero invented win rates, zero hype or urgency pressure.
  - Keep exactly one `"Solo educativo."` (ES) or `"Educational only."` (EN) disclaimer and the standard affiliate disclosure in the description.

## Challenge Episode Broker Scoreboard

- Fetch challenge data with `challenge_series.fetch_vg_sniper_stats()`, then build the plan's scoreboard with `build_challenge_scoreboard()`. The balance comes from the sanitized broker health response; daily and total results are differences between real broker balances.
- Rendering a `challenge_episode` refetches broker data and rejects a saved scoreboard that no longer matches it.
- `preserve_end_tail_s`: optional duration, up to `0.75` seconds, of source video and natural audio to retain after the final speech interval. Extend `end_s` enough to include that tail.
