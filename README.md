# Project ARGUS

**Autonomous global event forecasting and predictive intelligence**

ARGUS is a proposed research-grade observatory that continuously monitors publicly available information, discovers emerging developments, produces calibrated and time-bounded forecasts, and measures its performance against real outcomes.

> Observe the present. Anticipate the emerging. Forecast the possible. Verify against reality.

## Mission

Build a resource-efficient system that can expand the measurable boundaries of reliable forecasting across economic, geopolitical, environmental, public-health, technological, regulatory, societal and supply-chain domains. ARGUS is not an oracle: it must express uncertainty, abstain where evidence is insufficient, and distinguish detecting an ongoing event from predicting a future one.

## Operating cycle

```mermaid
flowchart TD
    A[Public data and observations] --> B[Evidence validation and provenance]
    B --> C[Global state and event discovery]
    C --> D[Forecast contract and baseline]
    D --> E[Adaptive multi-method analysis]
    E --> F[Calibrated forecast aggregation]
    F --> G[Adversarial validation]
    G --> H[Timestamped forecast ledger]
    H --> I[Independent outcome resolution]
    I --> J[Scoring and controlled experiments]
    J --> E
```

## Architectural principles

- **Evidence first:** preserve source lineage, publication and observation times, data vintages and uncertainty.
- **Outside view first:** compare every forecast to historical reference classes and simple baselines.
- **Adaptive inference:** select methods by target, horizon, historical skill and marginal cost.
- **Predictive convergence:** aggregate complementary forecasts without counting duplicated evidence as independent.
- **Scientific accountability:** preregister forecasts, score resolved outcomes and promote only validated improvements.
- **Resource efficiency:** deterministic processing first; expensive research or simulation only when justified.
- **Bounded scope:** aggregate public-interest forecasting; no individual surveillance or tactical targeting.

## Project documentation

- [Research-backed system blueprint](docs/ARGUS-BLUEPRINT.md)
- [Claude Code implementation bootstrap](CLAUDE.md)

## Status

**Early implementation (P0 to P2).** One vertical slice runs end to end on a weekly USGS earthquake-count question, with an append-only audit ledger and three simple baselines. No forecast has been resolved yet, and no predictive performance is claimed. A retrospective replay of 519 past weeks found no method distinguishable from the base rate. Choices and limits: [ADR 0001](docs/adr/0001-p0-p1-foundation.md), [ADR 0002](docs/adr/0002-p2-evaluation.md).

## Running it

Python 3.12+, no third-party runtime dependencies.

```sh
pip install -e .                 # or set PYTHONPATH=src
python -m argus run-once         # resolve what is due, then forecast next week
python -m argus score            # prospective scores, calibration, coverage, costs
python -m argus replay           # retrospective walk over past weeks; cannot promote
python -m argus health           # ledger integrity, overdue questions, evidence age
python -m argus verify-ledger    # prints the head hash; keep it, pass back with --expect
python -m unittest               # offline tests
```

`daily <backup-dir>` is the unattended job; `brief` and `submit` let an AI forecaster take part ([ADR 0003](docs/adr/0003-operation-and-ai-forecaster.md)).

`collect` snapshots many public sources and `sources` shows their state ([ADR 0004](docs/adr/0004-source-collection.md)).

Also `init`, `issue`, `resolve`, `backup` and `export`. Data goes to `./data` (or `--data` / `ARGUS_DATA`). Schedule `run-once` at least weekly; a week nobody ran is reported as never registered.

Designed by Donovan van Vuuren.
