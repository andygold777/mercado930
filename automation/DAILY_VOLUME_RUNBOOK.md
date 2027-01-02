# Mercado 930 — Daily Volume Runbook (5 YT ES + 4 TikTok EN + 2–3 X)

## 1. Real Quota & Platform Limits (Verified)

### YouTube Data API v3 (`UCMMRqgos55yR-7Eu-t7Fd7A`)
- **Default project quota:** `10,000 units/day` (resets 00:00 Pacific Time).
- **Cost per upload:**
  - Zuri session or training Short: `videos.insert` (1,600) + `playlists.list` (1) + 2× `playlistItems.list` (2) + 2× `playlistItems.insert` (100, module + master `PLULjsBPg-tnk`) = **1,703 units**.
  - Challenge Short: `videos.insert` (1,600) + `playlists.list` (1) + `playlistItems.list` (1) + 1× `playlistItems.insert` (50, `PLVYJse4jyP4E`) = **1,652 units**.
- **Shared background workflows on the same GCP project:**
  - `community-comments.yml` (RSS discovery = 0u; max 3× `commentThreads.insert` @ 50u) = **≤150 units/day**.
  - `youtube-comment-replies.yml` (8 polls/day × 2u = 16u; ~10–15 replies/day × 50u) = **~516–766 units/day**.
- **Why 6 uploads/day fails:** `1,652 + 5×1,703 = 10,167 units` — exceeds 10,000 units before comments even run.
- **Safe daily cap (`MAX_ES_MULTICLIP_PER_DAY = 5`):**
  - 1 challenge + 4 Zuri Shorts (2 session + 2 training) = **8,464 units** (or 5 Zuri Shorts on non-trade days = **8,515 units**).
  - Plus background comments (~666–916u) = **~9,130–9,431 units/day**, leaving **~570–870 units/day** headroom.
  - *Note:* If `shorts-autopost-en.yml` is later enabled on the same GCP project, either move EN to its own GCP project or request a YouTube API quota increase before keeping ES at 5/day.

### Buffer Free Plan (Verified Live via `user-buffer`)
- **Account limits:** `3 channels max` (YouTube, X `6b307969ff36e1dda2f2ec16`, TikTok EN `6b30706d01be4a856c141adb`), **`10 scheduled posts per channel`** in queue at once.
- **Rate limits:** 150 req / 15 min, 600 req / day, 3,000 req / month.
- **Operational rule:** Schedule only **today's** posts in each run (4 TikTok EN = 4/10 slots; 2–3 X = 2–3/10 slots). Never pre-queue >2 days ahead on Buffer Free.

---

## 2. Daily Category Mix & Schedule (AST, UTC-4)

- **YouTube ES (5/day max, spaced 2.5h apart, 8 AM–10 PM AST):**
  - Default slots: `09:30`, `12:00`, `14:30`, `17:00`, `19:30` AST.
  - Mix on trading days: **1 `challenge`** (standalone VG Sniper $500 demo, never mixed into Zuri clips) + **2 `session`** (newest Coach Zuri live) + **2 `training`** (old Coach Zuri lives from `automation/state/training_backlog.json`).
  - Mix on non-trade / weekend days (0 challenge): **2–3 `session`** + **2–3 `training`** (capped at 5 total).
  - Every upload records `content_type` (`session` | `training` | `challenge`) in `automation/state/multiclip_published.json`.
  - Every `session` and `training` clip auto-registers into `automation/state/training_library.json` + its module playlist (`M1`–`M5`) + master playlist `PLULjsBPg-tnk`, and `multiclip-publish.yml` commits both `training_library.json` and `training_backlog.json` so `/curso/` grows automatically.
- **TikTok EN (`@andrewtradesdaily`, up to 4/day):** `10:00`, `13:30`, `17:00`, `20:30` AST via Buffer.
- **X (`@andreshiguera`, 2–3/day):** `09:45`, `14:45`, `19:45` AST tied to the day's main lessons with `https://207-246-95-46.sslip.io/go/empieza?utm_source=x&utm_medium=social&utm_campaign=daily_lesson&utm_content=<slug>`.

---

## 3. Recommended Routine Schedule: 2 Compact Batches Per Day

Verifying 5–6 videos with `watchVideo` in a single agent turn is slow and risks timeouts. Split into **2 fast batches/day** (2–3 videos per batch, every single clip still gated by `watchVideo`):

### Batch 1 — **11:00 AM AST** (Challenge + Session + Social AM)
1. **Pull latest `main`** in `/workspace/mercado930` and check remaining YouTube ES slots:
   ```bash
   git pull --ff-only origin main
   /workspace/mercado930-v4-venv/bin/python3 -c "import automation.multiclip_publish as mp; print('slots_left:', mp.remaining_daily_slots(), 'by_cat:', mp.daily_category_counts(mp.ast_date_str()))"
   ```
2. **Challenge episode (1/day when new demo trading day exists):**
   Follow `automation/CHALLENGE_DAILY_RUNBOOK.md` (discover -> render ES + EN -> `watchVideo` verify -> publish public ES to `PLVYJse4jyP4E` -> queue EN to TikTok via Buffer).
3. **Newest Zuri session clips (2 clips, `content_type: "session"`):**
   - List unclipped sessions:
     ```bash
     /workspace/mercado930-v4-venv/bin/python3 automation/multiclip_publish.py list-sessions --limit 5
     ```
   - Build `edit_plan.json` (2 clips, 40–55s, `content_type: "session"`), render via `multiclip_engine.py`, run technical verify + **`watchVideo` gate on both MP4s**.
   - Publish scheduled slots `12:00, 14:30` AST via `multiclip_publish.py run --skip-render --schedule-times 12:00,14:30`.
4. **Social AM:** Queue 1–2 TikTok EN posts (slots `10:00 / 13:30` AST) and 1–2 X lesson posts (slots `09:45 / 14:45` AST) using `automation/social_volume.py` (checking Buffer queued count < 10).

### Batch 2 — **5:00 PM AST** (Old Zuri Training + Social PM)
1. **Pull latest `main`** and verify remaining slots (`remaining_daily_slots()` should be 2):
   ```bash
   git pull --ff-only origin main
   /workspace/mercado930-v4-venv/bin/python3 automation/training_backlog.py next --count 2
   ```
2. **Render & verify 2 training clips (`content_type: "training"`):**
   - Build `edit_plan.json` with `content_type: "training"`, `backlog_id`, and `training_module` (`M1`–`M5` -> auto-mapped to `modulo-1-mentalidad-riesgo`..`modulo-5-operaciones-en-vivo`).
   - Render with `multiclip_engine.py`, run technical verification, and **run `watchVideo` on every clip before publishing**.
   - Publish scheduled slots `17:00, 19:30` AST via `multiclip_publish.py run --skip-render --schedule-times 17:00,19:30`.
   - On upload, `multiclip-publish.yml` automatically:
     - Adds each Short to its module playlist + master `PLULjsBPg-tnk`,
     - Appends the lesson to `automation/state/training_library.json`,
     - Marks the item `"published"` in `automation/state/training_backlog.json`,
     - Commits updated state to `main`.
3. **Social PM:** Queue remaining TikTok EN posts (up to 4/day total, slots `17:00, 20:30` AST) and 1 X lesson post (slot `19:45` AST).

---

## 4. Mandatory Quality & Compliance Gate (Every Clip)
- **`watchVideo` visual + audio verification** on every single rendered MP4 before upload.
- **Language separation:** ES has zero English leaks (only allowed tickers/terms: `SPX`, `NAS100`, `US30`, `ATM`, `VG`, `1%`, `9:30`, `RECAP 9:30 NY`, `CPI`, `NFP`, `FOMC`, `PCE`, `GDP`); EN has zero Spanish.
- **Single disclaimer:** `Solo educativo.` (ES) / `Educational only.` (EN).
- **Profile phrasing:** Always `en el perfil`, never `en bio`.
- **Affiliate disclosure** in every description; **no hype, no profit promises, no invented stats, no RPG words** (`Guild`, `Quest`, `Raid`, `gremio`).
- **Strict separation:** Challenge demo results are never mixed into Coach Zuri session or training clips.
- **Dedup & anti-repeat:** Never re-upload any `video_id:start-end` (±5s overlap) or repeat a title within 14 days.
