"""Main scraper: reads data/companies.json and runs each company's method.

Usage:
    python scripts/scraper.py                Run normally.
    python scripts/scraper.py --dry-run      Show what was found. Sends nothing, saves nothing.
    python scripts/scraper.py --test-alert   Send a test message to each alert channel.
"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import alerts
import config
import filters
import methods
import state as state_store


def scrape_company(company, settings):
    """Run the company's method, then filter.

    Returns {"jobs": {url: {title, location}}, "empty": bool, "broken": [id]}
    or {"error": str}. "empty" means the method read no jobs at all, before
    filtering. "broken" lists postings the site sent without a title or link.
    """
    try:
        result = methods.fetch(company["method"], company["params"], settings)
    except Exception as error:
        return {"error": f"{type(error).__name__}: {str(error).splitlines()[0][:200]}"}

    # A partial read would miss new jobs and wrongly mark unread ones as gone,
    # so it counts as a failed run. Jobs posted mid-read get a small margin.
    broken = result.get("broken") or []
    reported, read = result["reported_total"], len(result["jobs"]) + len(broken)
    margin = max(2, (reported or 0) * settings["add_company"]["stability_tolerance_percent"] // 100)
    if reported is not None and read < reported - margin:
        return {"error": f"Read only {read} of the {reported} jobs the site reports"}

    # One or two broken postings are a glitch on the site's side. If nothing
    # else was read, or many are broken, the site's format probably changed:
    # fail the run like any other error, so nothing is wrongly kept or deleted.
    if broken and (not result["jobs"] or len(broken) > max(3, read // 10)):
        return {"error": f"{len(broken)} of {read} postings came back without a title or link"}

    jobs = filters.apply_filters(result["jobs"], company, settings)
    return {"jobs": jobs, "empty": not result["jobs"], "broken": broken}


def scrape_workday(companies, settings):
    """Scrape Workday companies one at a time, then retry the refused ones.

    All Workday sites share one rate limiter. Since December 2026 it refuses
    GitHub's servers (HTTP 429) when several companies are read at once.
    """
    patience = settings["workday"]

    def scrape(company, waits):
        scraping = {**settings["scraping"], "rate_limit_waits_seconds": waits}
        result = scrape_company(company, {**settings, "scraping": scraping})
        time.sleep(patience["company_delay_seconds"])
        return result

    started = time.monotonic()
    results = {c["name"]: scrape(c, patience["first_try_waits_seconds"]) for c in companies}
    refused = [c for c in companies if "HTTP Error 429" in results[c["name"]].get("error", "")]
    if refused:
        time.sleep(patience["retry_cooldown_seconds"])
    recovered = 0
    for company in refused:
        # Stop in time for the run to send alerts and save. The rest stay failed.
        if time.monotonic() - started > patience["time_limit_seconds"]:
            break
        results[company["name"]] = scrape(company, patience["retry_waits_seconds"])
        recovered += "error" not in results[company["name"]]
    print(f"Workday: {len(refused)} of {len(companies)} refused at first, {recovered} recovered, "
          f"{time.monotonic() - started:.0f} s.")
    return results


def retry_failed(companies, found, settings):
    """Give each failed company one more try, one at a time, after a pause.

    Timeouts, server errors, partial reads and pages that load slowly often
    work a minute later. Without this, a company waits an hour for the next run.
    """
    failed = [company for company in companies if "error" in found[company["name"]]]
    if not failed:
        return
    time.sleep(settings["scraping"]["retry_failed_after_seconds"])
    recovered = 0
    for company in failed:
        result = scrape_company(company, settings)
        if "error" not in result:
            found[company["name"]] = result
            recovered += 1
    print(f"Retry: {recovered} of {len(failed)} failed companies recovered.")


def scrape_all(companies, settings, failures=None):
    """failures: {name: failed runs in a row}, from the saved state.

    Workday companies that have failed longest go first, while the shared
    rate limit still has room. So each one gets read every few runs, instead
    of the same ones being refused every time.
    """
    failures = failures or {}
    workday = sorted(
        (company for company in companies if company["method"] == "workday"),
        key=lambda company: -failures.get(company["name"], 0),
    )
    others = [company for company in companies if company["method"] != "workday"]
    workers = settings["scraping"]["companies_at_once"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        workday_results = pool.submit(scrape_workday, workday, settings)
        with ThreadPoolExecutor(max_workers=workers) as other_pool:
            results = list(other_pool.map(lambda company: scrape_company(company, settings), others))
        found = {company["name"]: result for company, result in zip(others, results)}
        retry_failed(others, found, settings)  # Runs while Workday is still going.
        found.update(workday_results.result())
    return {company["name"]: found[company["name"]] for company in companies}


def print_dry_run(results):
    for name, result in results.items():
        if "error" in result:
            print(f"\n{name}: FAILED: {result['error']}")
            continue
        print(f"\n{name}: {len(result['jobs'])} matching jobs")
        for url, job in result["jobs"].items():
            location = f" ({job['location']})" if job["location"] else ""
            print(f"  {job['title']}{location}\n    {url}")


def send_test_alerts(settings):
    jobs = alerts.SAMPLE_JOBS
    telegram = alerts.send_telegram("TEST (dummy data)\n\n" + alerts.format_job(jobs[2]))
    slot = alerts.latest_email_slot(
        datetime.now(ZoneInfo(settings["alerts"]["timezone"])), settings
    )
    subject, text, body = alerts.build_email(jobs, slot)
    gmail = alerts.send_gmail(f"TEST (dummy data): {subject}", text, body, include_friend=False)
    print(f"Telegram: {'sent' if telegram else 'NOT sent'}")
    print(f"Gmail: {'sent' if gmail else 'NOT sent'}")
    return 0 if telegram or gmail else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--test-alert", action="store_true")
    args = parser.parse_args()

    load_dotenv(config.ROOT / ".env")
    sys.stdout.reconfigure(errors="replace")
    settings = config.load_settings()

    if args.test_alert:
        return send_test_alerts(settings)

    if not args.dry_run and not (alerts.telegram_ready() or alerts.gmail_ready()):
        print("No alert channel is configured. Add your settings to .env.")
        return 1

    companies = config.load_companies()
    state = state_store.load_state()
    failures = {name: record.get("failures", 0) for name, record in state["companies"].items()}
    results = scrape_all(companies, settings, failures)

    if args.dry_run:
        print_dry_run(results)
        return 0

    today = datetime.now(ZoneInfo(settings["alerts"]["timezone"])).date().isoformat()
    new_jobs, messages = state_store.apply_results(state, results, today, settings)

    # New jobs wait in these saved queues until each one is delivered.
    state["telegram_queue"] = alerts.send_queued_telegrams(
        state.get("telegram_queue", []) + new_jobs, settings
    )
    state["email_queue"] = state.get("email_queue", []) + new_jobs

    # A late or failed email is sent on the next run.
    slot = alerts.latest_email_slot(
        datetime.now(ZoneInfo(settings["alerts"]["timezone"])), settings
    )
    email_sent = True
    if state.get("last_email_slot") != slot.isoformat():
        jobs, earlier = alerts.digest_jobs(state, slot, state["email_queue"])
        subject, text, body = alerts.build_email(jobs, slot, earlier)
        email_sent = alerts.send_gmail(subject, text, body, include_friend=True)
        if email_sent:
            alerts.digest_sent(state, slot, jobs)

    # Status alerts stay saved until one is delivered.
    pending = state.get("pending_alerts", []) + messages
    state["pending_alerts"] = [message for message in pending if not alerts.notify(message)]

    # A daily message proves the whole pipeline is still running.
    status_sent = True
    if state.get("last_heartbeat") != today:
        working = sum(
            "error" not in result and not result["empty"] for result in results.values()
        )
        status_sent = alerts.notify(
            f"Internship scraper is running: {working}/{len(companies)} companies OK."
        )
        if status_sent:
            state["last_heartbeat"] = today

    state_store.save_state(state)

    print(f"{len(new_jobs)} new jobs, {len(state['telegram_queue'])} awaiting Telegram.")
    if state["telegram_queue"] or state["pending_alerts"] or not status_sent or not email_sent:
        # Failing the run makes GitHub warn you and blocks the health ping.
        print("Some alerts weren't delivered and will be retried next run.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
