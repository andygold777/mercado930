import json
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import youtube_comment_replies as ycr


def test_language_detection_es_and_en():
    assert ycr.detect_comment_language("¿Dónde está la calculadora del 1%?", "es") == "es"
    assert ycr.detect_comment_language("Great breakdown! Where is the 1% risk calculator?", "es") == "en"
    assert ycr.detect_comment_language("🔥🔥🔥", "es") == "es"
    assert ycr.detect_comment_language("🔥🔥🔥", "en") == "en"
    assert ycr.detect_comment_language("Hola gracias por la explicación!", "en") == "es"


def test_spam_link_and_abuse_skipped():
    assert ycr.skip_reason_for_comment("Check https://scam.com now") == "SKIP_LINK"
    assert ycr.skip_reason_for_comment("Text me +1 809 555 1234") == "SKIP_PHONE_SPAM"
    assert ycr.skip_reason_for_comment("DM me on WhatsApp for 100% win forex signals") == "SKIP_SPAM"
    assert ycr.skip_reason_for_comment("This is a total scam bro") == "SKIP_ABUSE"
    assert ycr.skip_reason_for_comment("¿Cómo uso la calculadora del 1%?") is None


def test_all_templates_pass_compliance_and_brand_rules():
    for topic, variants in ycr.TEMPLATES_ES.items():
        assert len(variants) >= 4
        for v in variants:
            ycr.validate_reply_text(v, "es")
            assert "en bio" not in v.lower()
            assert "en la bio" not in v.lower()
            if topic != "general":
                assert "en el perfil" in v.lower()
            else:
                assert "en el perfil" not in v.lower()
    for topic, variants in ycr.TEMPLATES_EN.items():
        assert len(variants) >= 4
        for v in variants:
            ycr.validate_reply_text(v, "en")
            if topic != "general":
                assert "profile" in v.lower()
            else:
                assert "profile" not in v.lower()


def test_process_channel_threads_dedup_cap_and_unclassified_logging(tmp_path):
    channel_id = ycr.CHANNEL_ES_ID
    threads = [
        # Own comment -> skip
        {
            "id": "t_own",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": channel_id}, "authorDisplayName": "Mercado 930", "textOriginal": "Primer comentario"}
                },
            },
        },
        # Already replied by channel on YouTube -> skip
        {
            "id": "t_already",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": "UCuser1"}, "authorDisplayName": "User1", "textOriginal": "Qué broker usan?"}
                },
            },
            "replies": {"comments": [{"snippet": {"authorChannelId": {"value": channel_id}}}]},
        },
        # Spam -> skip
        {
            "id": "t_spam",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": "UCspam"}, "authorDisplayName": "Spam", "textOriginal": "Visit https://bad.io"}
                },
            },
        },
        # Valid calculator question
        {
            "id": "t_calc",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": "UCuser2"}, "authorDisplayName": "Ana", "textOriginal": "¿Dónde está la calculadora del 1%?"}
                },
            },
        },
        # Unclassified question -> reply + log for review
        {
            "id": "t_unclass",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": "UCuser3"}, "authorDisplayName": "Luis", "textOriginal": "¿A qué hora termina el live los viernes?"}
                },
            },
        },
        # Exceeds max_replies=2 -> SKIP_CAP
        {
            "id": "t_cap",
            "snippet": {
                "videoId": "v1",
                "topLevelComment": {
                    "snippet": {"authorChannelId": {"value": "UCuser4"}, "authorDisplayName": "Marta", "textOriginal": "Excelente video, gracias!"}
                },
            },
        },
    ]

    state = {"replied_thread_ids": [], "unclassified_questions": [], "runs": []}
    posted = []

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps(self._payload).encode("utf-8")

    def fake_opener(req, timeout=30):
        body = json.loads(req.data.decode("utf-8"))
        posted.append(body["snippet"])
        return FakeResp({"id": f"rep_{len(posted)}"})

    rep = ycr.process_channel_threads(
        threads,
        channel_id=channel_id,
        default_lang="es",
        state=state,
        max_replies=2,
        dry_run=False,
        token="tok",
        opener=fake_opener,
    )
    statuses = {a["thread_id"]: a["status"] for a in rep["actions"]}
    assert statuses["t_own"] == "SKIP_OWN"
    assert statuses["t_already"] == "SKIP_ALREADY_REPLIED"
    assert statuses["t_spam"] == "SKIP_LINK"
    assert statuses["t_calc"] == "REPLIED"
    assert statuses["t_unclass"] == "REPLIED"
    assert statuses["t_cap"] == "SKIP_CAP"
    assert rep["replied"] == 2
    assert len(posted) == 2
    assert len(state["unclassified_questions"]) == 1
    assert state["unclassified_questions"][0]["thread_id"] == "t_unclass"

    # Second run must not reply to t_calc or t_unclass again
    rep2 = ycr.process_channel_threads(
        threads,
        channel_id=channel_id,
        default_lang="es",
        state=state,
        max_replies=20,
        dry_run=False,
        token="tok",
        opener=fake_opener,
    )
    statuses2 = {a["thread_id"]: a["status"] for a in rep2["actions"]}
    assert statuses2["t_calc"] == "SKIP_ALREADY_REPLIED"
    assert statuses2["t_unclass"] == "SKIP_ALREADY_REPLIED"
    assert statuses2["t_cap"] == "REPLIED"


def test_sample_preview_runs_cleanly():
    rows = ycr.run_sample_preview()
    assert len(rows) == len(ycr.SAMPLE_COMMENTS)
    assert any(r["status"] == "SKIP_LINK" for r in rows)
    assert any(r["status"] == "PLAN_REPLY" and r["lang"] == "en" for r in rows)
