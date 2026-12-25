# 0005: Flu admissions question and pandemic watch

Date: 2026-12-25. Status: accepted. Requested by the owner. Written before any replay of past seasons.

## Question family `flu-us-admissions-rise-weekly-v1`
Will confirmed US influenza hospital admissions in the next Sunday-Saturday week exceed those of
the week before? CDC table `ua7e-t2fy` (public domain). Both weeks are read from one copy taken at
least 14 days after the window closes. A week counts only if at least 50% of hospitals reported
and it has at least 100 admissions; otherwise INDETERMINATE after 45 days, never NO.
Alternative rejected: doctor visits for flu-like illness (28 seasons of history) measures many
illnesses, not flu admissions.

## Methods, fixed in advance
- `base-rate`: share of rises within 14 calendar days of the target, earlier weeks only.
- `persistence`: share of rises given the direction of the latest visible week, at the same lag.
- `claude-judgment`: protocol 1, sees only `brief --about flu` plus general knowledge.
Comparison, scoring and promotion rules are those of ADR 0002.

## Limits
About five usable seasons; reporting lapsed in 2024 (those weeks are excluded). Replay uses
corrected values, and first-release figures are not available to us, so replay flatters every method.

## Pandemic watch (`argus watch`)
Unscored. Three checks on the source lake: WHO outbreak notices this week (listed, never flags
alone), WHO news using emergency-declaration wording, and US flu, COVID or RSV admissions above
every earlier value for that time of year. A check that cannot run is reported, and the result is
then never "quiet". It does not cover wastewater, other countries' admissions or news at large.
No personal data.
