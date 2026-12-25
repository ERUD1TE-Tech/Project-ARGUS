"""Rolling chronological replay over past weeks. Retrospective, so never promotable.

Each past week is forecast from the weeks a live run would have had (complete up to two
weeks before the target). What cannot be reproduced: magnitudes as they were published at
the time. The catalogue is today's revised one.
"""

import time
import uuid

from . import __version__, forecast, usgs
from .contracts import iso
from .metrics import BASELINE, BLOCK, MIN_SAMPLE, RESAMPLES, promotion, summarise

CHUNKS = 3  # 3 x 260 weeks: five to warm up, about ten to evaluate
LAG = 2
# The threshold was chosen as the median of weeks from this Monday on.
THRESHOLD_CHOSEN_FROM = "2021-01-04"


def walk(counts: list[int], threshold: int, window: int, lag: int = LAG):
    """Yield (index, probabilities) for each week, using only counts[:index - lag + 1]."""
    for index in range(window + lag - 1, len(counts)):
        yield index, forecast.probabilities(counts[:index - lag + 1][-window:], threshold, lag)


def replay(ledger, fetcher=usgs.fetch) -> dict:
    """Register the experiment, run it, and record the result even if it fails."""
    started = time.monotonic()
    experiment_id = uuid.uuid4().hex
    end = forecast.monday(ledger.now())
    first = end - CHUNKS * forecast.HISTORY_WEEKS * forecast.WEEK
    spec = {
        "experiment_id": experiment_id, "cohort": "retrospective", "family": forecast.FAMILY,
        "baseline": BASELINE, "metric": "brier", "lag_weeks": LAG,
        "methods": forecast.method_configs(), "code_version": __version__,
        "threshold": forecast.THRESHOLD, "threshold_chosen_from": THRESHOLD_CHOSEN_FROM,
        "min_plausible": forecast.MIN_PLAUSIBLE, "resamples": RESAMPLES, "seed": 0,
        "data_from": iso(first), "data_to": iso(end),
        "interval": f"circular block bootstrap, {BLOCK} weeks, 95%", "min_sample": MIN_SAMPLE,
        "can_promote": False,
    }
    ledger.add_experiment(experiment_id, spec)
    try:
        counts, evidence_ids = [], []
        span = forecast.HISTORY_WEEKS * forecast.WEEK
        for chunk in range(CHUNKS):
            chunk_end = first + (chunk + 1) * span
            events, evidence = forecast.history(ledger, chunk_end - span, chunk_end, fetcher)
            counts += forecast.weekly_counts(events, chunk_end, forecast.HISTORY_WEEKS)
            evidence_ids.append(evidence["evidence_id"])

        periods = {"before_threshold_window": {}, "threshold_window": {}}
        outcomes = {}
        for index, probabilities in walk(counts, forecast.THRESHOLD, forecast.HISTORY_WEEKS):
            week = f"{first + index * forecast.WEEK:%Y-%m-%d}"
            outcomes[week] = int(counts[index] > forecast.THRESHOLD)
            period = ("threshold_window" if week >= THRESHOLD_CHOSEN_FROM
                      else "before_threshold_window")
            for method, p in probabilities.items():
                periods[period].setdefault(method, {})[week] = p
        results = {name: summarise(table, outcomes) for name, table in periods.items()}
    except BaseException as exc:  # interrupted or crashed attempts stay on record too
        ledger.add_run(uuid.uuid4().hex, job="replay", status="failed",
                       experiment_id=experiment_id, reason=f"{type(exc).__name__}: {exc}")
        if not isinstance(exc, usgs.SourceError):
            raise
        return {"experiment_id": experiment_id, "status": "failed", "reason": str(exc)}

    ledger.add_run(uuid.uuid4().hex, job="replay", status="ok", experiment_id=experiment_id,
                   evidence_ids=evidence_ids, results=results,
                   elapsed_s=round(time.monotonic() - started, 3))
    return {
        "experiment_id": experiment_id, "status": "ok", "cohort": "retrospective",
        "caveat": ("revised catalogue, not what was known then; the threshold was chosen from "
                   f"weeks since {THRESHOLD_CHOSEN_FROM}; cannot promote any method"),
        "results": results,
        "promotion": {m: promotion({}, {}, m, prospective=False)[1]
                      for m in forecast.method_configs()},
    }
