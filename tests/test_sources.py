import pytest

from sitrep import sources
from sitrep.http import OfflineCacheMiss, get_json


def test_parse_time_formats():
    assert sources.iso(sources.parse_time("2023-08-09")) == "2023-08-09T00:00Z"
    assert sources.iso(sources.parse_time("2023-08-09T21:30Z")) == "2023-08-09T21:30Z"
    with pytest.raises(ValueError):
        sources.parse_time("Aug 9")


def test_county_lookup_uses_shipped_table():
    m = sources.county("HI", "Maui County")
    assert m["fips"] == "15009" and m["population_2023"] > 100_000
    assert sources.county("LA", "St. Tammany Parish")["fips"] == "22103"
    with pytest.raises(ValueError):
        sources.county("HI", "Atlantis")


def test_counties_within_and_haversine():
    assert abs(sources.haversine_km(0, 0, 0, 1) - 111.2) < 0.5
    m = sources.county("HI", "Maui")
    near = sources.counties_within(m["lat"], m["lon"], 5)
    assert near["counties"][0]["county"] == "Maui County"


def test_offline_mode_refuses_network():
    with pytest.raises(OfflineCacheMiss):
        get_json("https://example.org/not-cached")
