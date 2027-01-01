# Daily 6–8 Min Spanish Long-Form Recap — Spec (Draft / No Auto-Upload)

## Objective
Produce one daily 6–8 minute horizontal (16:9, 1920×1080) Spanish-captioned recap video from Coach Zuri's latest YouTube live session (`@vectorgames_`) with **zero Higgsfield usage** and **zero automatic uploads** until reviewed and approved by Andres.

## Format & Pacing (360–480 seconds)
1. **Cold Hook (0:00–0:20):** Strongest real Coach Zuri quote from the session with Spanish headline overlay (no slow intro).
2. **4 to 6 Curated Teaching Segments (5:00–7:00 total):**
   - Continuous 55–95s segments selected from the session transcript (prioritizing 9:30 NY open analysis, SPX/NAS100/US30 confirmation, ATM/VG patience, and 1% risk discipline).
   - Brief 2-second clean editorial chapter card between segments (navy/gold Mercado 930 palette, Spanish chapter title, zero flashing).
   - Accurate Spanish burned-in subtitles (ASS format) synced to Zuri's real English audio — same glossary and anti-English-leak checks as the Shorts engine.
3. **Calm Closing Card (last 15s):** Summary of the 3 session lessons + single pointer to `https://andygold777.github.io/mercado930/empieza/` ("el link está en el perfil") + single `"Solo educativo."` disclaimer.

## Technical Feasibility
- **Zero Higgsfield credits:** 100% real Coach Zuri live footage + programmatic ffmpeg chapter cards + ASS Spanish captions.
- **Inputs:** Uses existing `yt-dlp` + `ffmpeg` + `multiclip_publish.py list-sessions --dump-dir` transcripts already on the box.
- **Render speed:** Downloading 4–6 targeted timestamp ranges via `yt-dlp --download-sections` (instead of the whole 2-hour stream) and encoding at `libx264 -preset fast` takes ~2–4 minutes per 7-minute recap on CPU.
- **Safety:** `automation/longform_recap.py` is strictly a local planner/renderer stub — it has **no YouTube upload code** and writes only to local output directories (e.g. `/workspace/mercado930-samples/longform/`).

## Next Step Before Turning On
Review one rendered sample locally, approve pacing/captions/audio loudness (`-14 LUFS`), and only then decide whether to add an upload workflow.
