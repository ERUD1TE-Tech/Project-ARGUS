# ADR 0002: P2 evaluation and experiment discipline

Date: 2026-12-25. Status: accepted.

## Two cohorts that are never mixed
- **Prospective** (`score`): forecasts recorded before their window began. Only this can
  support promoting a method.
- **Retrospective** (`replay`): rolling walk over 780 weeks of today's catalogue, each week
  forecast from complete weeks up to two weeks before it, as a live midweek run would.
  Magnitudes may since have been revised, so it is not leakage-free and cannot promote.

## Comparison rules
Methods are scored on identical cases: resolved, and forecast by every method. Brier, log
loss, ten-bin calibration with counts, and the Brier difference against `base-rate` with a
95% circular block bootstrap (8-week blocks, 2,000 resamples, fixed seed). Below 30 cases no
interval is given. `latest_revision` scores revisions apart from initial forecasts.

Promotion is judged pairwise against `base-rate`. The challenger must have forecast every
resolved baseline week since its first; it is judged once, on the first 104 of them, with a
circular block bootstrap at alpha 0.05 divided by the number of challengers. Even a pass is
only reported: nothing is promoted automatically. Block bootstraps are approximate, so
treat a narrow pass with suspicion.

A method's version is `__version__` plus a hash of its parameters, registered before its
first forecast; versions are never pooled. A changed formula must bump `__version__`.

No probabilities are recalibrated. A recalibration step, if ever added, must be fitted on
outcomes resolved before the forecast date and registered as its own experiment.

## Experiment registry
Each replay records its specification before fetching anything, then its result or its
failure. `score` reports how many experiments have been attempted.

## First replay, 2026-12-25 (retrospective)
Brier difference against base-rate; negative is better.

| Method | Before 2021 (208 weeks) | 2021 on (311 weeks) |
|---|---|---|
| base-rate (Brier) | 0.2251 | 0.2545 |
| persistence | -0.0004 [-0.0103, 0.0078] | -0.0062 [-0.0146, 0.0017] |
| negbin-52w | +0.0083 [-0.0080, 0.0244] | -0.0023 [-0.0129, 0.0075] |

No method is distinguishable from the base rate. The threshold was chosen from the 2021-on
weeks, so the earlier column is the less contaminated one.

## Not done
CRPS (no numeric forecasts exist), strata beyond the two periods (one domain, one horizon),
CPU and RAM accounting.
