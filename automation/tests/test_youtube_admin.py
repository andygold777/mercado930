import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import youtube_admin as ya


def test_plan_duplicate_cleanup_keeps_most_views_and_earliest_on_tie():
    videos = [
        # Dec 27: 9 views wins
        {"id": "DawLeBkZ6P8", "published_at": "2026-12-27T22:04:11Z", "views": 0, "title": "A"},
        {"id": "XtJvLg3CzCk", "published_at": "2026-12-27T20:42:47Z", "views": 2, "title": "A"},
        {"id": "9Wc9F_vx4XQ", "published_at": "2026-12-27T12:48:32Z", "views": 9, "title": "A"},
        # Dec 28: all 0 views -> earliest wins
        {"id": "v25NXFxUvG0", "published_at": "2026-12-28T23:39:34Z", "views": 0, "title": "B"},
        {"id": "LV7MdsdqjRo", "published_at": "2026-12-28T22:04:17Z", "views": 0, "title": "B"},
        {"id": "vhhcNbyPKVY", "published_at": "2026-12-28T15:18:00Z", "views": 0, "title": "B"},
        {"id": "peu9pCEx26c", "published_at": "2026-12-28T12:48:48Z", "views": 0, "title": "B0"},
        # Dec 29: tie at 1 view -> earliest wins
        {"id": "Il9QJxtLeEs", "published_at": "2026-12-29T22:03:51Z", "views": 0, "title": "C"},
        {"id": "64jgvFdz-Sg", "published_at": "2026-12-29T21:00:34Z", "views": 0, "title": "C"},
        {"id": "B0CeFe-7pws", "published_at": "2026-12-29T14:58:40Z", "views": 1, "title": "C"},
        {"id": "NZkUXK3VfYc", "published_at": "2026-12-29T12:48:58Z", "views": 1, "title": "C"},
        # Dec 30: outside window, ignored
        {"id": "Hc2tLWA_-Gg", "published_at": "2026-12-30T15:13:48Z", "views": 3, "title": "D"},
    ]
    plan = ya.plan_duplicate_cleanup(videos, since_date="2026-12-27", until_date="2026-12-29")
    assert plan["kept_ids"] == ["9Wc9F_vx4XQ", "peu9pCEx26c", "NZkUXK3VfYc"]
    assert set(plan["delete_ids"]) == {
        "DawLeBkZ6P8", "XtJvLg3CzCk",
        "v25NXFxUvG0", "LV7MdsdqjRo", "vhhcNbyPKVY",
        "Il9QJxtLeEs", "64jgvFdz-Sg", "B0CeFe-7pws",
    }
    assert "Hc2tLWA_-Gg" not in plan["delete_ids"]


def test_validate_explicit_delete_ids_blocks_protected_and_last_remaining():
    videos = [
        {"id": "keep1", "ast_date": "2026-12-27", "published_at": "2026-12-27T12:00:00Z", "views": 5},
        {"id": "dup1", "ast_date": "2026-12-27", "published_at": "2026-12-27T18:00:00Z", "views": 0},
    ]
    with pytest.raises(ValueError, match="protected"):
        ya.validate_explicit_delete_ids(["Hc2tLWA_-Gg"], videos)
    with pytest.raises(ValueError, match="all videos"):
        ya.validate_explicit_delete_ids(["keep1", "dup1"], videos)
    with pytest.raises(ValueError, match="not found"):
        ya.validate_explicit_delete_ids(["unknown_id"], videos)
    assert ya.validate_explicit_delete_ids(["dup1"], videos) == ["dup1"]
