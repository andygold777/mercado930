#!/usr/bin/env python3
"""Phase 1 Shorts & Funnel: Whisper fallback, first comment, calculator CTA, scheduled_mode."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))

import clip_sync  # noqa: E402
import shorts_engine as se  # noqa: E402
import v9_renderer as vr  # noqa: E402
import whisper_transcript as wt  # noqa: E402

FAKE_CUES = [
    {"start": 1.0, "end": 3.0, "text": "Wait for the candle close on SPX."},
    {"start": 4.0, "end": 6.0, "text": "NAS100 confirmation after the 9:30 open."},
    {"start": 7.0, "end": 9.0, "text": "ATM signal is the first filter."},
    {"start": 10.0, "end": 12.0, "text": "Risk stays at 1 percent of real equity."},
    {"start": 13.0, "end": 15.0, "text": "VG colors mark the session bias."},
    {"start": 16.0, "end": 18.0, "text": "Never fight the arrow into the close."},
]


class _FakeResp:
    def __init__(self, payload: dict, status: int = 200):
        self._payload = payload
        self.status = status

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class WhisperFallbackTests(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp(prefix="whisper_fb_"))
        self.cache = self.td / "cache"
        self.cache.mkdir()
        self.env = mock.patch.dict(os.environ, {"WHISPER_TRANSCRIPT_CACHE": str(self.cache)})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_captions_win_before_whisper(self):
        whisper = mock.Mock(return_value=FAKE_CUES)
        cues, path = wt.load_class_cues(
            "https://www.youtube.com/watch?v=abcdefghijk",
            self.td / "work",
            caption_fn=lambda *_a, **_k: FAKE_CUES,
            whisper_fn=whisper,
        )
        self.assertEqual(path, "captions")
        self.assertEqual(len(cues), len(FAKE_CUES))
        whisper.assert_not_called()
        self.assertTrue((self.cache / "abcdefghijk.vtt").exists())

    def test_whisper_runs_when_captions_blocked(self):
        audio = self.td / "class.wav"
        audio.write_bytes(b"RIFF" + b"\x00" * 2000)

        def fake_download(url, dest, work=None, **_k):
            Path(dest).write_bytes(audio.read_bytes())
            return Path(dest)

        class Seg:
            def __init__(self, start, end, text):
                self.start = start
                self.end = end
                self.text = text

        class FakeModel:
            def __init__(self, *a, **k):
                self.kwargs = k

            def transcribe(self, path, **kwargs):
                segs = [Seg(c["start"], c["end"], c["text"]) for c in FAKE_CUES]
                return segs, {"language": "en"}

        with mock.patch.object(wt, "download_class_audio", side_effect=fake_download):
            cues = wt.transcribe_class_audio(
                "https://www.youtube.com/watch?v=abcdefghijk",
                self.td / "work",
                download_fn=fake_download,
                transcribe_fn=lambda p: wt.transcribe_audio_file(p, whisper_cls=FakeModel),
            )
        self.assertGreaterEqual(len(cues), 5)
        self.assertEqual(cues[0]["text"], FAKE_CUES[0]["text"])
        self.assertIn("start", cues[0])
        self.assertIn("end", cues[0])

        loaded, path = wt.load_class_cues(
            "https://www.youtube.com/watch?v=abcdefghijk",
            self.td / "work2",
            caption_fn=lambda *_a, **_k: [],
            whisper_fn=lambda *_a, **_k: FAKE_CUES,
        )
        self.assertEqual(path, "whisper")
        self.assertEqual(loaded[1]["text"], FAKE_CUES[1]["text"])

    def test_ytdlp_audio_retries_player_clients(self):
        calls = []

        def runner(cmd, timeout=0, capture_output=True, text=True):
            calls.append(cmd)
            client = "android"
            for part in cmd:
                if isinstance(part, str) and part.startswith("youtube:player_client="):
                    client = part.split("=", 1)[1]
            proc = mock.Mock()
            proc.returncode = 1
            proc.stderr = "Sign in to confirm you're not a bot"
            proc.stdout = ""
            if client == "ios":
                out = self.td / "class_audio_ios.m4a"
                out.write_bytes(b"\x00" * 4000)
                proc.returncode = 0
                proc.stderr = ""
            return proc

        with mock.patch.object(clip_sync, "ytdlp_cmd", return_value=["yt-dlp"]):
            dest = wt.download_class_audio(
                "https://www.youtube.com/watch?v=abcdefghijk",
                self.td / "out.m4a",
                self.td,
                runner=runner,
            )
        self.assertTrue(dest.exists())
        clients = []
        for cmd in calls:
            for part in cmd:
                if isinstance(part, str) and part.startswith("youtube:player_client="):
                    clients.append(part.split("=", 1)[1])
        self.assertEqual(clients[0], "android")
        self.assertIn("ios", clients)

    def test_graceful_when_whisper_unavailable(self):
        with mock.patch.object(wt, "faster_whisper_available", return_value=False):
            cues, path = wt.load_class_cues(
                "https://www.youtube.com/watch?v=abcdefghijk",
                self.td / "work",
                caption_fn=lambda *_a, **_k: [],
                whisper_fn=lambda *_a, **_k: [],
            )
        self.assertEqual(cues, [])
        self.assertEqual(path, "")

    def test_same_class_cache_used_after_whisper_fails(self):
        wt.save_cached_cues("abcdefghijk", FAKE_CUES)
        cues, path = wt.load_class_cues(
            "https://www.youtube.com/watch?v=abcdefghijk",
            self.td / "work",
            caption_fn=lambda *_a, **_k: [],
            whisper_fn=lambda *_a, **_k: [],
        )
        self.assertEqual(path, "cache")
        self.assertEqual(len(cues), len(FAKE_CUES))

    def test_older_cached_class_only_after_both_fail(self):
        wt.save_cached_cues("oldclass001", FAKE_CUES)
        cues, path, vid = wt.load_class_cues_or_cached_class(
            "https://www.youtube.com/watch?v=newclass002",
            self.td / "work",
            caption_fn=lambda *_a, **_k: [],
            whisper_fn=lambda *_a, **_k: [],
        )
        self.assertEqual(path, "cached_class")
        self.assertEqual(vid, "oldclass001")
        self.assertEqual(len(cues), len(FAKE_CUES))

    def test_renderer_uses_whisper_helper(self):
        src = (ROOT / "v9_renderer.py").read_text(encoding="utf-8")
        self.assertIn("whisper_transcript", src)
        self.assertIn("older cached class", src)

    def test_requirements_include_faster_whisper(self):
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertIn("faster-whisper", text)


class FirstCommentTests(unittest.TestCase):
    def test_spanish_and_english_copy_are_separated(self):
        es = se.first_comment_text("es")
        en = se.first_comment_text("en")
        self.assertIn("utm_medium=first_comment", es)
        self.assertIn("/es/calculadora/", es)
        self.assertIn("https://t.me/mercado930", es)
        self.assertIn("Solo educativo.", es)
        self.assertNotIn("en bio", es.lower())
        self.assertNotIn("Educational only.", es)
        self.assertNotIn("/calculator/?", es)
        se.assert_no_english_leak(es.split("http")[0])

        self.assertIn("/calculator/?", en)
        self.assertIn("utm_campaign=daily_short", en)
        self.assertIn("Educational only.", en)
        self.assertNotIn("Solo educativo.", en)
        self.assertNotIn("/es/calculadora/", en)
        self.assertNotIn("en bio", en.lower())
        self.assertNotRegex(en, r"[áéíóúñ¿¡]")

    def test_posts_comment_after_video_id(self):
        captured = {}

        def opener(req, timeout=30):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["auth"] = req.headers.get("Authorization")
            return _FakeResp({"id": "thread1", "snippet": {"topLevelComment": {"id": "cmt1"}}})

        result = se.post_youtube_first_comment(
            "vid12345678", "es", dry_run=False, token="tok", opener=opener,
        )
        self.assertIsNotNone(result)
        self.assertIn("commentThreads", captured["url"])
        self.assertEqual(captured["body"]["snippet"]["videoId"], "vid12345678")
        text = captured["body"]["snippet"]["topLevelComment"]["snippet"]["textOriginal"]
        self.assertIn("Solo educativo.", text)
        self.assertEqual(captured["auth"], "Bearer tok")

    def test_403_is_graceful(self):
        def opener(req, timeout=30):
            raise urllib.error.HTTPError(
                req.full_url, 403, "Forbidden", hdrs=None, fp=io.BytesIO(b'{"error":"insufficientPermissions"}'),
            )

        result = se.post_youtube_first_comment(
            "vid12345678", "en", dry_run=False, token="tok", opener=opener,
        )
        self.assertIsNone(result)

    def test_401_is_graceful(self):
        def opener(req, timeout=30):
            raise urllib.error.HTTPError(
                req.full_url, 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"nope"),
            )

        self.assertIsNone(
            se.post_youtube_first_comment("vid12345678", "es", token="tok", opener=opener)
        )

    def test_dry_run_skips_api(self):
        opener = mock.Mock(side_effect=AssertionError("must not call YouTube"))
        self.assertIsNone(
            se.post_youtube_first_comment("vid12345678", "es", dry_run=True, token="tok", opener=opener)
        )
        opener.assert_not_called()

    def test_main_upload_posts_first_comment(self):
        src = (ROOT / "shorts_engine.py").read_text(encoding="utf-8")
        self.assertIn("post_youtube_first_comment", src)
        upload_at = src.index('log(f"YouTube Short uploaded:')
        comment_at = src.index("post_youtube_first_comment(str(yt.get")
        self.assertGreater(comment_at, upload_at)


class CalculatorTelegramCardTests(unittest.TestCase):
    def test_spanish_card_sits_under_calculator_output(self):
        html = (REPO / "site" / "es" / "calculadora" / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="tg-bridge"', html)
        self.assertIn("Recibe gratis el resumen diario de las 9:30 NY y el link del live en Telegram", html)
        self.assertIn("https://t.me/mercado930", html)
        readout = html.index('id="out-lots"')
        card = html.index('class="tg-bridge"')
        cta = html.index('class="cta-grid"')
        self.assertLess(readout, card)
        self.assertLess(card, cta)
        self.assertNotIn("Get the free daily", html)
        self.assertNotIn("Join @mercado930", html)
        self.assertIn('id="risk-form"', html)
        self.assertIn("https://whop.com/biz_96CtR6dCCIlqad?a=andreshiguera", html)

    def test_english_card_sits_under_calculator_output(self):
        html = (REPO / "site" / "calculator" / "index.html").read_text(encoding="utf-8")
        self.assertIn('class="tg-bridge"', html)
        self.assertIn("Get the free daily 9:30 NY recap and live updates on Telegram", html)
        self.assertIn("https://t.me/mercado930", html)
        self.assertIn("Join @mercado930", html)
        readout = html.index('id="out-lots"')
        card = html.index('class="tg-bridge"')
        cta = html.index('class="cta-grid"')
        self.assertLess(readout, card)
        self.assertLess(card, cta)
        self.assertNotIn("Recibe gratis", html)
        self.assertNotIn("Entrar a @mercado930", html)
        self.assertIn('id="risk-form"', html)

    def test_card_styles_are_rounded_art_deco(self):
        css = (REPO / "site" / "assets" / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".tg-bridge", css)
        self.assertIn("border-radius: var(--radius-lg)", css)
        block = css.split(".tg-bridge", 1)[1][:500]
        self.assertIn("border-radius", block)


class WorkflowScheduledModeTests(unittest.TestCase):
    def test_workflow_dispatch_supports_scheduled_mode(self):
        text = (REPO / ".github" / "workflows" / "shorts-autopost.yml").read_text(encoding="utf-8")
        self.assertIn("scheduled_mode:", text)
        self.assertIn("default: false", text)
        self.assertIn('SCHEDULED_MODE: ${{ inputs.scheduled_mode }}', text)
        self.assertIn('args+=(--scheduled)', text)
        self.assertIn("faster-whisper", (ROOT / "requirements.txt").read_text(encoding="utf-8"))
        self.assertIn("Cache Whisper model", text)
        self.assertIn("WHISPER_CACHE_DIR", text)
        self.assertIn('python3 automation/shorts_engine.py --mode auto --lang es --scheduled', text)

    def test_exact_trigger_docs_have_curl(self):
        text = (REPO / "docs" / "exact-trigger.md").read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch", text)
        self.assertIn("scheduled_mode", text)
        self.assertIn("shorts-autopost.yml/dispatches", text)
        self.assertIn("curl", text)


class ClipSyncWhisperHookTests(unittest.TestCase):
    def test_missing_network_subs_try_whisper_helper(self):
        src = (ROOT / "clip_sync.py").read_text(encoding="utf-8")
        self.assertIn("whisper_transcript", src)


if __name__ == "__main__":
    unittest.main()
