"""Second question family: will US flu hospital admissions rise (docs/adr/0005).

Data is CDC's national weekly hospital respiratory table. A week is usable only if most
hospitals reported: a reporting lapse must never look like falling flu.
"""

import json
import time
import uuid
from datetime import UTC, date, datetime, timedelta

from . import __version__, usgs
from .contracts import ChangeQuestion, Forecast, iso, parse_utc
from .metrics import summarise

FAMILY = "flu-us-admissions-rise-weekly-v1"
SOURCE_ID = "cdc-nhsn-hrd"
URL = ("https://data.cdc.gov/resource/ua7e-t2fy.json?jurisdiction=USA"
       "&$select=weekendingdate,totalconfflunewadm,totalconfflunewadmperchosprep"
       "&$order=weekendingdate&$limit=2000")
FIRST_WEEK = date(2021, 8, 7)  # flu all but vanished before the 2021-22 season
MIN_COVERAGE = 50.0  # percent of hospitals reporting; 2024's lapse fell below this
MIN_PLAUSIBLE = 100  # national weekly admissions; the quietest usable week had 223
WINDOW_DAYS = 14  # "same time of year"
SETTLE_HOURS = 336  # the corrected table appears one to two weeks after the week ends
EXPIRY_DAYS = 45
WEEK = timedelta(days=7)
REPLAY_FROM = date(2022, 10, 1)
REPLAY_LAG = 2  # weeks between the last corrected week and the target, as seen live


def parse(raw: bytes) -> dict:
    """{week ending (Saturday): (admissions, percent of hospitals reporting)}."""
    try:
        rows = {date.fromisoformat(r["weekendingdate"][:10]):
                (float(r["totalconfflunewadm"]), float(r["totalconfflunewadmperchosprep"]))
                for r in json.loads(raw)}
    except (ValueError, TypeError, KeyError) as exc:
        raise usgs.SourceError(f"unreadable CDC table: {exc!r}") from exc
    if not rows:
        raise usgs.SourceError("CDC table is empty")
    return rows


def usable(rows: dict, week: date) -> bool:
    if week < FIRST_WEEK or week not in rows:
        return False
    admissions, coverage = rows[week]
    return coverage >= MIN_COVERAGE and admissions >= MIN_PLAUSIBLE


def changes(rows: dict) -> dict:
    """{week: did admissions rise from the week before}, only where both weeks are usable."""
    return {w: rows[w][0] > rows[w - WEEK][0]
            for w in sorted(rows) if usable(rows, w) and usable(rows, w - WEEK)}


def base_rate(seen: dict, target: date) -> float:
    """Smoothed share of rises at the same time of year."""
    def apart(a, b):
        d = abs(a.timetuple().tm_yday - b.timetuple().tm_yday)
        return min(d, 365 - d)
    near = [rose for w, rose in seen.items() if w < target and apart(w, target) <= WINDOW_DAYS]
    return (sum(near) + 1) / (len(near) + 2)


def persistence(seen: dict, target: date) -> float:
    """Smoothed P(rise), given the direction of the latest week we can see."""
    latest = max(seen)
    lag = target - latest
    after = [seen[w + lag] for w, rose in seen.items() if rose == seen[latest] and w + lag in seen]
    return (sum(after) + 1) / (len(after) + 2)


def probabilities(seen: dict, target: date) -> dict:
    return {"base-rate": base_rate(seen, target), "persistence": persistence(seen, target)}


def model_version() -> str:
    return f"{__version__}:flu-v1"


def question_for(now: datetime) -> ChangeQuestion:
    """The next Sunday-to-Saturday week that has not started."""
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = day + timedelta(days=6 - day.weekday() or 7)
    end = start + WEEK
    last = (start + timedelta(days=6)).date()
    return ChangeQuestion(
        question_id=f"{FAMILY}:{start:%Y-%m-%d}",
        event_type="flu_admissions_change",
        geography="United States, national total",
        target_definition=(f"Confirmed influenza hospital admissions for the week ending {last} "
                           f"exceed those for the week ending {last - WEEK}"),
        min_plausible=MIN_PLAUSIBLE,
        horizon_start=iso(start),
        horizon_end=iso(end),
        settle_hours=SETTLE_HOURS,
        expiry=iso(end + timedelta(days=EXPIRY_DAYS)),
        resolution_rule=(f"Both weeks from one CDC table retrieved at least {SETTLE_HOURS}h after the "
                         f"window closes: YES if the later is higher, else NO. Each needs "
                         f"{MIN_COVERAGE:g}% of hospitals reporting and {MIN_PLAUSIBLE} admissions; "
                         "otherwise INDETERMINATE after expiry, never NO."),
        resolution_source=URL,
    )


def _snapshot(ledger, raw: bytes, rows: dict) -> str:
    newest = datetime.combine(max(rows) + timedelta(days=1), datetime.min.time(), UTC)
    return ledger.add_snapshot(
        raw, source_id=SOURCE_ID, url=URL, dependency_group=SOURCE_ID,
        content=sorted([str(w), *v] for w, v in rows.items()), event_time_max=iso(newest))


def issue(ledger, fetcher=usgs.fetch) -> dict:
    run_id, started = uuid.uuid4().hex, time.monotonic()
    question = question_for(ledger.now())
    ledger.add_question(question)  # registered before looking at data
    target = (parse_utc(question.horizon_start) + timedelta(days=6)).date()
    try:
        raw = fetcher(URL)
        rows = parse(raw)
        seen = changes(rows)
        if len(seen) < 100 or target - max(seen) > 5 * WEEK:
            raise usgs.SourceError("history too short or more than five weeks old")
    except usgs.SourceError as exc:
        ledger.add_run(run_id, job="issue", status="abstained", question_id=question.question_id,
                       reason=str(exc), elapsed_s=round(time.monotonic() - started, 3))
        return {"question_id": question.question_id, "status": "abstained", "reason": str(exc)}
    evidence = ledger.get(f"evidence:{_snapshot(ledger, raw, rows)}")
    methods = probabilities(seen, target)
    previous = [f for f in ledger.all("forecast") if f["question_id"] == question.question_id]
    issued = []
    for method, probability in methods.items():
        prior = next((f for f in reversed(previous) if f["method_id"] == method), None)
        if prior and prior["probabilities"]["YES"] == probability:
            continue
        version = model_version()
        ledger.add_experiment(f"method:{method}:{version}", {
            "type": "method", "method_id": method, "model_version": version,
            "config": {"window_days": WINDOW_DAYS, "min_coverage": MIN_COVERAGE}})
        now = iso(ledger.now())
        ledger.add_forecast(Forecast(
            forecast_id=uuid.uuid4().hex, question_id=question.question_id, issue_time=now,
            information_cutoff=now, method_id=method,
            probabilities={"YES": probability, "NO": 1 - probability},
            evidence_ids=[evidence["evidence_id"]], dependency_groups=[SOURCE_ID],
            base_rate=methods["base-rate"], uncertainty={"usable_weeks": len(seen)},
            rationale=f"{method} on CDC admissions up to {max(seen)}",
            assumptions=["past seasons resemble this one"], model_version=version,
            run_id=run_id, supersedes=prior["forecast_id"] if prior else None))
        issued.append(method)
    ledger.add_run(run_id, job="issue", status="ok", question_id=question.question_id,
                   issued=issued, elapsed_s=round(time.monotonic() - started, 3))
    return {"question_id": question.question_id, "status": "ok", "issued": issued,
            "probability_yes": methods}


def resolve(ledger, fetcher=usgs.fetch) -> list[dict]:
    results = []
    for question in ledger.all("question"):
        question_id = question["question_id"]
        due = parse_utc(question["horizon_end"]) + timedelta(hours=question["settle_hours"])
        if (question["event_type"] != "flu_admissions_change" or ledger.now() < due
                or ledger.get(f"resolution:{question_id}")):
            continue
        week = (parse_utc(question["horizon_start"]) + timedelta(days=6)).date()
        try:
            raw = fetcher(URL)
            rows = parse(raw)
            if not (usable(rows, week) and usable(rows, week - WEEK)):
                raise usgs.SourceError("a week is missing or too few hospitals reported")
        except usgs.SourceError as exc:
            expired = ledger.now() >= parse_utc(question["expiry"])
            if expired:
                ledger.add_resolution(question_id, "INDETERMINATE", observed=None,
                                      evidence_ids=[], reason=str(exc))
            else:
                ledger.add_run(uuid.uuid4().hex, job="resolve", status="failed",
                               question_id=question_id, reason=str(exc), at=iso(ledger.now()))
            results.append({"question_id": question_id, "reason": str(exc),
                            "outcome": "INDETERMINATE" if expired else "waiting"})
            continue
        observed, before = int(rows[week][0]), int(rows[week - WEEK][0])
        outcome = "YES" if observed > before else "NO"
        ledger.add_resolution(question_id, outcome, observed=observed, baseline=before,
                              evidence_ids=[_snapshot(ledger, raw, rows)],
                              reason="registered rule applied")
        ledger.add_run(uuid.uuid4().hex, job="resolve", status="ok", question_id=question_id)
        results.append({"question_id": question_id, "outcome": outcome,
                        "observed": observed, "week_before": before})
    return results


def brief(ledger) -> dict:
    """Ledger evidence only: what the baselines saw."""
    question = question_for(ledger.now())
    mine = [f for f in ledger.all("forecast") if f["question_id"] == question.question_id]
    if not mine:
        raise ValueError("no baseline forecast for next week yet; run `issue` first")
    evidence_id = [f for f in mine if f["method_id"] == "base-rate"][-1]["evidence_ids"][0]
    rows = parse(ledger.read_snapshot(evidence_id))
    target = (parse_utc(question.horizon_start) + timedelta(days=6)).date()
    seen = changes(rows)
    same_time = {str(w): int(rows[w][0]) for year in range(1, 6)
                 for w in (target - year * 52 * WEEK + k * WEEK for k in range(-3, 3))
                 if usable(rows, w)}
    return {
        "question": question.target_definition,
        "question_id": question.question_id,
        "closes": question.horizon_start,
        "latest_week": str(max(seen)),
        "last_16_weeks": {str(w): [int(rows[w][0]), rows[w][1]] for w in sorted(rows)[-16:]},
        "same_time_in_past_seasons": same_time,
        "forecasts": {f["method_id"]: round(f["probabilities"]["YES"], 3) for f in mine},
        "evidence_id": evidence_id,
    }


def replay(ledger, fetcher=usgs.fetch) -> dict:
    """Walk past seasons. Corrected values are used, so results flatter every method."""
    run_id = uuid.uuid4().hex
    ledger.add_experiment(f"flu-replay:{run_id}", {
        "type": "replay", "family": FAMILY, "from": str(REPLAY_FROM), "lag_weeks": REPLAY_LAG,
        "model_version": model_version()})
    rows = parse(fetcher(URL))
    truth, table = changes(rows), {}
    for target, rose in truth.items():
        if target < REPLAY_FROM:
            continue
        seen = {w: r for w, r in truth.items() if w <= target - REPLAY_LAG * WEEK}
        for method, p in probabilities(seen, target).items():
            table.setdefault(method, {})[str(target)] = p
    report = summarise(table, {str(w): int(r) for w, r in truth.items()})
    ledger.add_run(run_id, job="replay", status="ok", family=FAMILY, matched_n=report["matched_n"])
    return {"status": "ok", "retrospective": True, **report}
