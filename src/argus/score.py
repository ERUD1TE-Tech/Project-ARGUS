"""Prospective report: only forecasts that were issued before their window."""

from datetime import timedelta

from .contracts import parse_utc
from .forecast import FAMILY
from .metrics import promotion, summarise


def _operations(ledger) -> dict:
    """What running this has cost, and what failed."""
    runs = ledger.all("run")
    jobs = [r for r in runs if r["job"] in ("issue", "resolve", "replay")]
    timed = [r["elapsed_s"] for r in jobs if "elapsed_s" in r]
    statuses = {}
    for run in jobs:
        key = f"{run['job']}:{run['status']}"
        statuses[key] = statuses.get(key, 0) + 1
    return {
        "runs": statuses,
        "fetches": sum(r["job"] == "fetch" and "bytes" in r for r in runs),
        "bytes_fetched": sum(r.get("bytes", 0) for r in runs),
        "mean_job_seconds": round(sum(timed) / len(timed), 2) if timed else None,
        "experiments_attempted": sum(e.get("type") != "method" for e in ledger.all("experiment")),
        "method_versions_registered": sum(e.get("type") == "method" for e in ledger.all("experiment")),
        "source_cost": 0,
    }


def score(ledger, family: str = FAMILY) -> dict:
    everything = ledger.all("question")
    questions = [q for q in everything if q["question_id"].startswith(family + ":")]
    current = {q["question_id"] for q in questions}
    resolutions = {r["question_id"]: r["outcome"] for r in ledger.all("resolution")
                   if r["question_id"] in current}
    outcomes = {q: int(o == "YES") for q, o in resolutions.items() if o in ("YES", "NO")}
    forecasts = [f for f in ledger.all("forecast") if f["question_id"] in current]
    versions = {}
    for f in forecasts:
        versions.setdefault(f["method_id"], set()).add(f["model_version"])
    first, latest = {}, {}
    for f in forecasts:
        p, question_id, method = f["probabilities"]["YES"], f["question_id"], f["method_id"]
        if len(versions[method]) > 1:  # a changed method is a different method
            method = f"{method}@{f['model_version']}"
        first.setdefault(method, {}).setdefault(question_id, p)
        latest.setdefault(method, {})[question_id] = p
    forecast_ids = {question_id for cases in first.values() for question_id in cases}

    starts = sorted(parse_utc(q["horizon_start"]) for q in questions)
    missed = 0
    if starts:  # every week from the first one through the week now under way was eligible
        week = timedelta(days=7)
        current = starts[0] + (ledger.now() - starts[0]) // week * week  # family's own weekday
        eligible = max(0, (current - starts[0]) // week + 1)
        missed = eligible - sum(s <= current for s in starts)

    initial = summarise(first, outcomes)
    return {
        "cohort": "prospective",
        "family": family,
        "questions_in_other_families": len(everything) - len(questions),
        "questions": len(questions),
        "weeks_never_registered": missed,
        "abstained": sum(q["question_id"] not in forecast_ids for q in questions),
        "resolved_yes_no": len(outcomes),
        "indeterminate": len(resolutions) - len(outcomes),
        "unresolved": len(questions) - len(resolutions),
        "questions_not_forecast": {
            method: len(questions) - len(cases) for method, cases in sorted(first.items())},
        "initial": initial,
        "latest_revision": summarise(latest, outcomes),
        "promotion": {method: promotion(first, outcomes, method, prospective=True)[1]
                      for method in sorted(first)},
        "operations": _operations(ledger),
    }
