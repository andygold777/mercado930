"""Tests for the Spanish Training Library (Método Coach Zuri en español)."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from automation import multiclip_publish, training_library


EXPECTED_PUBLIC_SHORTS = {
    "9Wc9F_vx4XQ",
    "peu9pCEx26c",
    "NZkUXK3VfYc",
    "Hc2tLWA_-Gg",
    "vZB7H9k9LDo",
    "URP5Du7WvPE",
    "lZBrz19SV7E",
    "P3Ir9CTAMdc",
}


class _FakeResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self._raw = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


def test_training_library_backfill_and_compliance() -> None:
    data = training_library.load_library()
    errors = training_library.validate_library(data)
    assert errors == [], f"Validation errors: {errors}"

    modules = data["modules"]
    assert len(modules) == 5
    lessons = data["lessons"]
    short_ids = {x["video_id"] for x in lessons if x["content_type"] == "short"}
    assert short_ids == EXPECTED_PUBLIC_SHORTS

    articles = [x for x in lessons if x["content_type"] == "article"]
    assert len(articles) == 3

    # Every module has at least one Short so no YouTube playlist is empty
    gaps = training_library.curriculum_gaps()
    assert len(gaps) == 5
    assert all(g["shorts_count"] >= 1 for g in gaps)


def test_classify_lesson_keywords_and_hints() -> None:
    mod, lvl = training_library.classify_lesson(
        "Cuándo NO operar en rango estrecho en US30",
        "Si el rango está comprimido, quédate fuera.",
    )
    assert mod == "modulo-4-cuando-no-operar"
    assert lvl == "intermedio"

    mod2, lvl2 = training_library.classify_lesson(
        "Cualquier título",
        module_hint="modulo-1-mentalidad-riesgo",
        level_hint="básico",
    )
    assert (mod2, lvl2) == ("modulo-1-mentalidad-riesgo", "básico")


def test_upsert_lesson_is_idempotent(tmp_path: Path) -> None:
    lib_copy = tmp_path / "training_library.json"
    lib_copy.write_text(training_library.DEFAULT_LIBRARY_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    before = len(training_library.load_library(lib_copy)["lessons"])
    entry1 = training_library.upsert_lesson(
        {
            "video_id": "NEWVID12345",
            "title": "Cómo esperar el retroceso y la confirmación ATM en NAS100",
            "rule": "Espera el retroceso y la señal ATM antes de entrar en NAS100.",
            "source_live_video_id": "Or3PKqruydQ",
            "source_timestamp_s": 1200.0,
            "status": "scheduled",
        },
        library_path=lib_copy,
    )
    assert entry1["module"] == "modulo-3-confirmacion-entradas"
    assert len(training_library.load_library(lib_copy)["lessons"]) == before + 1

    # Re-upserting the same video_id updates in place without duplicating
    entry2 = training_library.upsert_lesson(
        {
            "video_id": "NEWVID12345",
            "title": "Cómo esperar el retroceso y la confirmación ATM en NAS100 (actualizado)",
            "rule": "Espera el retroceso y la señal ATM antes de entrar en NAS100.",
            "status": "public",
        },
        library_path=lib_copy,
    )
    assert entry2["lesson_order"] == entry1["lesson_order"]
    assert entry2["status"] == "public"
    assert len(training_library.load_library(lib_copy)["lessons"]) == before + 1


def test_sync_youtube_playlists_idempotent_and_safe(tmp_path: Path) -> None:
    lib_copy = tmp_path / "training_library.json"
    raw = training_library.load_library()
    # Add an unscheduled private video that MUST be skipped
    raw["lessons"].append(
        {
            "lesson_id": "short:PRIV_SKIP_01",
            "content_type": "short",
            "video_id": "PRIV_SKIP_01",
            "article_slug": None,
            "article_url": None,
            "source_live_video_id": "u3NiIE_QvNY",
            "source_timestamp_s": 3112.6,
            "date": "2027-01-01",
            "module": "modulo-1-mentalidad-riesgo",
            "lesson_order": 9,
            "title": "Video privado de prueba",
            "rule": "No publicar hasta pasar verificación.",
            "key_quote": "No publicar hasta pasar verificación.",
            "level": "básico",
            "instruments": ["SPX"],
            "tags": ["riesgo"],
            "related_lessons": [],
            "status": "private",
        }
    )
    lib_copy.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")

    created_playlists: dict[str, dict[str, Any]] = {}
    playlist_items: dict[str, list[str]] = {}
    calls: list[tuple[str, str]] = []
    next_pl_num = [1]

    def fake_opener(req: Any, timeout: int = 30) -> _FakeResponse:
        method = req.get_method().upper()
        parsed = urlparse(req.full_url)
        ep = parsed.path.rsplit("/", 1)[-1]
        qs = parse_qs(parsed.query)
        calls.append((method, ep))

        # Hard safety check: NEVER delete or mutate videos!
        assert method != "DELETE"
        if method in ("POST", "PUT"):
            assert ep in ("playlists", "playlistItems")

        if method == "GET" and ep == "playlists":
            return _FakeResponse({"items": list(created_playlists.values())})

        if method == "GET" and ep == "videos":
            ids = qs.get("id", [""])[0].split(",")
            items = []
            for vid in ids:
                if vid == "PRIV_SKIP_01":
                    items.append({"id": vid, "status": {"privacyStatus": "private"}})
                else:
                    items.append({"id": vid, "status": {"privacyStatus": "public"}})
            return _FakeResponse({"items": items})

        if method == "POST" and ep == "playlists":
            body = json.loads(req.data.decode("utf-8"))
            pid = f"PL_TEST_{next_pl_num[0]}"
            next_pl_num[0] += 1
            obj = {"id": pid, "snippet": body["snippet"], "status": body["status"]}
            created_playlists[pid] = obj
            playlist_items[pid] = []
            return _FakeResponse(obj)

        if method == "GET" and ep == "playlistItems":
            pid = qs["playlistId"][0]
            items = [
                {"snippet": {"resourceId": {"videoId": v}}}
                for v in playlist_items.get(pid, [])
            ]
            return _FakeResponse({"items": items})

        if method == "POST" and ep == "playlistItems":
            body = json.loads(req.data.decode("utf-8"))
            pid = body["snippet"]["playlistId"]
            vid = body["snippet"]["resourceId"]["videoId"]
            playlist_items.setdefault(pid, []).append(vid)
            return _FakeResponse({"id": f"PLI_{pid}_{vid}"})

        raise AssertionError(f"Unexpected call: {method} {ep}")

    # First sync creates 5 module playlists + 1 master playlist and adds all 8 public Shorts
    res1 = training_library.sync_youtube_playlists(
        "fake-token", library_path=lib_copy, save=True, opener=fake_opener
    )
    assert len(created_playlists) == 6
    assert len(res1["master_playlist"]["added"]) == 8
    assert "PRIV_SKIP_01" not in res1["master_playlist"]["added"]

    # Second sync is completely idempotent: 0 new playlists, 0 new items
    res2 = training_library.sync_youtube_playlists(
        "fake-token", library_path=lib_copy, save=True, opener=fake_opener
    )
    assert res2["master_playlist"]["added"] == []
    assert len(res2["master_playlist"]["already_present"]) == 8
    for mod in res2["modules"]:
        assert mod["added"] == []
        assert mod["playlist_action"] == "existing"


def test_build_curso_site_and_sitemap(tmp_path: Path) -> None:
    out_html = tmp_path / "curso" / "index.html"
    sitemap = tmp_path / "sitemap.xml"
    sitemap.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        "</urlset>\n",
        encoding="utf-8",
    )

    res = training_library.build_curso_site(output_path=out_html, sitemap_path=sitemap)
    assert res["sitemap_added"] is True
    markup = out_html.read_text(encoding="utf-8")
    assert "Método Coach Zuri en español" in markup
    assert "Solo educativo." in markup
    assert "Algunos enlaces son de afiliado" in markup
    assert "en bio" not in markup.lower()
    assert "../aprende/cuando-no-operar-rango-estrecho-us30-930-ny/" in markup
    for vid in EXPECTED_PUBLIC_SHORTS:
        assert f"https://www.youtube.com/embed/{vid}" in markup

    # Sitemap registration is idempotent
    res2 = training_library.build_curso_site(output_path=out_html, sitemap_path=sitemap)
    assert res2["sitemap_added"] is False
    assert sitemap.read_text(encoding="utf-8").count("/curso/") == 2  # loc + hreflang


def test_multiclip_publish_hook_records_and_never_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    lib_copy = tmp_path / "training_library.json"
    lib_copy.write_text(training_library.DEFAULT_LIBRARY_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.delenv("YT_CLIENT_ID", raising=False)

    res = multiclip_publish._record_to_training_library_and_playlists(
        item={
            "video_id": "Or3PKqruydQ",
            "start_s": 100.0,
            "title": "Cómo esperar confirmación en SPX a las 9:30",
            "description": "Lección clave: Espera confirmación antes de entrar en SPX.\nSolo educativo.",
            "tags": ["SPX", "confirmación"],
            "publish_at_utc": "2027-01-02T16:30:00Z",
            "training_module": "modulo-3-confirmacion-entradas",
            "training_level": "intermedio",
        },
        youtube_video_id="HOOKVID_999",
        private_only=False,
        library_path=lib_copy,
    )
    assert res is not None
    assert res["lesson"]["video_id"] == "HOOKVID_999"
    assert res["lesson"]["module"] == "modulo-3-confirmacion-entradas"

    # Private unscheduled uploads are skipped
    assert multiclip_publish._record_to_training_library_and_playlists(
        item={"title": "Privado"},
        youtube_video_id="PRIV_999",
        private_only=True,
        library_path=lib_copy,
    ) is None

    # Broken library path never raises / never blocks publishing
    bad_path = tmp_path / "corrupt.json"
    bad_path.write_text("{not valid json", encoding="utf-8")
    assert multiclip_publish._record_to_training_library_and_playlists(
        item={"title": "Test"},
        youtube_video_id="ERR_999",
        private_only=False,
        library_path=bad_path,
    ) is None
