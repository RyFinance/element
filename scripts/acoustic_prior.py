"""Check a public chemical family with positive controls. No geometry leaves the machine."""

import argparse
import hashlib
import json
from pathlib import Path

import requests

from element import storage as st

PROVIDERS = {
    "mp": "https://optimade.materialsproject.org",
    "cod": "https://www.crystallography.net/cod/optimade",
    "oqmd": "https://oqmd.org/optimade",
    "alexandria": "https://alexandria.icams.rub.de/pbe",
}
FAMILY = 'elements HAS ALL "Al", "C", "N", "Si" AND nelements=4'
CONTROL = 'elements HAS ALL "Al", "N" AND nelements=2'
FORMULAS = ["Al2CN2Si", "Al5CN5Si"]


def query(url, expression):
    params = {
        "filter": expression,
        "page_limit": 10,
        "response_fields": "chemical_formula_reduced,nsites",
    }
    result = {"filter": expression}
    try:
        r = requests.get(url + "/v1/structures", params=params, timeout=30)
        result.update(url=r.url, status=r.status_code, sha256=hashlib.sha256(r.content).hexdigest())
        r.raise_for_status()
        payload = r.json()
        data = payload["data"]
        result.update(
            records=[{"id": row["id"], **row["attributes"]} for row in data],
            reported_count=payload["meta"].get("data_returned"),
            more=bool(
                payload["meta"].get("more_data_available", False)
                or payload.get("links", {}).get("next")
            ),
        )
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        result.update(error=str(exc)[:300])
    return result


def check(provider):
    url = PROVIDERS[provider]
    control = query(url, CONTROL)
    family = query(url, FAMILY)
    expected = any(x.get("chemical_formula_reduced") == "AlN" for x in control.get("records", []))
    complete = not family.get("more", True) and family.get("reported_count", 0) in (
        None,
        len(family.get("records", [])),
    )
    if expected and "error" not in family and complete:
        matches = [x for x in family["records"] if x.get("chemical_formula_reduced") in FORMULAS]
    else:
        matches = None
    return {
        "retrieved": st.now(),
        "provider": provider,
        "control": control,
        "family": family,
        "recovered_aln": expected,
        "matching_formulas": matches,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = {}
    for name in PROVIDERS:
        info = check(name)
        data[name] = info
        print(
            name,
            info["recovered_aln"],
            info["family"].get("reported_count"),
            info["matching_formulas"],
            flush=True,
        )
    args.out.write_text(json.dumps(data, indent=2) + "\n")
