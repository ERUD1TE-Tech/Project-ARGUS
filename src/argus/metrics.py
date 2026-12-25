"""Proper scores, calibration bins, matched comparisons and the promotion rule.

Pure functions over {method: {case: p}} and {case: 0 or 1}; shared by the prospective
report and the retrospective replay so both are scored the same way.
"""

import math
import random

MIN_SAMPLE = 30  # below this, differences between methods are not interpretable
BASELINE = "base-rate"
BLOCK = 8  # weeks resampled together, because aftershock bursts make neighbours dependent
RESAMPLES = 2000


def brier(p: float, y: int) -> float:
    return (p - y) ** 2


def log_loss(p: float, y: int) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return -math.log(p if y else 1 - p)


def calibration_bins(pairs: list, bins: int = 10) -> list[dict]:
    """Non-empty equal-width bins of (p, y), with counts so thin bins are visible."""
    grouped = {}
    for p, y in pairs:
        grouped.setdefault(min(int(p * bins), bins - 1), []).append((p, y))
    return [{"from": i / bins, "to": (i + 1) / bins, "n": len(group),
             "mean_p": sum(p for p, _ in group) / len(group),
             "observed": sum(y for _, y in group) / len(group)}
            for i, group in sorted(grouped.items())]


def block_interval(values: list, seed: int = 0) -> list[float]:
    """95% moving-block bootstrap interval for the mean of a chronological series."""
    n = len(values)
    block = min(BLOCK, n)
    rng = random.Random(seed)
    means = []
    for _ in range(RESAMPLES):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n - block + 1)
            sample.extend(values[start:start + block])
        means.append(sum(sample[:n]) / n)
    means.sort()
    return [means[int(0.025 * RESAMPLES)], means[int(0.975 * RESAMPLES) - 1]]


def summarise(table: dict, outcomes: dict) -> dict:
    """Score every method on the identical cases: those resolved that all methods forecast.

    Case keys must sort chronologically.
    """
    if not table:
        return {"matched_n": 0, "methods": {}}
    cases = sorted(set(outcomes).intersection(*table.values()))
    report = {"matched_n": len(cases), "insufficient_sample": len(cases) < MIN_SAMPLE,
              "methods": {}}
    if not cases:
        return report
    for method, forecasts in sorted(table.items()):
        pairs = [(forecasts[c], outcomes[c]) for c in cases]
        result = {"brier": sum(brier(*v) for v in pairs) / len(pairs),
                  "log_loss": sum(log_loss(*v) for v in pairs) / len(pairs),
                  "calibration": calibration_bins(pairs)}
        if method != BASELINE and BASELINE in table:
            differences = [brier(forecasts[c], outcomes[c]) - brier(table[BASELINE][c], outcomes[c])
                           for c in cases]
            result["brier_minus_base_rate"] = sum(differences) / len(differences)
            if len(cases) >= MIN_SAMPLE:
                result["interval_95"] = block_interval(differences)
        report["methods"][method] = result
    return report


def promotion(summary: dict, method: str, *, prospective: bool) -> tuple[bool, str]:
    """May `method` replace the baseline? Only prospective evidence can ever say yes."""
    if not prospective:
        return False, "retrospective evidence cannot promote a method"
    if method == BASELINE:
        return False, "this is the baseline"
    interval = summary["methods"].get(method, {}).get("interval_95")
    if interval is None:
        return False, f"fewer than {MIN_SAMPLE} matched prospective cases"
    if interval[1] >= 0:
        return False, "no improvement over the baseline at 95%"
    return True, "beats the baseline prospectively; a person still has to decide"
