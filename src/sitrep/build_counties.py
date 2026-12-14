"""Build the county reference table from two public Census files.

Population comes from the Vintage 2023 county estimates and locations from the
2023 Gazetteer (internal point of each county). The output is a small CSV that
ships with the package, so the population server needs no API key.

    python -m sitrep.build_counties
"""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

import httpx

PEP = "https://www2.census.gov/programs-surveys/popest/datasets/2020-2023/counties/totals/co-est2023-alldata.csv"
GAZ = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_counties_national.zip"
OUT = Path(__file__).resolve().parent / "resources" / "counties.csv"

STATE_ABBR = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT", "10": "DE",
    "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL", "18": "IN", "19": "IA",
    "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH", "34": "NJ", "35": "NM",
    "36": "NY", "37": "NC", "38": "ND", "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI",
    "45": "SC", "46": "SD", "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY", "72": "PR",
}


def main() -> None:
    pep = httpx.get(PEP, timeout=120).content.decode("latin-1")
    pop = {}
    for row in csv.DictReader(io.StringIO(pep)):
        if row["SUMLEV"] == "050":
            pop[row["STATE"] + row["COUNTY"]] = (row["CTYNAME"], int(row["POPESTIMATE2023"]))
    z = zipfile.ZipFile(io.BytesIO(httpx.get(GAZ, timeout=120).content))
    text = z.read(z.namelist()[0]).decode("latin-1")
    rows = []
    for row in csv.DictReader(io.StringIO(text), delimiter="\t"):
        row = {k.strip(): v.strip() for k, v in row.items()}
        fips = row["GEOID"]
        if fips not in pop or fips[:2] not in STATE_ABBR:
            continue
        name, people = pop[fips]
        rows.append({"fips": fips, "state": STATE_ABBR[fips[:2]], "county": name,
                     "population_2023": people, "lat": float(row["INTPTLAT"]),
                     "lon": float(row["INTPTLONG"]), "land_sqmi": float(row["ALAND_SQMI"])})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["fips"]))
    print(f"wrote {len(rows)} counties to {OUT}")


if __name__ == "__main__":
    main()
