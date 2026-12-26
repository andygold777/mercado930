# Viral clipping assets

GitHub Actions checks out this repository and looks for the viral Shorts media on disk.
These files **are committed** and are enough for OpusClip B-roll, Andres shirt hooks, and the closing CTA overlay:

| Asset | Repo path |
|---|---|
| Andres talking hooks (7 shirts, VG chest logo, dark brown eyes) | `assets/andres_talking/talk_react_*.mp4` |
| OpusClip B-rolls | `assets/opus_broll/broll_*.mp4` |
| Higgsfield fallback B-rolls | `automation/assets/broll_higgsfield/hf_morning_*.mp4` |

These Coach Zuri masters are hosted on GitHub Release `viral-assets-v1` (to keep git history clean) and downloaded automatically by `.github/workflows/shorts-autopost.yml` into gitignored paths:

| Missing master | Development-box path | Place the file here for CI |
|---|---|---|
| Coach Zuri source class (real voice + timestamps in `automation/zuri_clip_pool.json`) | `/workspace/vg-clips/src/uoEznOQXQfI.mp4` | `assets/zuri/uoEznOQXQfI.mp4` |
| NAS/ATM chart recording | `/workspace/v9-assets/class_clips/Or3PKqruydQ_nas_atm.mp4` | `assets/class_clips/Or3PKqruydQ_nas_atm.mp4` |
| SPX pair chart recording | `/workspace/v9-assets/class_clips/Or3PKqruydQ_spx_pair.mp4` | `assets/class_clips/Or3PKqruydQ_spx_pair.mp4` |

The renderer also accepts `ZURI_SOURCE_VIDEO`, `ZURI_SOURCE_DIR`, `CLASS_CLIPS_DIR`, `OPUS_BROLL_DIR`, and `V9_ASSETS_DIR`.
If the masters are still missing, it tries `yt-dlp` (YouTube often blocks GitHub-hosted runners unless `YT_COOKIES_TXT` is set).
When the Coach Zuri source video is still unavailable, viral clipping renders Format C (`candle_breakdown`) from the repo B-rolls instead of dropping to the old studio engine.

The files above are large. Commit them with Git LFS if they exceed GitHub's 100 MB blob limit, and keep `lfs: true` on `actions/checkout`.
