"""The benchmark: thirteen replayed US disasters, 52 questions, answers computed from the data.

Each event gets one situation report request and three short-answer questions.
The answer key comes from ``sitrep.sources``, the same functions the MCP tools
wrap, so it is what a perfect tool user would have read. Fire sizes are the
latest reported size, and warning expirations are as recorded in the archive.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import timedelta

from .. import sources

STATE_NAMES = {"HI": "Hawaii", "CA": "California", "CO": "Colorado", "TX": "Texas",
               "AK": "Alaska", "FL": "Florida", "NC": "North Carolina", "MS": "Mississippi"}


@dataclass(frozen=True)
class Event:
    key: str
    title: str
    hazard: str          # fire, quake or storm
    state: str
    county: str
    as_of: str
    hours: int = 48
    storm_code: str = ""  # for storms, the warning type the third question counts


EVENTS = [
    Event("maui_2023", "Maui wildfires", "fire", "HI", "Maui", "2023-08-09T00:00Z"),
    Event("camp_2018", "Camp Fire", "fire", "CA", "Butte", "2018-11-09T00:00Z"),
    Event("marshall_2021", "Marshall Fire", "fire", "CO", "Boulder", "2021-12-31T06:00Z"),
    Event("smokehouse_2024", "Smokehouse Creek Fire", "fire", "TX", "Hutchinson", "2024-02-28T00:00Z", 72),
    Event("la_2025", "Los Angeles wildfires", "fire", "CA", "Los Angeles", "2025-01-08T12:00Z"),
    Event("ridgecrest_2019", "Ridgecrest earthquakes", "quake", "CA", "Kern", "2019-07-06T12:00Z", 72),
    Event("anchorage_2018", "Anchorage earthquake", "quake", "AK", "Anchorage", "2018-11-30T23:00Z", 24),
    Event("ferndale_2024", "Cape Mendocino earthquake", "quake", "CA", "Humboldt", "2024-12-06T00:00Z", 24),
    Event("napa_2014", "South Napa earthquake", "quake", "CA", "Napa", "2014-08-24T18:00Z", 24),
    Event("ian_2022", "Hurricane Ian", "storm", "FL", "Lee", "2022-09-28T18:00Z", 48, "HU.W"),
    Event("helene_2024", "Hurricane Helene", "storm", "NC", "Buncombe", "2024-09-27T18:00Z", 48, "FF.W"),
    Event("rollingfork_2023", "Rolling Fork tornado", "storm", "MS", "Sharkey", "2023-03-25T03:00Z", 24, "TO.W"),
    Event("uri_2021", "Winter Storm Uri", "storm", "TX", "Harris", "2021-02-15T12:00Z", 48, "WS.W"),
]

CODE_NAMES = {"HU.W": "Hurricane Warning", "FF.W": "Flash Flood Warning",
              "TO.W": "Tornado Warning", "WS.W": "Winter Storm Warning"}


@dataclass
class Item:
    qid: str
    event: str
    kind: str                     # sitrep or atomic
    question: str
    answer: object = None         # atomic: the gold value
    answer_type: str = ""         # int, float or name
    key_facts: list[dict] = field(default_factory=list)  # sitrep: facts a good report states

    def as_dict(self) -> dict:
        return asdict(self)


def _window(e: Event) -> tuple[str, str]:
    end = sources.parse_time(e.as_of)
    return sources.iso(end - timedelta(hours=e.hours)), sources.iso(end)


def _place(e: Event) -> str:
    c = sources.county(e.state, e.county)["county"]
    return f"{c}, {STATE_NAMES[e.state]}"


def build_items() -> list[Item]:
    items: list[Item] = []
    for e in EVENTS:
        start, end = _window(e)
        place = _place(e)
        cty = sources.county(e.state, e.county)
        warnings = sources.alerts_active(e.state, e.as_of, "warning")
        facts = [{"fact": "warnings in effect statewide", "type": "int", "value": len(warnings)},
                 {"fact": "county population (2023 estimate)", "type": "int", "value": cty["population_2023"]}]

        items.append(Item(f"{e.key}.warnings", e.key, "atomic",
                          f"How many NWS warnings (warning level only, not watches or advisories) were in effect "
                          f"anywhere in {STATE_NAMES[e.state]} at {e.as_of}?", len(warnings), "int"))
        items.append(Item(f"{e.key}.population", e.key, "atomic",
                          f"What is the Census 2023 population estimate for {place}?",
                          cty["population_2023"], "int"))

        if e.hazard == "fire":
            fires = sources.fires(e.state, start, end, 0)
            top = fires[0]
            items.append(Item(f"{e.key}.largest_fire", e.key, "atomic",
                              f"Which wildfire discovered in {STATE_NAMES[e.state]} between {start} and {end} "
                              f"has the largest reported size? Give its name.", top["name"], "name"))
            facts.append({"fact": "largest fire in window", "type": "name", "value": top["name"]})
        elif e.hazard == "quake":
            q = sources.quakes(cty["lat"], cty["lon"], 150, start, end, 2.5)
            mag = q[0]["magnitude"] if q else 0.0
            items.append(Item(f"{e.key}.max_quake", e.key, "atomic",
                              f"What was the magnitude of the largest earthquake within 150 km of {place} "
                              f"(county internal point) between {start} and {end}? Answer 0 if there was none.",
                              mag, "float"))
            facts.append({"fact": "largest earthquake magnitude", "type": "float", "value": mag})
        else:
            issued = [a for a in sources.alerts_issued(e.state, start, end, "warning")
                      if a["code"] == e.storm_code]
            name = CODE_NAMES[e.storm_code]
            items.append(Item(f"{e.key}.storm_warnings", e.key, "atomic",
                              f"How many {name}s were issued in {STATE_NAMES[e.state]} between {start} and {end}?",
                              len(issued), "int"))
            facts.append({"fact": f"{name}s issued in window", "type": "int", "value": len(issued)})

        items.append(Item(f"{e.key}.sitrep", e.key, "sitrep",
                          f"Write a situation report for {place} as of {e.as_of}, covering the previous "
                          f"{e.hours} hours: warnings in effect, wildfires, earthquakes and the population exposed.",
                          key_facts=facts))
    return items
