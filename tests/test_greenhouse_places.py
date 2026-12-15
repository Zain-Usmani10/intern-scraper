"""Greenhouse office locations: bare cities get their country, without
borrowing offices the job's own text doesn't name.

Run: python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config  # noqa: E402
import filters  # noqa: E402
from methods.greenhouse import places  # noqa: E402

LONDON = ("London", "London, United Kingdom")
MONTREAL = ("Montréal", "Montreal, QC, Canada")
SINGAPORE = ("Singapore", "Singapore")
NEW_YORK = ("New York", "New York, NY, United States")


class GreenhousePlaces(unittest.TestCase):
    settings = config.load_settings()

    def in_canada(self, own, offices):
        return filters.location_allowed(places(own, offices), self.settings)

    def test_bare_city_gets_its_country(self):
        self.assertEqual(places("London", [LONDON]), ["London, United Kingdom"])
        self.assertFalse(self.in_canada("London", [LONDON]))
        self.assertTrue(self.in_canada("Montreal", [MONTREAL]))  # Accent ignored.

    def test_own_text_decides_over_extra_offices(self):
        # Squarepoint attaches a London-only posting to several offices.
        self.assertFalse(self.in_canada("London", [LONDON, MONTREAL, SINGAPORE]))
        self.assertTrue(self.in_canada("Montreal", [LONDON, MONTREAL, SINGAPORE]))
        self.assertTrue(self.in_canada("London, Montreal, Singapore", [LONDON, MONTREAL, SINGAPORE]))

    def test_unnamed_offices_used_when_text_names_none(self):
        self.assertEqual(places("Remote", [NEW_YORK]), ["Remote", "New York, NY, United States"])
        self.assertEqual(places(None, [MONTREAL]), ["Montreal, QC, Canada"])

    def test_no_offices_keeps_own_text(self):
        self.assertEqual(places("Toronto, Ontario, Canada", []), ["Toronto, Ontario, Canada"])

    def test_short_names_match_whole_words_only(self):
        # An office named "Ai" must not match "Mumbai".
        self.assertEqual(places("Mumbai", [("Ai", "Ai, Somewhere"), ("Mumbai", "Mumbai, India")]),
                         ["Mumbai, India"])


if __name__ == "__main__":
    unittest.main()
