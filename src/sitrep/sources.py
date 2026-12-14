"""Plain Python access to the public hazard and exposure data.

The MCP servers wrap these functions, and the benchmark computes its answer key
with the same functions, so a question's ground truth is exactly what a perfect
tool user could have read. All times are UTC ISO strings such as
``2023-08-08T00:00Z``.
"""

from __future__ import annotations

import csv
import math
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from .http import get_json

IEM = "https://mesonet.agron.iastate.edu/json"
USGS = "https://earthquake.usgs.gov/fdsnws/event/1/query"
WFIGS = ("https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/"
         "WFIGS_Incident_Locations/FeatureServer/0/query")
COUNTIES = Path(__file__).resolve().parent / "resources" / "counties.csv"


def parse_time(s: str) -> datetime:
    """Parse ``YYYY-MM-DD`` or ``YYYY-MM-DDTHH:MM[:SS][Z]`` as UTC."""
    s = s.strip().replace(" ", "T").rstrip("Z")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    raise ValueError(f"unrecognized time {s!r}; use YYYY-MM-DDTHH:MMZ")


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def _state(s: str) -> str:
    s = s.strip().upper()
    if len(s) != 2:
        raise ValueError("state must be a two-letter code such as CA")
    return s


# ── NWS watches, warnings and advisories (Iowa Environmental Mesonet archive) ──

def _vtec_year(state: str, year: int) -> list[dict]:
    return get_json(f"{IEM}/vtec_events_bystate.py", {"state": state, "year": year})["events"]


def _vtec_window(state: str, start: datetime, end: datetime) -> list[dict]:
    out = []
    for year in range(start.year - (1 if start.month == 1 else 0), end.year + 1):
        out.extend(_vtec_year(state, year))
    return out


def _alert_row(e: dict) -> dict:
    return {
        "alert_id": f"{e['wfo']}-{e['phenomena']}.{e['significance']}-{e['issue'][:4]}-{e['eventid']}",
        "type": f"{e['ph_name']} {e['sig_name']}",
        "code": f"{e['phenomena']}.{e['significance']}",
        "issued": e["issue"][:16] + "Z",
        "expires": e["expire"][:16] + "Z",
        "office": e["wfo"],
        "zones": len([z for z in (e.get("locations") or "").split(",") if z.strip()]),
        "area_sqkm": round(e.get("area") or 0.0),
    }


def alerts_active(state: str, at: str, level: str = "warning") -> list[dict]:
    """NWS products in effect at time ``at``. ``level`` is warning, watch, advisory or all."""
    state, t = _state(state), parse_time(at)
    sig = {"warning": {"W"}, "watch": {"A"}, "advisory": {"Y"}, "all": {"W", "A", "Y"}}[level]
    rows = [e for e in _vtec_window(state, t, t)
            if e["significance"] in sig and parse_time(e["issue"]) <= t < parse_time(e["expire"])]
    return sorted((_alert_row(e) for e in rows), key=lambda r: (r["issued"], r["alert_id"]))


def alerts_during(state: str, start: str, end: str, level: str = "warning") -> list[dict]:
    """NWS products in effect at any moment between ``start`` and ``end``."""
    state, a, b = _state(state), parse_time(start), parse_time(end)
    sig = {"warning": {"W"}, "watch": {"A"}, "advisory": {"Y"}, "all": {"W", "A", "Y"}}[level]
    rows = [e for e in _vtec_window(state, a, b)
            if e["significance"] in sig and parse_time(e["issue"]) < b and parse_time(e["expire"]) > a]
    return sorted((_alert_row(e) for e in rows), key=lambda r: (r["issued"], r["alert_id"]))


def alerts_issued(state: str, start: str, end: str, level: str = "warning") -> list[dict]:
    """NWS products first issued between ``start`` and ``end``."""
    state, a, b = _state(state), parse_time(start), parse_time(end)
    sig = {"warning": {"W"}, "watch": {"A"}, "advisory": {"Y"}, "all": {"W", "A", "Y"}}[level]
    rows = [e for e in _vtec_window(state, a, b)
            if e["significance"] in sig and a <= parse_time(e["issue"]) < b]
    return sorted((_alert_row(e) for e in rows), key=lambda r: (r["issued"], r["alert_id"]))


def alert_text(alert_id: str) -> str:
    """Full text of the first NWS product for an alert id from ``alerts_*``."""
    m = re.fullmatch(r"([A-Z]{3})-([A-Z]{2})\.([A-Z])-(\d{4})-(\d+)", alert_id.strip())
    if not m:
        raise ValueError("alert_id looks like HFO-FW.W-2023-1")
    wfo, ph, sig, year, etn = m.groups()
    d = get_json(f"{IEM}/vtec_event.py", {"wfo": wfo, "year": year, "phenomena": ph,
                                          "significance": sig, "etn": etn})
    text = (d.get("report") or {}).get("text", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ── Wildfire incidents (NIFC WFIGS) ──

def fires(state: str, start: str, end: str, min_acres: float = 0.0) -> list[dict]:
    """Wildfire incidents discovered in a window. Acres are the latest reported size."""
    state, a, b = _state(state), parse_time(start), parse_time(end)
    where = (f"POOState='US-{state}' AND IncidentTypeCategory='WF' AND "
             f"FireDiscoveryDateTime >= TIMESTAMP '{a:%Y-%m-%d %H:%M:%S}' AND "
             f"FireDiscoveryDateTime < TIMESTAMP '{b:%Y-%m-%d %H:%M:%S}'")
    d = get_json(WFIGS, {"where": where, "outSR": 4326, "f": "json", "resultRecordCount": 2000,
                         "outFields": "UniqueFireIdentifier,IncidentName,IncidentSize,"
                                      "FireDiscoveryDateTime,POOCounty"})
    if "error" in d:
        raise RuntimeError(f"WFIGS error: {d['error']}")
    out = []
    for f in d.get("features", []):
        at, g = f["attributes"], f.get("geometry") or {}
        acres = at.get("IncidentSize")
        if (acres or 0.0) < min_acres:
            continue
        out.append({
            "fire_id": at["UniqueFireIdentifier"],
            "name": (at["IncidentName"] or "").strip().title(),
            "county": at.get("POOCounty"),
            "discovered": iso(datetime.fromtimestamp(at["FireDiscoveryDateTime"] / 1000, UTC)),
            "acres_latest": None if acres is None else round(float(acres), 1),
            "lat": round(g["y"], 4) if "y" in g else None,
            "lon": round(g["x"], 4) if "x" in g else None,
        })
    return sorted(out, key=lambda r: (-(r["acres_latest"] or 0.0), r["discovered"], r["fire_id"]))


# ── Earthquakes (USGS ComCat) ──

def quakes(lat: float, lon: float, radius_km: float, start: str, end: str,
           min_magnitude: float = 2.5) -> list[dict]:
    """Earthquakes within ``radius_km`` of a point, largest first."""
    a, b = parse_time(start), parse_time(end)
    d = get_json(USGS, {"format": "geojson", "starttime": iso(a)[:-1], "endtime": iso(b)[:-1],
                        "latitude": round(lat, 4), "longitude": round(lon, 4),
                        "maxradiuskm": round(radius_km, 1), "minmagnitude": min_magnitude,
                        "orderby": "magnitude", "limit": 200})
    out = []
    for f in d["features"]:
        p, (x, y, depth) = f["properties"], f["geometry"]["coordinates"]
        out.append({
            "quake_id": f["id"], "magnitude": p["mag"], "place": p["place"],
            "time": iso(datetime.fromtimestamp(p["time"] / 1000, UTC)),
            "depth_km": round(depth, 1), "distance_km": round(haversine_km(lat, lon, y, x), 1),
            "pager_alert": p.get("alert"), "tsunami_flag": bool(p.get("tsunami")),
            "felt_reports": p.get("felt"),
        })
    return sorted(out, key=lambda r: (-(r["magnitude"] or 0), r["time"]))


# ── County population and location (Census) ──

@lru_cache(maxsize=1)
def _counties() -> list[dict]:
    with COUNTIES.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["population_2023"] = int(r["population_2023"])
        r["lat"], r["lon"] = float(r["lat"]), float(r["lon"])
        r["land_sqmi"] = float(r["land_sqmi"])
    return rows


def _norm_county(name: str) -> str:
    name = name.lower().replace("st.", "saint").replace("ste.", "sainte")
    name = re.sub(r"\b(county|parish|borough|census area|municipality|city and borough)\b", "", name)
    return re.sub(r"[^a-z]", "", name)


def county(state: str, name: str) -> dict:
    """Look up a county: population (2023 estimate) and its internal point."""
    state, key = _state(state), _norm_county(name)
    hits = [r for r in _counties() if r["state"] == state and _norm_county(r["county"]) == key]
    if not hits:
        raise ValueError(f"no county named {name!r} in {state}")
    r = hits[0]
    return {"fips": r["fips"], "county": r["county"], "state": r["state"],
            "population_2023": r["population_2023"], "lat": r["lat"], "lon": r["lon"],
            "land_sqmi": r["land_sqmi"]}


def counties_within(lat: float, lon: float, radius_km: float) -> dict:
    """Counties whose internal point lies within ``radius_km``, with total population."""
    hits = []
    for r in _counties():
        d = haversine_km(lat, lon, r["lat"], r["lon"])
        if d <= radius_km:
            hits.append({"county": r["county"], "state": r["state"],
                         "population_2023": r["population_2023"], "distance_km": round(d, 1)})
    hits.sort(key=lambda h: h["distance_km"])
    return {"counties": hits, "county_count": len(hits),
            "total_population_2023": sum(h["population_2023"] for h in hits)}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))
