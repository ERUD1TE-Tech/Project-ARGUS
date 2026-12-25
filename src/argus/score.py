"""Prospective report: only forecasts that were issued before their window."""

from datetime import timedelta

from .contracts import parse_utc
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
        "experiments_attempted": len(ledger.all("experiment")),
        "source_cost": 0,
    }


def score(ledger) -> dict:
    questions = ledger.all("question")
    resolutions = {r["question_id"]: r["outcome"] for r in ledger.all("resolution")}
    outcomes = {q: int(o == "YES") for q, o in resolutions.items() if o in ("YES", "NO")}
    first, latest = {}, {}
    for f in ledger.all("forecast"):
        p, question_id = f["probabilities"]["YES"], f["question_id"]
        first.setdefault(f["method_id"], {}).setdefault(question_id, p)
        latest.setdefault(f["method_id"], {})[question_id] = p
    forecast_ids = {question_id for cases in first.values() for question_id in cases}

    starts = sorted(parse_utc(q["horizon_start"]) for q in questions)
    missed = 0
    if starts:  # every week from the first one through the week now under way was eligible
        now = ledger.now()
        current = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0)
        eligible = max(0, (current - starts[0]) // timedelta(days=7) + 1)
        missed = eligible - sum(s <= current for s in starts)

    initial = summarise(first, outcomes)
    return {
        "cohort": "prospective",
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
        "promotion": {method: promotion(initial, method, prospective=True)[1]
                      for method in sorted(first)},
        "operations": _operations(ledger),
    }
