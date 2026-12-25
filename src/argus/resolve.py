"""Outcome resolution. Deliberately imports nothing from the forecasting code."""

import time
import uuid
from datetime import timedelta

from . import usgs
from .contracts import iso, parse_utc


def resolve(ledger, fetcher=usgs.fetch) -> list[dict]:
    """Resolve every due question from a fresh catalogue, by its own registered rule."""
    results = []
    for question in ledger.all("question"):
        question_id = question["question_id"]
        start, end = parse_utc(question["horizon_start"]), parse_utc(question["horizon_end"])
        if ledger.get(f"resolution:{question_id}"):
            continue
        if ledger.now() < end + timedelta(hours=question["settle_hours"]):
            continue
        started = time.monotonic()
        url = usgs.build_url(start, end, question["min_magnitude"])
        try:
            raw = fetcher(url)
            events = usgs.parse(raw, start, end, question["min_magnitude"])
            floor = question["min_plausible"]
            if len(events) <= question["threshold"] and len(events) < floor:
                raise usgs.SourceError(f"only {len(events)} events; catalogue looks incomplete")
        except usgs.SourceError as exc:
            # One blip after a long outage of the scheduler must not settle it for ever:
            # INDETERMINATE also needs an earlier failure at least a day old.
            expired = ledger.now() >= parse_utc(question["expiry"]) and any(
                run["job"] == "resolve" and run.get("question_id") == question_id
                and ledger.now() - parse_utc(run["at"]) >= timedelta(days=1)
                for run in ledger.all("run"))
            if expired:
                ledger.add_resolution(question_id, "INDETERMINATE", observed=None,
                                      evidence_ids=[], reason=str(exc))
            else:
                ledger.add_run(uuid.uuid4().hex, job="resolve", status="failed",
                               question_id=question_id, reason=str(exc), at=iso(ledger.now()))
            results.append({"question_id": question_id, "reason": str(exc),
                            "outcome": "INDETERMINATE" if expired else "pending"})
            continue
        evidence_id = ledger.add_snapshot(raw, source_id=usgs.SOURCE_ID, url=url,
                                          dependency_group=usgs.SOURCE_ID, content=events,
                                          **usgs.times(events))
        outcome = "YES" if len(events) > question["threshold"] else "NO"
        ledger.add_resolution(question_id, outcome, observed=len(events),
                              evidence_ids=[evidence_id], reason="registered rule applied")
        ledger.add_run(uuid.uuid4().hex, job="resolve", status="ok", question_id=question_id,
                       elapsed_s=round(time.monotonic() - started, 3))
        results.append({"question_id": question_id, "outcome": outcome, "observed": len(events)})
    return results
