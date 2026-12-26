"""Optional machine-learning challenger: Chronos-2, a pretrained forecasting model (ADR 0006).

It forecasts from the same frozen evidence as the baselines. Without the ML libraries the
rest of ARGUS runs unchanged.
"""

import functools
import importlib.util
import math
import os
import uuid

from . import flu, forecast
from .contracts import Forecast, iso, parse_utc

METHOD = "chronos-2"
MODEL = "amazon/chronos-2"
REVISION = "915ec4364a8c2ad819c5cbfaf17fb092943969b0"  # weights are pinned
LEVELS = [0.01, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99]
LIMITS = (0.02, 0.98)  # a pretrained model is never treated as certain
CONTEXT = 512


def available() -> bool:
    return importlib.util.find_spec("chronos") is not None


@functools.lru_cache(maxsize=1)
def _pipeline():
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from chronos import BaseChronosPipeline

    return BaseChronosPipeline.from_pretrained(MODEL, revision=REVISION, device_map="cpu")


def quantiles(series: list, horizon: int) -> list:
    """The model's LEVELS quantiles for the value `horizon` steps after the series."""
    import torch

    out, _ = _pipeline().predict_quantiles(
        [torch.tensor(series[-CONTEXT:], dtype=torch.float32).reshape(1, -1)],
        prediction_length=horizon, quantile_levels=LEVELS)
    return sorted(out[0].reshape(horizon, len(LEVELS))[horizon - 1].tolist())


def above(values: list, threshold: float) -> float:
    """P(value > threshold), interpolated between quantiles and kept inside LIMITS."""
    if threshold <= values[0]:
        below = 0.0
    elif threshold >= values[-1]:
        below = 1.0
    else:
        i = next(i for i, v in enumerate(values) if v >= threshold)
        share = (threshold - values[i - 1]) / (values[i] - values[i - 1])
        below = LEVELS[i - 1] + share * (LEVELS[i] - LEVELS[i - 1])
    return min(LIMITS[1], max(LIMITS[0], 1 - below))


def quake_probability(counts: list, lag: int, predict=quantiles) -> float:
    return above(predict(counts, lag), forecast.THRESHOLD + 0.5)


def flu_probability(rows: dict, target, predict=quantiles) -> float:
    """Forecasts the weekly log change, from weeks where both figures are usable."""
    seen = flu.changes(rows)
    series = [math.log((rows[w][0] + 5) / (rows[w - flu.WEEK][0] + 5)) for w in seen]
    return above(predict(series, (target - max(seen)) // flu.WEEK), 0.0)


def _probability(ledger, question: dict, evidence: dict, predict) -> float:
    raw = ledger.read_snapshot(evidence["evidence_id"])
    start = parse_utc(question["horizon_start"])
    if question["event_type"] == "flu_admissions_change":
        return flu_probability(flu.parse(raw), (start + 6 * (flu.WEEK / 7)).date(), predict)
    end = forecast.monday(parse_utc(evidence["available_at"]))
    events = forecast.usgs.parse(raw, end - forecast.HISTORY_WEEKS * forecast.WEEK, end,
                                 forecast.MIN_MAGNITUDE)
    counts = forecast.weekly_counts(events, end, forecast.HISTORY_WEEKS)
    return quake_probability(counts, (start - end) // forecast.WEEK + 1, predict)


def issue(ledger, question_id: str, predict=None) -> dict:
    """Add the challenger's forecast beside the baselines, on the evidence they used."""
    if predict is None and not available():
        return {"question_id": question_id, "status": "unavailable"}
    question = ledger.get(f"question:{question_id}")
    mine = [f for f in ledger.all("forecast") if f["question_id"] == question_id]
    base = [f for f in mine if f["method_id"] == "base-rate"]
    if not base:
        return {"question_id": question_id, "status": "no baseline forecast"}
    base, prior = base[-1], next((f for f in reversed(mine) if f["method_id"] == METHOD), None)
    run_id = uuid.uuid4().hex
    try:
        evidence = ledger.get(f"evidence:{base['evidence_ids'][0]}")
        probability = _probability(ledger, question, evidence, predict or quantiles)
        if prior and abs(prior["probabilities"]["YES"] - probability) < 1e-6:
            return {"question_id": question_id, "status": "ok", "probability_yes": probability}
        version = f"{MODEL}@{REVISION[:8]}:ml-v1"
        ledger.add_experiment(f"method:{METHOD}:{version}", {
            "type": "method", "method_id": METHOD, "model_version": version,
            "config": {"levels": LEVELS, "limits": list(LIMITS), "context": CONTEXT}})
        ledger.add_forecast(Forecast(
            forecast_id=uuid.uuid4().hex, question_id=question_id, issue_time=iso(ledger.now()),
            information_cutoff=base["information_cutoff"], method_id=METHOD,
            probabilities={"YES": probability, "NO": 1 - probability},
            evidence_ids=base["evidence_ids"], dependency_groups=base["dependency_groups"],
            base_rate=base["base_rate"], uncertainty={"kind": "model quantiles"},
            rationale="Chronos-2 on the same evidence as the baselines",
            assumptions=["pretrained weights may include past data: only forward scores count"],
            model_version=version, run_id=run_id,
            supersedes=prior["forecast_id"] if prior else None))
    except Exception as exc:  # the challenger must never stop the baselines
        reason = f"{type(exc).__name__}: {exc}"
        ledger.add_run(run_id, job="ml", status="failed", question_id=question_id,
                       reason=reason, at=iso(ledger.now()))
        return {"question_id": question_id, "status": "failed", "reason": reason}
    ledger.add_run(run_id, job="ml", status="ok", question_id=question_id)
    return {"question_id": question_id, "status": "ok", "probability_yes": probability}
