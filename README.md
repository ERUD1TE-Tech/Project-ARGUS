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

**Design and research phase.** No functioning forecasting engine, live predictions, or independently verified predictive performance are claimed.

Designed by Donovan van Vuuren.
