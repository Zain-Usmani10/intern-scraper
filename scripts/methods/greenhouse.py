"""Greenhouse: reads every job from the public board API."""

import re
import unicodedata

from methods.common import Collector, job, normalize_url, request_json, require


def plain(text):
    """Casefolded, without accents, so "Montréal" matches "Montreal"."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in decomposed if not unicodedata.combining(char)).casefold().strip()


def job_offices(board, settings):
    """Map job id to its offices as (short name, full place) pairs.

    Some boards name only a city ("London", "Montreal"), which the country
    filter can't place. The offices list spells them out, like
    "Montreal, QC, Canada". Best effort: if it fails, jobs keep their own text.
    """
    try:
        data = request_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/offices", settings)
    except Exception:
        return {}
    offices = {}

    def walk(office, departments):
        for department in departments or []:
            for posting in department.get("jobs") or []:
                offices.setdefault(posting["id"], []).append(office)
            walk(office, department.get("children"))

    for office in data.get("offices") or []:
        name = office.get("name") or ""
        place = office.get("location") or name
        walk((name, place), office.get("departments"))
    return offices


def places(own, offices):
    """The job's own location, spelled out by the offices it names.

    A job's own text decides: boards like Squarepoint attach a London-only
    posting to several offices. Offices are used when the text names a city
    they cover, or when it names none of them (such as "Remote").
    """
    own_text = plain(own)
    named = [
        place for name, place in offices
        if place and own_text and any(
            part and re.search(rf"(?<!\w){re.escape(part)}(?!\w)", own_text)
            for part in (plain(name), plain(place.split(",")[0]))
        )
    ]
    chosen = named or [place for _, place in offices if place]
    chosen = list(dict.fromkeys(chosen))
    if not own_text or any(plain(place).startswith(own_text) for place in chosen):
        return chosen  # "London" just repeats "London, United Kingdom".
    return [own, *chosen]


def fetch(params, settings):
    require(params, "board")
    data = request_json(
        f"https://boards-api.greenhouse.io/v1/boards/{params['board']}/jobs", settings
    )
    offices = job_offices(params["board"], settings)
    found = Collector()
    for posting in data["jobs"]:
        found.add(posting, lambda p: (
            normalize_url(p["absolute_url"]),
            job(p["title"], places((p.get("location") or {}).get("name"), offices.get(p.get("id"), []))),
        ))
    return found.listing(data.get("meta", {}).get("total"))
