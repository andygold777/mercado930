from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import macro_calendar as mc
import multiclip_engine as me


SAMPLE_TV_PAYLOAD = {
    "status": "ok",
    "result": [
        {
            "title": "Core Inflation Rate MoM",
            "country": "US",
            "date": "2026-12-10T13:30:00.000Z",
            "importance": 1,
            "actual": 0.2,
            "forecast": 0.2,
            "previous": 0.3,
        },
        {
            "title": "Inflation Rate YoY",
            "country": "US",
            "date": "2026-12-10T13:30:00.000Z",
            "importance": 1,
            "actual": 3.7,
            "forecast": 3.7,
            "previous": 3.7,
        },
        {
            "title": "Initial Jobless Claims",
            "country": "US",
            "date": "2026-12-10T13:30:00.000Z",
            "importance": 0,  # Not high impact -> must be ignored
            "actual": 195,
            "forecast": 191,
            "previous": 181,
        },
        {
            "title": "Non Farm Payrolls",
            "country": "US",
            "date": "2027-01-08T13:30:00.000Z",
            "importance": 1,
            "actual": None,
            "forecast": 67,
            "previous": -6,
        },
        {
            "title": "Core PCE Price Index MoM",
            "country": "US",
            "date": "2026-12-23T13:30:00.000Z",
            "importance": 1,
            "actual": 0.2,
            "forecast": 0.2,
            "previous": 0.3,
        },
        {
            "title": "GDP Growth Rate QoQ Final",
            "country": "US",
            "date": "2026-12-23T13:30:00.000Z",
            "importance": 1,
            "actual": 2.8,
            "forecast": 2.8,
            "previous": 3.0,
        },
        {
            "title": "Inflation Rate YoY",
            "country": "EU",  # Non-US -> must be ignored
            "date": "2026-12-10T10:00:00.000Z",
            "importance": 1,
        },
    ],
}

SAMPLE_FF_XML = """<?xml version="1.0" encoding="windows-1252"?>
<weeklyevents>
  <event>
    <title>FOMC Statement</title>
    <country>USD</country>
    <date><![CDATA[01-27-2027]]></date>
    <time><![CDATA[2:00pm]]></time>
    <impact><![CDATA[High]]></impact>
  </event>
  <event>
    <title>Unemployment Claims</title>
    <country>USD</country>
    <date><![CDATA[01-28-2027]]></date>
    <time><![CDATA[8:30am]]></time>
    <impact><![CDATA[Medium]]></impact>
  </event>
  <event>
    <title>Unemployment Claims</title>
    <country>USD</country>
    <date><![CDATA[01-29-2027]]></date>
    <time><![CDATA[8:30am]]></time>
    <impact><![CDATA[High]]></impact>
  </event>
</weeklyevents>
"""


def test_parse_tradingview_dedupes_and_filters_high_impact() -> None:
    events = mc.parse_tradingview_events(SAMPLE_TV_PAYLOAD)
    codes_by_date = [(e.date_ast, e.event_code) for e in events]
    assert codes_by_date == [
        ("2026-12-10", "CPI"),
        ("2026-12-23", "PCE"),
        ("2026-12-23", "GDP"),
        ("2027-01-08", "NFP"),
    ]
    # Core CPI preferred when deduping CPI prints
    assert events[0].title == "Core Inflation Rate MoM"


def test_parse_forexfactory_xml_fallback() -> None:
    events = mc.parse_forexfactory_xml(SAMPLE_FF_XML)
    assert [(e.date_ast, e.event_code) for e in events] == [
        ("2027-01-27", "FOMC"),
        ("2027-01-29", "JOBLESS"),
    ]


def test_spanish_title_and_hook_compliance() -> None:
    events = mc.parse_tradingview_events(SAMPLE_TV_PAYLOAD)
    for ev in events:
        title = mc.build_macro_news_title_es(ev)
        hook = mc.build_macro_news_hook_es(ev)
        assert "9:30" in title
        assert me._find_editorial_residual_english(title.replace("Coach Zuri", "Zuri")) == []
        assert me._find_editorial_residual_english(hook) == []


def test_inject_macro_news_priority_slot_caps_at_three() -> None:
    base_plan = {
        "schema_version": "1.0",
        "batch_id": "test-batch",
        "language": "es",
        "clips": [
            {"rank": 1, "video_id": "A", "hook_type": "question"},
            {"rank": 2, "video_id": "B", "hook_type": "mistake"},
            {"rank": 3, "video_id": "C", "hook_type": "countdown"},
        ],
    }
    macro_clip = {"video_id": "NEWS_VID", "macro_news": {"event_code": "CPI"}}
    merged = mc.inject_macro_news_priority_slot(base_plan, macro_clip, max_clips=3)
    assert len(merged["clips"]) == 3
    assert merged["clips"][0]["video_id"] == "NEWS_VID"
    assert merged["clips"][0]["rank"] == 1
    assert merged["clips"][0]["hook_type"] == "macro_news"
    assert merged["clips"][0]["cold_open_at_zero"] is True
    assert [c["rank"] for c in merged["clips"]] == [1, 2, 3]
    assert [c["video_id"] for c in merged["clips"]] == ["NEWS_VID", "A", "B"]
