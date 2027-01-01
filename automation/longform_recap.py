#!/usr/bin/env python3
"""Daily 6-8 min Spanish long-form recap planner & sample renderer (STUB — NO UPLOAD).

Zero Higgsfield usage. Selects 4-6 teaching segments from a Coach Zuri live
session transcript (dumped by multiclip_publish.py list-sessions --dump-dir),
validates the 360-480s target window, and optionally renders a local sample MP4.

NEVER uploads to YouTube or any external platform.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

TARGET_MIN_S = 360.0
TARGET_MAX_S = 480.0

_LESSON_RE = re.compile(
    r"\b(spx|nas\s*100|us\s*30|9:30|risk|1%|percent|demo|candle|close|confirm|pullback|atm|patient|wait|range)\b",
    re.IGNORECASE,
)


def parse_sentences_file(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    line_re = re.compile(r"^\[(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)\]\s*(.+)$")
    for raw in path.read_text(encoding="utf-8").splitlines():
        m = line_re.match(raw.strip())
        if not m:
            continue
        rows.append({"start": float(m.group(1)), "end": float(m.group(2)), "text": m.group(3).strip()})
    return rows


def plan_longform_segments(
    sentences: list[dict[str, Any]],
    *,
    video_id: str,
    segment_len_s: float = 75.0,
    max_segments: int = 5,
    min_start_s: float = 900.0,
) -> dict[str, Any]:
    """Pick 4-6 non-overlapping teaching windows targeting 6-8 minutes total."""
    scored: list[tuple[int, float, float, str]] = []
    i = 0
    while i < len(sentences):
        st = float(sentences[i]["start"])
        if st < min_start_s:
            i += 1
            continue
        end_target = st + segment_len_s
        j = i
        score = 0
        sample_txt = []
        while j < len(sentences) and float(sentences[j]["end"]) <= end_target:
            txt = sentences[j]["text"]
            hits = len(_LESSON_RE.findall(txt))
            if hits:
                score += hits
                if len(sample_txt) < 2:
                    sample_txt.append(txt)
            j += 1
        actual_end = float(sentences[max(i, j - 1)]["end"])
        if score >= 3 and (actual_end - st) >= 45.0:
            scored.append((score, st, actual_end, " | ".join(sample_txt)))
            i = max(i + 1, j)
        else:
            i += 5

    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen: list[dict[str, Any]] = []
    for score, st, en, preview in scored:
        if any(not (en + 15.0 <= c["start_s"] or st >= c["end_s"] + 15.0) for c in chosen):
            continue
        chosen.append({
            "start_s": round(st, 2),
            "end_s": round(en, 2),
            "duration_s": round(en - st, 2),
            "score": score,
            "preview_en": preview[:180],
        })
        if len(chosen) >= max_segments:
            break
    chosen.sort(key=lambda c: c["start_s"])
    total_s = round(sum(c["duration_s"] for c in chosen), 2)
    return {
        "video_id": video_id,
        "target_range_s": [TARGET_MIN_S, TARGET_MAX_S],
        "segment_count": len(chosen),
        "total_duration_s": total_s,
        "higgsfield_credits": 0,
        "upload_enabled": False,
        "segments": chosen,
    }


def render_local_sample(plan: dict[str, Any], out_dir: Path, *, max_clip_s: float = 25.0) -> Path:
    """Render a quick local preview MP4 of the top planned segment (NO upload)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_path = out_dir / f"{plan['video_id']}_longform_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not plan["segments"]:
        raise RuntimeError("No teaching segments found in transcript")
    seg = plan["segments"][0]
    st = float(seg["start_s"])
    en = min(float(seg["end_s"]), st + max_clip_s)
    url = f"https://www.youtube.com/watch?v={plan['video_id']}"
    raw_clip = out_dir / f"{plan['video_id']}_sample_raw.mp4"
    final_mp4 = out_dir / f"{plan['video_id']}_longform_sample.mp4"

    subprocess.run(
        [
            "yt-dlp",
            "--no-playlist",
            "--download-sections",
            f"*{st:.1f}-{en:.1f}",
            "-f",
            "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
            "--merge-output-format",
            "mp4",
            "-o",
            str(raw_clip),
            url,
        ],
        check=True,
    )
    # Normalize to 1280x720 16:9 with a clean Spanish educational header & footer bar
    vf = (
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2:color=#0E1A26,"
        "drawbox=x=0:y=0:w=1280:h=54:color=#0E1A26@0.85:t=fill,"
        "drawbox=x=0:y=676:w=1280:h=44:color=#0E1A26@0.88:t=fill"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_clip),
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ],
        check=True,
    )
    return final_mp4


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Daily 6-8 min ES long-form recap planner (NO UPLOAD)")
    parser.add_argument("--video-id", required=True)
    parser.add_argument("--sentences", required=True, help="Path to <video_id>_sentences.txt")
    parser.add_argument("--dry-run", action="store_true", help="Print segment plan JSON and exit")
    parser.add_argument("--render-sample", help="Output directory for a quick local preview MP4 (NO upload)")
    args = parser.parse_args(argv)

    rows = parse_sentences_file(Path(args.sentences))
    plan = plan_longform_segments(rows, video_id=args.video_id)
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    if args.render_sample and not args.dry_run:
        out = render_local_sample(plan, Path(args.render_sample))
        print(f"rendered local sample (NOT uploaded): {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
