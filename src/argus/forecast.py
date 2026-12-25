"""The preregistered question family, three baselines, and the issue job.

The family is fixed (docs/adr/0001). Changing the magnitude or threshold means a new
FAMILY name, never an edit to questions already registered.
"""

import hashlib
import json
import math
import time
import uuid
from datetime import UTC, datetime, timedelta

from . import __version__, usgs
from .contracts import Forecast, Question, iso, parse_utc

FAMILY = "quake-m50-global-weekly-v2"  # v2: NO also needs no long quiet gap
MIN_MAGNITUDE = 5.0
THRESHOLD = 32  # median weekly count 2021-01-04..2026-12-21, fixed before any forecast
SETTLE_HOURS = 72
EXPIRY_DAYS = 30
MIN_PLAUSIBLE = 10  # quietest week 2021-2026 had 16; fewer means the catalogue is incomplete
MAX_GAP_HOURS = 96  # longest real gap 2011-2026 was 66h
HISTORY_WEEKS = 260
RECENT_WEEKS = 52
CACHE_HOURS = 6
WEEK = timedelta(days=7)


def monday(moment: datetime) -> datetime:
    day = moment.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day - timedelta(days=day.weekday())


def question_for(start: datetime) -> Question:
    end = start + WEEK
    return Question(
        question_id=f"{FAMILY}:{start:%Y-%m-%d}",
        event_type="earthquake_count",
        geography="global",
        target_definition=(f"Number of USGS ComCat earthquakes with magnitude >= {MIN_MAGNITUDE} "
                           f"and origin time in [{iso(start)}, {iso(end)}) exceeds {THRESHOLD}"),
        min_magnitude=MIN_MAGNITUDE,
        threshold=THRESHOLD,
        min_plausible=MIN_PLAUSIBLE,
        max_gap_hours=MAX_GAP_HOURS,
        horizon_start=iso(start),
        horizon_end=iso(end),
        settle_hours=SETTLE_HOURS,
        expiry=iso(end + timedelta(days=EXPIRY_DAYS)),
        resolution_rule=(f"Count in a catalogue retrieved at least {SETTLE_HOURS}h after the "
                         f"window closes: YES if > {THRESHOLD}, else NO. NO needs at least "
                         f"{MIN_PLAUSIBLE} events and no gap over {MAX_GAP_HOURS}h without one. An "
                         "unobtainable, partial or implausible catalogue is not NO; it is INDETERMINATE after expiry."),
        resolution_source=usgs.BASE_URL,
    )


def weekly_counts(events: list, end: datetime, weeks: int) -> list[int]:
    start_ms = (end - weeks * WEEK).timestamp() * 1000
    counts = [0] * weeks
    for _, when, *_ in events:
        index = int((when - start_ms) // (WEEK.total_seconds() * 1000))
        if 0 <= index < weeks:
            counts[index] += 1
    return counts


def base_rate(counts: list[int], threshold: int) -> float:
    """Laplace-smoothed share of past weeks above the threshold."""
    return (sum(c > threshold for c in counts) + 1) / (len(counts) + 2)


def persistence(counts: list[int], threshold: int, lag: int) -> float:
    """Smoothed P(above), given the state `lag` weeks earlier (the latest week we can see)."""
    above = [c > threshold for c in counts]
    state = above[-1]
    matches = [later for earlier, later in zip(above, above[lag:]) if earlier == state]
    return (sum(matches) + 1) / (len(matches) + 2)


def negative_binomial(counts: list[int], threshold: int) -> float:
    """P(count > threshold) by method of moments; Poisson if not overdispersed."""
    n = len(counts)
    mean = sum(counts) / n
    variance = sum((c - mean) ** 2 for c in counts) / (n - 1)
    if variance <= mean * (1 + 1e-9):
        def log_pmf(k):
            return k * math.log(mean) - mean - math.lgamma(k + 1)
    else:
        size, p = mean ** 2 / (variance - mean), mean / variance

        def log_pmf(k):
            return (math.lgamma(k + size) - math.lgamma(size) - math.lgamma(k + 1)
                    + size * math.log(p) + k * math.log1p(-p))
    cdf = sum(math.exp(log_pmf(k)) for k in range(threshold + 1))
    return min(1.0, max(0.0, 1.0 - cdf))


def history(ledger, start, end, fetcher):
    """Return (events, evidence record) for 260 weeks. Only complete-looking data is stored."""
    url = usgs.build_url(start, end, MIN_MAGNITUDE)
    now = ledger.now()
    cached = [r for r in ledger.retrievals()
              if r["url"] == url and now - parse_utc(r["retrieved_at"]) < timedelta(hours=CACHE_HOURS)]
    raw = ledger.read_snapshot(cached[-1]["evidence_id"]) if cached else fetcher(url)
    events = usgs.parse(raw, start, end, MIN_MAGNITUDE)
    if min(weekly_counts(events, end, HISTORY_WEEKS)) < MIN_PLAUSIBLE:
        raise usgs.SourceError("history has an implausibly quiet week; catalogue incomplete")
    evidence_id = cached[-1]["evidence_id"] if cached else ledger.add_snapshot(
        raw, source_id=usgs.SOURCE_ID, url=url, dependency_group=usgs.SOURCE_ID,
        content=events, **usgs.times(events))
    return events, ledger.get(f"evidence:{evidence_id}")


def probabilities(counts: list[int], threshold: int, lag: int) -> dict:
    """Every method's P(YES) from complete weekly counts; shared by live issue and replay."""
    return {
        "base-rate": base_rate(counts, threshold),
        "persistence": persistence(counts, threshold, lag),
        "negbin-52w": negative_binomial(counts[-RECENT_WEEKS:], threshold),
    }


def method_configs() -> dict:
    """What defines each method. A changed formula must also bump __version__."""
    return {
        "base-rate": {"window_weeks": HISTORY_WEEKS},
        "persistence": {"window_weeks": HISTORY_WEEKS},
        "negbin-52w": {"recent_weeks": RECENT_WEEKS},
    }


def model_version(method: str) -> str:
    config = json.dumps(method_configs()[method], sort_keys=True).encode()
    return f"{__version__}:{hashlib.sha256(config).hexdigest()[:8]}"


def issue(ledger, fetcher=usgs.fetch) -> dict:
    """Register next week's question, then forecast it or record why we abstained."""
    run_id = uuid.uuid4().hex
    started = time.monotonic()
    history_end = monday(ledger.now())  # one reading, so both ends agree across midnight
    start = history_end + WEEK
    question = question_for(start)
    ledger.add_question(question)  # registered before looking at data: no cherry-picking
    try:
        events, evidence = history(ledger, history_end - HISTORY_WEEKS * WEEK, history_end, fetcher)
        counts = weekly_counts(events, history_end, HISTORY_WEEKS)
        if ledger.now() >= start:
            raise usgs.SourceError("the window started while data was being fetched")
    except usgs.SourceError as exc:
        ledger.add_run(run_id, job="issue", status="abstained",
                       question_id=question.question_id, reason=str(exc),
                       elapsed_s=round(time.monotonic() - started, 3))
        return {"question_id": question.question_id, "status": "abstained", "reason": str(exc)}

    cutoff = iso(ledger.now())
    lag = (start - history_end) // WEEK + 1
    recent = counts[-RECENT_WEEKS:]
    methods = probabilities(counts, THRESHOLD, lag)
    issued = []
    previous = [f for f in ledger.all("forecast") if f["question_id"] == question.question_id]
    for method, probability in methods.items():
        prior = next((f for f in reversed(previous) if f["method_id"] == method), None)
        if prior and prior["probabilities"]["YES"] == probability:
            continue  # nothing changed, so no revision
        version = model_version(method)
        ledger.add_experiment(f"method:{method}:{version}", {
            "type": "method", "method_id": method, "model_version": version,
            "config": method_configs()[method]})
        ledger.add_forecast(Forecast(
            forecast_id=uuid.uuid4().hex,
            question_id=question.question_id,
            issue_time=iso(ledger.now()),
            information_cutoff=cutoff,
            method_id=method,
            probabilities={"YES": probability, "NO": 1 - probability},
            evidence_ids=[evidence["evidence_id"]],
            dependency_groups=[evidence["dependency_group"]],
            base_rate=methods["base-rate"],
            uncertainty={"history_weeks": HISTORY_WEEKS, "recent_weeks": RECENT_WEEKS,
                         "recent_mean_count": sum(recent) / len(recent)},
            rationale=f"{method} on weekly USGS counts up to {iso(history_end)}",
            assumptions=["weekly counts are exchangeable enough for a simple baseline"],
            model_version=version,
            run_id=run_id,
            supersedes=prior["forecast_id"] if prior else None,
        ))
        issued.append(method)
    ledger.add_run(run_id, job="issue", status="ok", question_id=question.question_id,
                   issued=issued, elapsed_s=round(time.monotonic() - started, 3))
    return {"question_id": question.question_id, "status": "ok", "issued": issued,
            "probability_yes": methods}
