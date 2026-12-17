"""In-run recovery: a failed company gets one more try, and Workday companies
that failed longest go first.

Run: python -m unittest discover tests
"""

import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import config  # noqa: E402
import scraper  # noqa: E402

OK = {"jobs": {}, "reported_total": 0, "broken": []}


class Recovery(unittest.TestCase):
    def setUp(self):
        self.settings = copy.deepcopy(config.load_settings())
        self.settings["scraping"]["retry_failed_after_seconds"] = 0
        self.settings["workday"].update(company_delay_seconds=0, retry_cooldown_seconds=0)

    def test_flaky_company_recovers_on_retry(self):
        calls = {"Flaky": 0}

        def fetch(method, params, settings):
            if params["name"] == "Flaky":
                calls["Flaky"] += 1
                if calls["Flaky"] == 1:
                    raise TimeoutError("timed out")
            if params["name"] == "Broken":
                raise RuntimeError("site changed")
            return OK

        companies = [{"name": n, "method": "greenhouse", "params": {"name": n}} for n in ("Fine", "Flaky", "Broken")]
        with mock.patch.object(scraper.methods, "fetch", side_effect=fetch):
            results = scraper.scrape_all(companies, self.settings)
        self.assertNotIn("error", results["Fine"])
        self.assertNotIn("error", results["Flaky"])
        self.assertEqual(calls["Flaky"], 2)
        self.assertIn("site changed", results["Broken"]["error"])  # Still failed after one retry.

    def test_workday_longest_failing_goes_first(self):
        order = []

        def fetch(method, params, settings):
            order.append(params["name"])
            return OK

        companies = [{"name": n, "method": "workday", "params": {"name": n}} for n in ("A", "B", "C")]
        with mock.patch.object(scraper.methods, "fetch", side_effect=fetch):
            scraper.scrape_all(companies, self.settings, failures={"C": 9, "B": 2})
        self.assertEqual(order, ["C", "B", "A"])


if __name__ == "__main__":
    unittest.main()
