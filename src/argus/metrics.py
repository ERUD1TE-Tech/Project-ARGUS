"""Proper scores, calibration bins, matched comparisons and the promotion rule.

Pure functions over {method: {case: p}} and {case: 0 or 1}; shared by the prospective
report and the retrospective replay so both are scored the same way.
"""

import math
import random

MIN_SAMPLE = 30  # below this, differences between methods are not interpretable
BASELINE = "base-rate"
PROMOTE_N = 104  # one predeclared look: the first two years of matched weeks
ALPHA = 0.05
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


def block_interval(values: list, alpha: float = ALPHA, seed: int = 0) -> list[float]:
    """Circular block bootstrap interval for the mean of a chronological series.

    Blocks wrap around the end, so the first and last weeks are drawn as often as the rest.
    """
    n = len(values)
    block = min(BLOCK, n)
    wrapped = values + values[:block - 1]
    rng = random.Random(seed)
    means = []
    for _ in range(RESAMPLES):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(wrapped[start:start + block])
        means.append(sum(sample[:n]) / n)
    means.sort()
    tail = int(alpha / 2 * RESAMPLES)
    return [means[tail], means[RESAMPLES - 1 - tail]]


def summarise(table: dict, outcomes: dict) -> dict:
    """Score every method on the identical cases: those resolved that all methods forecast.

    Case keys must sort chronologically.
    """
    if not table:
        return {"matched_n": 0, "insufficient_sample": True, "methods": {}}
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


def promotion(table: dict, outcomes: dict, method: str, *, prospective: bool) -> tuple[bool, str]:
    """May `method` replace the baseline? Only prospective evidence can ever say yes.

    The challenger must have forecast every resolved baseline case since its first, so it
    cannot choose its weeks. It is judged once, on the first PROMOTE_N of them, with alpha
    divided by the number of challengers.
    """
    if not prospective:
        return False, "retrospective evidence cannot promote a method"
    if method == BASELINE:
        return False, "this is the baseline"
    mine, base = table.get(method, {}), table.get(BASELINE, {})
    if not mine or not base:
        return False, "nothing to compare with the baseline"
    cases = sorted(c for c in set(outcomes) & set(base) if c >= min(mine))
    skipped = sum(c not in mine for c in cases)
    if skipped:
        return False, f"skipped {skipped} cases the baseline forecast"
    if len(cases) < PROMOTE_N:
        return False, f"{len(cases)} of {PROMOTE_N} matched prospective cases"
    differences = [brier(mine[c], outcomes[c]) - brier(base[c], outcomes[c])
                   for c in cases[:PROMOTE_N]]
    if block_interval(differences, ALPHA / max(1, len(table) - 1))[1] >= 0:
        return False, "no improvement over the baseline on the predeclared cases"
    return True, "beats the baseline prospectively; a person still has to decide"
