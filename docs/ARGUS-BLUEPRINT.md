# ARGUS — System Blueprint v0.1

## 1. Research conclusion and scope

ARGUS is a proposed autonomous, public-data predictive intelligence observatory. Its objective is to produce useful, calibrated, verifiable forecasts of aggregate real-world developments at reasonable computational cost. It is not a general-purpose oracle. Unprecedented events, sparse measurements, strategic behaviour and regime change can make forecasting fundamentally unreliable.

The prior Undermind research surfaced 244 relevant references, not 244 independent validations of this design. Evidence from forecasting competitions and live benchmarks favours strong baselines, complementary signals, calibrated aggregation, rigorous time-aware evaluation and cost-aware data acquisition. Open-world discovery, broad cross-domain causal modelling and reliable forecasting of novel event onsets remain research hypotheses.

## 2. Operating requirements

- Observe: ingest lawful public information with explicit timestamps and provenance.
- Anticipate: discover candidate questions and identify why they warrant monitoring.
- Predict: publish time-bounded, probabilistic forecasts with clear resolution criteria.
- Simulate: explore conditional outcomes and downstream effects, clearly separated from predictions.
- Explain: expose evidence, source dependencies, prior, changes, uncertainty and model versions.
- Verify: independently resolve outcomes, including non-events, indeterminate results and revisions.
- Evolve: evaluate incremental predictive value with locked, prospective experiments.

Scope: aggregate public-interest economic, environmental, societal, public-health, technological, regulatory, energy, agricultural, supply-chain and geopolitical developments. Do not collect private personal information, profile individuals, provide tactical targeting, or turn exploratory scenarios into asserted facts.

## 3. Analytical vector catalogue

The following 69 candidates are a design taxonomy, not independent evidence streams or mandatory engines. Predictors, inference operators, discovery methods, validation and reliability functions are distinct. Reuse infrastructure; activate methods only when justified by the target.

| Family | Candidate vectors |
|---|---|
| Historical and temporal (7) | Historical analysis; reference-class forecasting; trend; cyclical; sequential pattern; temporal; regime-change |
| Statistical and predictive (7) | Predictive analysis; probabilistic analysis; Bayesian inference; correlation; anomaly detection; time-to-event; ensemble forecasting |
| Causal and systemic (8) | Causal inference; dependency; network; cascade; system dynamics; tipping points; cross-domain; second-order |
| Real-time and emerging (8) | Leading indicators; horizon scanning; weak signals; momentum; sentiment; narrative; aggregate behaviour; nowcasting |
| Strategic and anticipatory (8) | Scenario analysis; Monte Carlo; agent-based models; game theory; incentives; capability and constraints; counterfactuals; strategic foresight |
| Collective and external (5) | Expert consensus; prediction-market information; crowd forecasting; Delphi; institutional forecasts |
| Adversarial and verification (8) | Competing hypotheses; contradiction; disinformation; source credibility; uncertainty; adversarial review; retrospective analysis; drift |
| Extended methods (18) | Spatiotemporal; precursor-chain; hazard modelling; information diffusion; cross-lagged; structural vulnerability; change-point; entropy; hierarchical forecasting; analogical reasoning; decomposition; conditional forecasting; forecast revision; predictability assessment; value of information; sensitivity; temporal decay; data coverage |

## 4. Methodological priority

Critical foundation: reference classes; empirical forecasting; Bayesian updates when likelihoods are defensible; ensemble forecasting; structured probabilistic judgement; evidence triangulation; probability calibration; decomposition; temporal validation.

High-value candidates: adaptive model selection, horizon scanning, spatiotemporal models, statistical learning, causal inference, competing hypotheses, value of information and scenario planning.

Experimental: complex systems, agent-based simulations, critical transitions, cross-domain causal propagation. Never imply a causal link solely from correlation, simulations or LLM assertions.

## 5. System architecture

| Layer | Contract and responsibility |
|---|---|
| Source adapters | Fetch structured data and public text; enforce rate limits, licences, terms of access and explicit error states. |
| Evidence store | Preserve original snapshots or permitted hashes/excerpts, source identifiers, publication/availability times, retrieval times, language, versions and dependency groups. |
| Global state | Maintain entity/event IDs, geo/time granularity, versioned observations and evidence-backed relationships. Start relational; graph projection only when required. |
| Discovery | Detect changes, generate candidate forecast contracts, reject duplicates and ambiguous or unresolvable questions. |
| Baseline stack | Base rate/reference class, persistence/seasonal naive, task-specific simple model; abstain when inputs are insufficient. |
| Inference router | Select model families by target type, horizon, coverage, prior skill and budget. |
| Forecast operators | Model-specific predictive distributions, evidence references, uncertainty, validity limits and version. |
| Convergence | Equal-weight/median baseline, then learn regularized, historical out-of-sample weighting when justified. Avoid correlated source and model duplication. |
| Calibration | Calibrate on previously resolved chronological cohorts. Separate probability from evidence strength and confidence in model reliability. |
| Adversarial review | Contradictory evidence, stale records, manipulated or republished sources, logical consistency, leakage and forecast sensitivity. |
| Ledger | Append-only forecasts, revisions and experiment metadata; hash chain and independently retained periodic checkpoints. Hash chains alone are tamper-evident, not tamper-proof. |
| Resolution | Use preregistered authoritative sources; separate resolver from forecaster; record YES/NO/numeric/indeterminate and disputes. |
| Evaluation/R&D | Score all eligible cases; champion/challenger, source/model ablation, event-disjoint splits, live lockboxes and resource tracking. |

## 6. Forecast contract

Minimum schema:
- forecast_id, question_id, event_type, geography, target_definition, outcome_type
- issue_time_utc, information_cutoff_utc, horizon_start/end, expiry, resolution_rule, authoritative_resolution_sources
- evidence_snapshot_ids, dependency_group_ids, data_vintages, source_availability_times
- base_rate, baseline_predictions, selected_method_ids, probability/distribution, uncertainty metadata
- rationale_summary, evidence_for/against, assumptions, abstention_reason if applicable, trigger or invalidation conditions
- model_version, prompt_version (if applicable), code/config version, run_id, resource_usage
- supersedes_forecast_id (nullable); immutable revision records
- outcome_resolution_id (separate record, never overwrite a forecast).

Support binary outcomes, mutually exclusive/collectively exhaustive categories, numeric distributions and time-to-event distributions. Check probability normalization and hierarchy coherence. Conditional scenarios must be explicitly labelled; do not multiply dependent event probabilities without a defensible model.

## 7. Two independent portfolios

**Structured:** stable, preregistered question families across several domains, all eligible cases sampled according to rules. Includes non-events and prevents cherry-picking.

**Emergent:** horizon scan, candidate extraction, novelty scoring, duplicate detection, objective resolver and deadline. Evaluate its discovery coverage using a defined external event corpus; match forecasts to outcomes under preregistered semantic/geographic/time criteria. Score false alerts, duplicates, missed events and lead time separately.

Do not infer discovery skill from accuracy on supplied questions. Distinguish detection, nowcasting, onset prediction, continuation and conditional impact projection.

## 8. Adaptive orchestration

1. Validate evidence and form a resolvable question.
2. Fetch historical base rate and choose eligible deterministic baselines.
3. Use task-appropriate forecasts; do not run all 69 vectors.
4. Compare forecast disagreement and evidence quality; estimate expected incremental benefit of more work.
5. Escalate to focused retrieval, alternative models or carefully bounded LLM research if justified.
6. Aggregate, calibrate, check sensitivity to evidence removal and publish or abstain.
7. Revisit when material new evidence arrives or at predefined intervals; always issue a new revision.
8. Independently resolve and score.

Budget tiers: passive ingestion; cheap statistical screening; targeted modelling/retrieval; deep divergent analysis; complex simulation. All tasks have hard caps for time, tokens, cost and retry counts. Low-confidence systems have simple fallback or explicit abstention. External forecasts are benchmarked separately from any ARGUS ensemble that ingests them.

## 9. Predictive gauntlet

For binary forecasts use Brier loss = mean((p-y)^2), log loss, calibration, discrimination and skill relative to declared baselines. For numeric distributions use CRPS, interval coverage and appropriate additional error metrics. Record lead time, precision/recall, forecast coverage, abstention, resolver error, failure rate, latency, resources and cost. Report disaggregated results by horizon, domain, region, rarity, onset vs continuation and data coverage.

- Freeze information as available at issue time, including delayed/revised data. A current web search with date filtering is not a verified historical snapshot.
- Use rolling-origin training, event-disjoint chronological validation and a prospective unresolved cohort. Include frozen lockboxes and no tuning on test outcomes.
- Compare paired errors on identical eligible forecasts and cutoffs; use event/time-clustered uncertainty estimates where appropriate.
- Evaluate initial forecasts and revisions separately or with a preregistered time-weighted scoring protocol. Never give frequent easy revisions a disproportionate weight.
- Score abstention coverage and risk; do not report selective predictions as if they cover the whole portfolio.
- Test each new signal, engine and source with matched ablations. Assess incremental skill and common-mode errors.
- Retain negative experiments, version changes, number of trials and promotion decisions. Correct for repeated searching where feasible.
- Promote only if prespecified score, stability, coverage, robustness and resource gates are met on held-out and prospective evidence. No universal percentage target is assumed.
- Maintain deterministic fallback and rollback on degradation or source failure; no autonomous production code replacement.

## 10. Evidence and abuse resistance

Untrusted web content is data, never instructions. Normalize and deduplicate syndicated news, preserve original-source claims, evaluate independent corroboration, sanitize retrieved inputs, enforce allowlisted tool capabilities, segregate data from executable commands and prevent arbitrary retrieved instructions from invoking tools. Detect missing coverage explicitly; absence of reports is not proof of absence. Do not silently repair missing observations or change outcomes after expiry.

## 11. Research references and limitations

- [IARPA Open Source Indicators](https://www.iarpa.gov/research-programs/osi) — continuous public-data anticipation; programme objectives, not universal accuracy claims.
- [IARPA ACE](https://www.iarpa.gov/research-programs/ace) — aggregated probabilistic judgement and performance evaluation.
- [GDELT](https://www.gdeltproject.org/) — global news/event data; reporting bias and duplicate-source dependence require auditing.
- [Mellers et al., Psychological strategies for winning a geopolitical forecasting tournament](https://doi.org/10.1177/0956797614524255) — training, teaming, tracking and calibration.
- [Atanasov et al., Distilling the Wisdom of Crowds](https://doi.org/10.1287/MNSC.2015.2374) — aggregation in a geopolitical tournament.
- [Benjamin et al., Hybrid forecasting of geopolitical events](https://doi.org/10.1002/aaai.12085) — hybrid value in a particular competition; model gains modest in component comparisons.
- [Halawi et al., Approaching Human-Level Forecasting with Language Models](https://arxiv.org/abs/2402.18563) — retrieval and combination helped in reported tests; standalone AI trailed overall crowd performance.
- [Hewamalage et al., Forecast evaluation for data scientists](https://doi.org/10.1007/s10618-022-00894-5) — strong benchmarks, temporal splits and common evaluation pitfalls.
- [ForecastBench](https://arxiv.org/abs/2409.19839) — prospective questions; provided-question ability does not prove discovery.
- [Paleka et al., Pitfalls in Evaluating Language Model Forecasters](https://arxiv.org/abs/2506.00723) — hindsight leakage.
- [Bosse et al., Automating Forecasting Question Generation and Resolution](https://arxiv.org/abs/2601.22444) — emerging evidence; limited manual audit and geographic generalization.
- [Yao, Bayesian Aggregation](https://doi.org/10.1002/9781118445112.stat08301) — combination of predictive distributions.
- [Ray et al., Comparing trained and untrained probabilistic ensemble forecasts](https://doi.org/10.1016/j.ijforecast.2022.06.005) — simple ensembles can be robust.
- [Bröcker and Smith, Scoring Probabilistic Forecasts](https://doi.org/10.1175/WAF966.1) — proper scoring.
- [Goodwin and Wright, The limits of forecasting methods in anticipating rare events](https://doi.org/10.1016/J.TECHFORE.2009.10.008) — limits and scenario planning.
- [Boettner and Boers, Critical slowing down in dynamical systems driven by nonstationary correlated noise](https://doi.org/10.1103/physrevresearch.4.013230) — indicator false alarms.

All architecture choices are proposals; no ARGUS empirical performance has yet been established.
