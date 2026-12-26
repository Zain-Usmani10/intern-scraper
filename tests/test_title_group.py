"""A company's "title_group" filter keeps only titles from that keyword group.

Run: python -m unittest discover tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config  # noqa: E402
import filters  # noqa: E402

JOBS = {
    "https://x/1": {"title": "ASIC Verification Intern - Summer 2027", "locations": ["Santa Clara, CA, United States"]},
    "https://x/2": {"title": "Firmware Engineer Intern", "locations": ["Austin, TX"]},
    "https://x/3": {"title": "Enterprise Sales Intern - Summer 2027", "locations": ["Santa Clara, CA, United States"]},
    "https://x/4": {"title": "Global Marketing Intern", "locations": ["New York, NY"]},
    "https://x/5": {"title": "Hardware Engineering Intern", "locations": ["Tokyo, Japan"]},
}


class TitleGroup(unittest.TestCase):
    settings = config.load_settings()

    def kept(self, company_filters):
        return set(filters.apply_filters(JOBS, {"filters": company_filters}, self.settings))

    def test_hardware_group_drops_non_hardware(self):
        kept = self.kept({"countries": ["Canada", "United States"], "title_group": "hardware"})
        self.assertEqual(kept, {"https://x/1", "https://x/2"})  # Tokyo is still dropped by country.

    def test_no_group_keeps_every_internship(self):
        kept = self.kept({"countries": ["Canada", "United States"]})
        self.assertEqual(kept, {"https://x/1", "https://x/2", "https://x/3", "https://x/4"})

    def test_internship_group_drops_recruiter_and_full_time(self):
        place = {"locations": ["Chicago, IL, United States"]}
        jobs = {"https://x/a": {"title": "Quantitative Research Intern", **place},
                "https://x/b": {"title": "Campus Recruiter, Technology", **place},
                "https://x/c": {"title": "Campus Full Time 2027 - Software Developer", **place},
                "https://x/d": {"title": "Software Engineering Internship", **place}}
        rules = {"filters": {"countries": ["United States"], "title_group": "internship"}}
        self.assertEqual(set(filters.apply_filters(jobs, rules, self.settings)), {"https://x/a", "https://x/d"})

    def test_design_titles_kept(self):
        titles = ["Design Engineering Intern (CCE2)", "Synthesis and STA Intern, BS", "Microarchitecture Intern",
                  "Verilog Developer Intern", "Digital Logic Design Intern", "GPU Design Engineer Intern",
                  "FPGA Design Engineer Intern", "RTL Design Intern", "ASIC Design Intern"]
        jobs = {f"https://z/{i}": {"title": t, "locations": ["Toronto, Canada"]} for i, t in enumerate(titles)}
        kept = filters.apply_filters(jobs, {"filters": {"title_group": "hardware"}}, self.settings)
        self.assertEqual(sorted(j["title"] for j in kept.values()), sorted(titles))

    def test_words_match_whole(self):
        # "rf" must not match inside "Performance"; "test" must not match "Contest".
        jobs = {"https://y/1": {"title": "Performance Marketing Intern", "locations": ["Canada"]},
                "https://y/2": {"title": "Contest Coordinator Intern", "locations": ["Canada"]}}
        kept = filters.apply_filters(jobs, {"filters": {"title_group": "hardware"}}, self.settings)
        self.assertEqual(kept, {})


if __name__ == "__main__":
    unittest.main()
