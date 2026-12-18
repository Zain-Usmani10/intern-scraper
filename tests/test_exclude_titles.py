"""Titles that need a PhD or MBA are dropped for every company; research and other roles stay.

Run: python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config  # noqa: E402
import filters  # noqa: E402

DROPPED = [
    "PhD Research Intern, Architecture - 2027",
    "Ph.D. Intern - Analog, Mixed Signal & Circuit Design",
    "Research Scientist Intern, Optical Metrology (PhD)",
    "Hardware Engineering Intern, PhD, Summer 2027",
    "Product Management MBA Intern, Data Center GPU - Summer 2027",
    "Doctoral Student Intern - Photonics",
]
KEPT = [
    "Research Intern - Neural Network Training and Hardware-Software Co-Design",
    "RTL Design Intern, BS - Summer 2027",
    "Firmware Engineer Intern, MS - Summer 2027",
    "Graphics Hardware Intern",          # "graph" must not match "ph"
    "Embedded Systems Intern (Cambridge)",  # "mba" inside a word must not match
]


class ExcludeTitles(unittest.TestCase):
    settings = config.load_settings()

    def kept(self, titles, company_filters=None):
        jobs = {f"https://x/{i}": {"title": t, "locations": ["Toronto, Ontario, Canada"]}
                for i, t in enumerate(titles)}
        result = filters.apply_filters(jobs, {"filters": company_filters or {}}, self.settings)
        return [job["title"] for job in result.values()]

    def test_phd_and_mba_titles_dropped(self):
        self.assertEqual(self.kept(DROPPED), [])

    def test_research_bachelor_and_masters_titles_kept(self):
        self.assertEqual(self.kept(KEPT), KEPT)

    def test_dropped_even_without_intern_filter(self):
        self.assertEqual(self.kept(["PhD Hardware Engineer"], {"intern_titles": False}), [])


if __name__ == "__main__":
    unittest.main()
