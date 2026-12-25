"""Proper scores over resolved questions, with coverage so nothing hides."""

import math
from datetime import timedelta

from .contracts import parse_utc

MIN_SAMPLE = 30  # below this, differences between methods are not interpretable
BASELINE = "base-rate"


def brier(p: float, y: int) -> float:
    return (p - y) ** 2


def log_loss(p: float, y: int) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return -math.log(p if y else 1 - p)


def score(ledger) -> dict:
    questions = ledger.all("question")
    outcomes = {r["question_id"]: r["outcome"] for r in ledger.all("resolution")}
    first, latest = {}, {}
    for f in ledger.all("forecast"):
        key = (f["method_id"], f["question_id"])
        first.setdefault(key, f["probabilities"]["YES"])
        latest[key] = f["probabilities"]["YES"]
    forecast_ids = {question_id for _, question_id in first}
    starts = sorted(parse_utc(q["horizon_start"]) for q in questions)
    missed = 0
    if starts:  # every week from the first one through the week now under way was eligible
        now = ledger.now()
        current = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0)
        eligible = max(0, (current - starts[0]) // timedelta(days=7) + 1)
        missed = eligible - sum(s <= current for s in starts)

    report = {
        "questions": len(questions),
        "weeks_never_registered": missed,
        "abstained": sum(q["question_id"] not in forecast_ids for q in questions),
        "resolved_yes_no": sum(o != "INDETERMINATE" for o in outcomes.values()),
        "indeterminate": sum(o == "INDETERMINATE" for o in outcomes.values()),
        "unresolved": len(questions) - len(outcomes),
        "methods": {},
    }
    for label, table in (("initial", first), ("latest", latest)):
        for method in sorted({m for m, _ in table}):
            scored = {q: (p, int(outcomes[q] == "YES")) for (m, q), p in table.items()
                      if m == method and outcomes.get(q) in ("YES", "NO")}
            entry = report["methods"].setdefault(method, {})
            entry["questions_not_forecast"] = sum((method, q["question_id"]) not in table
                                                  for q in questions)
            if not scored:
                entry[label] = {"n": 0}
                continue
            n = len(scored)
            result = {"n": n,
                      "brier": sum(brier(*v) for v in scored.values()) / n,
                      "log_loss": sum(log_loss(*v) for v in scored.values()) / n,
                      "insufficient_sample": n < MIN_SAMPLE}
            paired = [(brier(p, y), brier(table[(BASELINE, q)], y))
                      for q, (p, y) in scored.items() if (BASELINE, q) in table]
            if method != BASELINE and paired:
                result["brier_minus_base_rate"] = sum(a - b for a, b in paired) / len(paired)
                result["paired_n"] = len(paired)
            entry[label] = result
    return report
