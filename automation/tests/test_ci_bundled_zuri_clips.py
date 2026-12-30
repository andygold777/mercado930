import asyncio
import datetime as dt
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import shorts_engine
import tts_retry
import viral_clipping as vc
import zuri_live_clipper as zlc

REPO = Path(__file__).resolve().parents[2]
BUNDLED = {
    "live_nas_atm_risk_pullback": "assets/class_clips/Or3PKqruydQ_nas_atm.mp4",
    "live_spx_paired_accuracy": "assets/class_clips/Or3PKqruydQ_spx_pair.mp4",
    "live_demo_stop_risking_all": "assets/class_clips/Or3PKqruydQ_demo_practice.mp4",
}


class BundledZuriClipsTests(unittest.TestCase):
    def test_clean_clips_and_transcripts_are_tracked_and_resolvable(self):
        manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        clips = {c["id"]: c for c in manifest["live_stream_clips"]}
        tracked = subprocess.run(
            ["git", "ls-files", "--", "assets/class_clips", "automation/zuri_clip_pool.json"],
            cwd=REPO, capture_output=True, text=True,
        )
        for cid, rel in BUNDLED.items():
            with self.subTest(clip=cid):
                ignored = subprocess.run(
                    ["git", "check-ignore", "-q", "--no-index", rel], cwd=REPO, capture_output=True
                )
                if ignored.returncode != 128:
                    self.assertEqual(ignored.returncode, 1, f"{rel} is still gitignored")
                if tracked.returncode == 0 and (REPO / ".git").exists():
                    self.assertIn(rel, tracked.stdout.splitlines())
                    self.assertIn("automation/zuri_clip_pool.json", tracked.stdout.splitlines())
                c = clips[cid]
                self.assertEqual(c["fallback_video"], rel)
                self.assertEqual(c["layout"], "six_panel_split")
                self.assertTrue(c["transcript_verified"])
                self.assertFalse(zlc.has_burned_english_text(c))
                self.assertTrue(c["cues_en"] and c["cues_es"])
                with mock.patch.object(vc, "chart_source_search_dirs", return_value=(REPO / "assets" / "class_clips",)):
                    resolved = vc.resolve_chart_source_path(str(REPO / rel))
                self.assertIsNotNone(resolved)
                info = zlc.probe_streams(resolved)
                self.assertTrue(info["has_video"] and info["has_audio"])
                self.assertGreaterEqual(info["duration"], 40)
        ignored_other = subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", "assets/class_clips/other_download.mp4"],
            cwd=REPO, capture_output=True,
        )
        if ignored_other.returncode != 128:
            self.assertEqual(ignored_other.returncode, 0)
        self.assertLess(sum((REPO / rel).stat().st_size for rel in BUNDLED.values()), 40_000_000)

    def test_workflow_preserves_committed_clips_instead_of_silent_release_copies(self):
        workflow = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        start = workflow.index("          download_asset() {")
        end = workflow.index('          download_asset "uoEznOQXQfI.mp4"', start)
        function = "\n".join(line[10:] for line in workflow[start:end].splitlines())
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "clip.mp4"
            dest.write_bytes(b"committed clean clip")
            script = (
                "set -eu\n" + function + "\n"
                + 'gh() { echo "unexpected release download" >&2; return 99; }\n'
                + f'download_asset clip.mp4 "{td}" 1 true\n'
            )
            result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(dest.read_bytes(), b"committed clean clip")
        for rel in list(BUNDLED.values())[:2]:
            self.assertIn(f'download_asset "{Path(rel).name}" "assets/class_clips" 1000000 true', workflow)

    def test_spanish_local_pool_keeps_rotating_after_every_clip_was_used(self):
        manifest = json.loads((REPO / "automation" / "zuri_clip_pool.json").read_text(encoding="utf-8"))
        pool = [c for c in manifest["live_stream_clips"] if c["id"] in BUNDLED]
        history = []
        selected = []
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "history.json"
            for day in range(len(pool) * 3):
                c = zlc.select_unclipped_live_moment(
                    {"live_stream_clips": pool}, "es", dt.date(2026, 12, 30) + dt.timedelta(days=day),
                    history=history, slot="midday_recap",
                )
                selected.append(c["id"])
                history = zlc.record_used_moment(
                    video_id=c["video_id"], start_s=c["start_s"], end_s=c["end_s"],
                    clip_id=c["id"], lang="es", path=path,
                )
        for i in range(0, len(selected), len(pool)):
            self.assertEqual(set(selected[i:i + len(pool)]), set(BUNDLED))

    def test_safety_fallback_uses_least_recently_used_clean_clip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "history.json"
            manifest = vc.load_zuri_manifest()
            clips = {c["id"]: c for c in manifest["live_stream_clips"]}
            for cid in ("live_nas_atm_risk_pullback", "live_demo_stop_risking_all", "live_spx_paired_accuracy"):
                c = clips[cid]
                zlc.record_used_moment(
                    video_id=c["video_id"], start_s=c["start_s"], end_s=c["end_s"],
                    clip_id=cid, lang="es", path=path,
                )

            @vc._conversion_safety_fallback
            def render(lang, work, clip_id=None, history_path=None):
                if clip_id is None:
                    raise zlc.ConversionSafetyError("initial failure")
                return {"clip_id": clip_id}

            bundled = set(BUNDLED.values())
            original_resolve = vc.resolve_chart_source_path

            def resolve_bundled(raw):
                return original_resolve(raw) if str(raw) in bundled else None

            with mock.patch.object(vc, "resolve_chart_source_path", side_effect=resolve_bundled):
                result = render("es", Path(td), history_path=path)
            self.assertEqual(result["clip_id"], "live_nas_atm_risk_pullback")


class ConnectionClosedBeforeAudio(Exception):
    pass


class EdgeTTSRetryTests(unittest.TestCase):
    def fake_edge(self, failures, error=ConnectionClosedBeforeAudio):
        state = {"calls": 0}

        class Communicate:
            def __init__(self, text, voice=None, **kwargs):
                state["calls"] += 1
                self.attempt = state["calls"]

            async def stream(self):
                word = "parcial" if self.attempt <= failures else "completo"
                yield {"type": "WordBoundary", "offset": 0, "duration": 1_000_000, "text": word}
                if self.attempt <= failures:
                    yield {"type": "audio", "data": b"partial"}
                    raise error("close code 1006")
                yield {"type": "audio", "data": b"complete"}

        return types.SimpleNamespace(Communicate=Communicate), state

    def run_with_fake(self, fake, callback):
        delays = []

        async def no_sleep(delay):
            delays.append(delay)

        with mock.patch.dict(sys.modules, {"edge_tts": fake}), mock.patch.object(tts_retry.asyncio, "sleep", no_sleep):
            result = callback()
        return result, delays

    def test_viral_tts_retries_with_fresh_audio_and_timings(self):
        fake, state = self.fake_edge(2)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "voice.mp3"
            result, delays = self.run_with_fake(
                fake, lambda: vc._synthesize_tts_with_timings("Hola", "es", out)
            )
            self.assertEqual(out.read_bytes(), b"complete")
            self.assertEqual([w["text"] for w in result[1]], ["completo"])
        self.assertEqual(state["calls"], 3)
        self.assertEqual(delays, [1.0, 2.0])

    def test_shorts_engine_tts_retries_and_discards_partial_audio(self):
        fake, state = self.fake_edge(1)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "voice.mp3"
            words, delays = self.run_with_fake(
                fake, lambda: asyncio.run(shorts_engine.tts_words("Hola", "es-MX-JorgeNeural", "+8%", out))
            )
            self.assertEqual(out.read_bytes(), b"complete")
            self.assertEqual([w[2] for w in words], ["completo"])
        self.assertEqual(state["calls"], 2)
        self.assertEqual(delays, [1.0])

    def test_tts_stops_after_three_attempts(self):
        fake, state = self.fake_edge(10)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ConnectionClosedBeforeAudio):
                self.run_with_fake(
                    fake, lambda: vc._synthesize_tts_with_timings("Hola", "es", Path(td) / "voice.mp3")
                )
        self.assertEqual(state["calls"], 3)

    def test_tts_does_not_retry_nontransient_errors(self):
        fake, state = self.fake_edge(10, error=ValueError)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                self.run_with_fake(
                    fake, lambda: vc._synthesize_tts_with_timings("Hola", "es", Path(td) / "voice.mp3")
                )
        self.assertEqual(state["calls"], 1)
