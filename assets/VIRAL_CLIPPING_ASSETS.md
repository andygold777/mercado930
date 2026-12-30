# Viral clipping assets

GitHub Actions checks out this repository and looks for the viral Shorts media on disk.
These files **are committed** and are enough for OpusClip B-roll, Andres shirt hooks, and the closing CTA overlay:

| Asset | Repo path |
|---|---|
| Andres talking hooks (7 shirts, VG chest logo, dark brown eyes) | `assets/andres_talking/talk_react_*.mp4` |
| OpusClip B-rolls | `assets/opus_broll/broll_*.mp4` |
| Higgsfield fallback B-rolls | `automation/assets/broll_higgsfield/hf_morning_*.mp4` |

## Committed clean six-panel Coach Zuri clips

The following clean six-panel clips are committed to git, with the Coach's original video and audio.
GitHub Actions uses them when YouTube cannot be downloaded (for example, when `YT_COOKIES_TXT` is empty).
Their verified English transcripts and Spanish captions are in `automation/zuri_clip_pool.json` under `live_stream_clips`.

| Clip ID | Committed file |
|---|---|
| `live_nas_atm_risk_pullback` | `assets/class_clips/Or3PKqruydQ_nas_atm.mp4` |
| `live_spx_paired_accuracy` | `assets/class_clips/Or3PKqruydQ_spx_pair.mp4` |
| `live_demo_stop_risking_all` | `assets/class_clips/Or3PKqruydQ_demo_practice.mp4` |

The selector prefers unused clips. Once all clean clips have been used, it reuses the least recently used
clean clip, so publication is not blocked. **More clean six-panel clips are needed for daily variety**:
with only three bundled windows, Spanish videos will start repeating after three posts.
To add one, verify that it is a six-panel chart recording without burned-in English text and has original audio,
add its verified cues and `fallback_video` to the manifest, add a `.gitignore` exception, and commit it.
Keep the committed clip pool small (under about 40 MB).

The `live_survival_account_rules` window (1599 s) shows an English-language application tour rather than
six charts, so it is not bundled. The War Room clips contain burned-in English text and are excluded from Spanish videos.

The Coach Zuri source class `assets/zuri/uoEznOQXQfI.mp4` remains gitignored and is downloaded from GitHub Release
`viral-assets-v1` (development-box copy: `/workspace/vg-clips/src/uoEznOQXQfI.mp4`).
The same release contains older silent copies of the NAS/ATM and SPX chart recordings; the workflow keeps the
committed clean clips and does not overwrite them with those release copies.

The renderer also accepts `ZURI_SOURCE_VIDEO`, `ZURI_SOURCE_DIR`, `CLASS_CLIPS_DIR`, `OPUS_BROLL_DIR`, and `V9_ASSETS_DIR`.
If the masters are still missing, it tries `yt-dlp` (YouTube often blocks GitHub-hosted runners unless `YT_COOKIES_TXT` is set).
When the Coach Zuri source video is still unavailable, viral clipping renders Format C (`candle_breakdown`) from the repo B-rolls instead of dropping to the old studio engine.

The files above are large. Commit them with Git LFS if they exceed GitHub's 100 MB blob limit, and keep `lfs: true` on `actions/checkout`.
