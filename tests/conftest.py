"""Offline fixtures: fake data behind the real MCP servers, and scripted model replies."""

from __future__ import annotations

import pytest

from sitrep import sources

FAKE_ALERTS = [
    {"alert_id": "HFO-FW.W-2023-1", "type": "Red Flag Warning", "code": "FW.W", "issued": "2023-08-07T16:00Z",
     "expires": "2023-08-10T06:49Z", "office": "HFO", "zones": 17, "area_sqkm": 8907},
    {"alert_id": "HFO-HW.W-2023-5", "type": "High Wind Warning", "code": "HW.W", "issued": "2023-08-07T16:00Z",
     "expires": "2023-08-09T13:15Z", "office": "HFO", "zones": 35, "area_sqkm": 12223},
]
FAKE_FIRES = [
    {"fire_id": "2023-HIMAUX-000775", "name": "Lahaina", "county": "Maui", "discovered": "2023-08-08T21:30Z",
     "acres_latest": 2620.6, "lat": 20.88, "lon": -156.67},
]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("SITREP_OFFLINE", "1")
    monkeypatch.setenv("SITREP_CACHE", str(tmp_path / "http"))
    monkeypatch.setenv("SITREP_LLM_CACHE", str(tmp_path / "llm"))
    monkeypatch.setattr(sources, "alerts_active", lambda state, at, level="warning": list(FAKE_ALERTS))
    monkeypatch.setattr(sources, "alerts_during", lambda state, start, end, level="warning": list(FAKE_ALERTS))
    monkeypatch.setattr(sources, "alerts_issued", lambda state, start, end, level="warning": list(FAKE_ALERTS))
    monkeypatch.setattr(sources, "alert_text", lambda aid: "...RED FLAG WARNING...\n\n"
                        "* WIND...East winds 30 to 45 mph with gusts over 65 mph expected.\n\n"
                        "* IMPACTS...any fires that develop will likely spread rapidly.")
    monkeypatch.setattr(sources, "fires", lambda state, start, end, min_acres=0.0: list(FAKE_FIRES))
    monkeypatch.setattr(sources, "quakes", lambda *a, **k: [])
