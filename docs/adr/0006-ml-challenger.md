# 0006: Machine-learning challenger

Status: accepted, 2026-12-26 (owner: "upgrade the system with the best possible machine learning").

## Decision
Add one optional method, `chronos-2` (amazon/chronos-2, Apache-2.0, weights pinned by revision),
to both question families. It is a challenger under ADR 0002: scored forward, never promoted
automatically. The core stays standard-library only; this amends ADR 0001 for one optional
module (`argus/ml.py`). The judgmental forecaster is not shown it, so protocol-1 is unchanged.

## Evidence (retrospective, cannot promote)
Walk-forward Brier scores, two weeks ahead; lower is better. Models tried: logistic regression,
random forest, LightGBM, TabPFN v2, Chronos-2, and two fixed blends.

| Weeks | Chronos-2 | Best existing | Next best learned |
|---|---|---|---|
| quake, 337 older | 0.2352 | 0.2383 | 0.2390 |
| quake, 182 newest | 0.2279 | 0.2399 | 0.2312 |
| flu, 123 older | 0.1383 | 0.1559 | 0.1522 |
| flu, 67 newest | 0.1028 | 0.1161 | 0.1104 |

Every 95% interval against the best existing method includes zero. Flu uses corrected CDC
figures, which flatters all methods, and the pretrained weights may include older data.
TabPFN was run lightened on flu (2 estimators, 1000 rows) and scored worse than the base rate.

The shipped code (live history length, under-reported weeks dropped) scored quake 0.2355 against
persistence 0.2389 over 519 weeks, and flu 0.1399 against 0.1572 over 190. On the 59 flu weeks after
the model's release it scored 0.114, behind the base rate's 0.108: the edge there is unproven.

## Consequences
- Adding a challenger tightens the promotion threshold for every challenger (ADR 0002).
- Runs on CPU. A failure is recorded and marks the daily run not ok; baselines are unaffected.
