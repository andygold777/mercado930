# Reto demo $500 con las reglas de Zuri — Daily Runbook

Publish one standalone challenge episode per day, as its own video. Keep this series completely separate from Coach Zuri lesson clips and the Método Zuri playlists. Reserve one of the **3 shared Mercado 930 uploads per AST day** for the challenge, leaving up to 2 for Zuri lesson clips.

- ES: YouTube Mercado 930 `UCMMRqgos55yR-7Eu-t7Fd7A`, public playlist **Reto demo $500 con las reglas de Zuri**.
- EN: TikTok `@andrewtradesdaily` through Buffer (`user-Buffer`), organization `6b2ef5e2a5ce6d526cb71252`, channel `6b30706d01be4a856c141adb`.
- Read-only access to VG Sniper. Never touch `/workspace/mercado930-v4` or `trade4me-copier.service`.
- Never show account numbers, emails, webhooks, secrets, or Telegram signal links.

## 1. Update the repository and select the next day

Run after noon New York time. The CLI rejects today's session before then or while positions are open.

```bash
set -e
cd /workspace/mercado930
git branch --show-current   # must be main
git pull --ff-only origin main
PY=/workspace/mercado930-v4-venv/bin/python
$PY automation/challenge_series.py status
$PY automation/challenge_series.py next
```

`status` lists published YouTube episodes and recorded TikTok posts, plus remaining daily upload slots.
If a published episode has no TikTok record, finish its English version (step 5) rather than creating a duplicate.

`next` reads:
- `ssh trade4me-vps 'node /opt/vg-sniper/stats.mjs --footage'`
- `http://127.0.0.1:8788/health`, filtered on the VPS to `balance`, `equity`, `openPositions`, and `weeklyPnl` (plus sanitized historical balances from the existing broker reader).
- Entry and exit timestamps only, from the remote trade journal.

It selects the oldest unpublished completed trading day, starting with Day 3 (2026-12-30). Weekends and configured US holidays are skipped. A trading day without trades is still an episode about waiting. Today becomes eligible after noon New York time if there are no open positions.
If the result is `nothing_to_publish`, stop. If `remaining_daily_slots` is 0, do not generate paid audio; publish on a later day.
An existing plan is reused. Only pass `--force` to rebuild an unpublished plan; previous files are moved into a `stale-*` folder.

Save the returned `episode_dir`:
```bash
EP=/workspace/mercado930-samples/challenge-daily/day04_2026-12-31   # replace with returned episode_dir
```

## 2. Review scripts and generate the Cillian voice

1. Read `$EP/plan.json`, `$EP/script_es.txt`, and `$EP/script_en.txt`.
2. Check every statement against the real scoreboard. Edit the script files if needed to keep the narration conversational, energetic, and varied. Aim for about 105–120 written words (spoken numbers take longer); the final video must be **40–55 seconds**, strictly under 60.
3. After any script edit, regenerate the speech text:
   ```bash
   $PY automation/challenge_series.py refresh-tts --episode-dir "$EP"
   ```
4. The **agent** calls the Higgsfield MCP connector. The CLI does not generate the approved voice itself. For each language, use the contents of `$EP/tts_es.txt` or `$EP/tts_en.txt` (numbers spelled out) in this `params` object:
   ```json
   {
        "model": "elevenlabs_v4_turbo",
        "use_case": "voiceover",
        "voice_type": "preset",
        "voice_id": "d8ba9f14-8a24-44db-932b-99e16c45bd32",
        "prompt": "<contents of tts_es.txt or tts_en.txt>"
      }
   ```
5. First call Higgsfield `estimate_audio_cost` with those params. Day 3 cost about **2–2.25 credits per language**. Then call `generate_audio` once per language. Reuse existing audio whenever the script has not changed. If a request times out, check the existing job before generating again.
6. Download the resulting audio to `$EP/voice_es.mp3` and `$EP/voice_en.mp3`. No new Higgsfield image or video generation is needed; cached reaction loops rotate automatically.
7. Do not publish the robotic edge-tts fallback. The render command stops if either requested voice file is missing.

## 3. Render and verify

```bash
$PY automation/challenge_series.py render --episode-dir "$EP" --lang both
```

Custom voice paths can be passed with `--voice-es /path/es.mp3` and `--voice-en /path/en.mp3`. Use `--lang es` or `--lang en` to rerender only one language.

The renderer transcribes the voice, aligns captions, and writes `$EP/daily_render.json`. Before publishing:
- Both `renders.es.verification.passed` and `renders.en.verification.passed` must be true.
- Each video must be 1080×1920, 40–55 seconds, with no black flashes, and use `voice_provider: higgsfield`.
- Watch each final file with **watchVideo** and inspect `$EP/frames`. Check pronunciation, especially numbers; captions must match speech; entry, exit, and balance changes must appear when spoken; a no-trade day must not show trade markers.
- Spanish content must be Spanish only (except standard tickers and terms). English content must be English only.
- No profit guarantees or hype, no invented data, no invented win rates.
- Spanish copy says **Cuenta demo**, exactly one **Solo educativo.**, and **enlace en el perfil** (never "en bio"). English says **Educational only.** and **link in profile**.
- Both include the affiliate disclosure in their language.
- Title, description, and narration describe what actually happened in that session.

Optional metadata edits: `metadata.title` and `metadata.description` in `$EP/plan.json`. Keep the session-date line, which is also used to detect duplicate uploads. Edit `$EP/tiktok_caption.txt` for TikTok.

## 4. Publish Spanish YouTube video

```bash
$PY automation/challenge_series.py publish --episode-dir "$EP" --dry-run
$PY automation/challenge_series.py publish --episode-dir "$EP" --verified
```

The dry run stays local. The real command stages the verified video in a temporary GitHub prerelease and dispatches `.github/workflows/challenge-publish.yml`. The workflow:
1. Confirms the YouTube channel is Mercado 930 and checks for an existing upload of the same session.
2. Enforces the shared maximum of 3 uploads per AST day and one challenge episode per publishing day.
3. Uploads the Spanish video as **public** immediately.
4. Records it in `automation/state/multiclip_published.json`, both in `days` (daily count) and in the permanent `challenge_episodes` map keyed by episode date.
5. Finds or creates the public playlist **Reto demo $500 con las reglas de Zuri**, adds the video, and commits the ledger and `automation/state/challenge_playlist_state.json`.

The command waits, pulls `main`, and prints the YouTube ID, URL, privacy, and playlist ID. Confirm `privacyStatus` is `public`.

YouTube description must contain:
- `https://207-246-95-46.sslip.io/go/empieza?utm_source=youtube&utm_medium=short&utm_campaign=reto500`
- `Algunos enlaces son de afiliado y puedo recibir comisión sin costo extra para ti.`

## 5. English TikTok

1. Run `$PY automation/challenge_series.py status`. If `tiktok` already contains the episode date, do not queue it again.
2. Check Buffer `list_posts` for the same episode on the English TikTok channel.
3. Either upload the English MP4 directly with Buffer `upload_asset` (`organizationId` plus `file: {name, size}`, then PUT the file to the returned upload URL), or host it:
   ```bash
   $PY automation/challenge_series.py stage-tiktok --episode-dir "$EP"
   ```
   and pass the returned public URL to Buffer `upload_asset`. Wait until the asset is ready.
4. Call Buffer `create_post`:
   ```json
   {
        "channelId": "6b30706d01be4a856c141adb",
        "schedulingType": "automatic",
        "mode": "customScheduled",
        "dueAt": "YYYY-MM-DDT21:00:00-04:00",
        "text": "<contents of tiktok_caption.txt>",
        "assets": [{"video": {"id": "<Buffer asset id>"}}],
        "metadata": {"tiktok": {"title": "<english title>"}}
      }
   ```
   Use 9:00 PM AST, or the next sensible unoccupied slot if that time has passed.
5. Record the result and commit it:
   ```bash
   $PY automation/challenge_series.py record-tiktok --date YYYY-MM-DD --buffer-post-id <id> --scheduled-at YYYY-MM-DDT21:00:00-04:00 --commit
   ```

## 6. Failure handling

- Never delete a ledger entry to retry a publication.
- If publishing fails or times out, inspect the GitHub Actions run and run `git pull --ff-only origin main`, then `$PY automation/challenge_series.py status`.
- The workflow commits the ledger even if adding the video to the playlist fails after upload. Rerunning `publish` for an episode that is recorded without a playlist repairs the playlist without uploading again.
- If the episode is already recorded with a playlist, `publish` returns `already_published`.
- Check the channel on YouTube before retrying an upload whose result is unknown.
