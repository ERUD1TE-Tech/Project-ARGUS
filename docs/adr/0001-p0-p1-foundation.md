# ADR 0001: P0/P1 foundation

Date: 2026-12-25. Status: accepted for P1; the question family is open to the owner's change
before the first resolution is relied on.

## Environment assumptions
Python 3.12+, standard library only (so there is nothing to lock), one machine, one
scheduled writer, outbound HTTPS to the source. Developed on Windows; CI runs on Linux.

## Storage
SQLite (WAL) holds one append-only `records` table: questions, evidence, forecasts,
resolutions and runs. Triggers reject UPDATE and DELETE, rows are hash-chained, raw
responses are stored gzip-compressed under the SHA-256 of their uncompressed bytes.
This is tamper-evident only: keep the head hash from `verify-ledger` somewhere else and
pass it back with `--expect`. `PRAGMA user_version` is 1; there are no migrations yet.

## Source and terms
USGS ComCat FDSN event service (`earthquake.usgs.gov/fdsnws/event/1`). US Geological
Survey data is in the US public domain; credit "U.S. Geological Survey". No key. The
service caps a query at 20,000 events; we send at most one query per job per question and
reuse a snapshot for six hours. Re-check the usage policy before raising request volume.

## First portfolio
`quake-m50-global-weekly-v2`: will the global count of M>=5.0 earthquakes in the next
Monday-to-Monday UTC week exceed 32? 32 is the median of the 311 weekly counts from
2021-01-04 to 2026-12-21 (mean 36.4, variance 534), fixed before the first forecast.

Why: objective, resolves every week, no licence or key, and includes quiet weeks.

Limits, stated plainly:
- ComCat serves the current catalogue, not past versions. Vintages exist only from the
  snapshots this ledger takes, so history fetched today cannot be replayed as if it had
  been available earlier. An "official dataset with revision history" was preferred by
  the bootstrap; this one does not have it.
- Weekly counts are dominated by base rate and aftershock bursts. Expect little or no
  skill over `base-rate`. The point of P1 is a correct pipeline, not a good forecast.

## Methods
`base-rate` (260 weeks, Laplace), `persistence` (state of the last complete week, at the
actual lag), `negbin-52w` (negative binomial by moments). All are recorded; none is
promoted and nothing is pooled.

## Time rules
Evidence is available when the ledger receives it. A forecast may cite only evidence whose
availability and newest event time are at or before its cutoff, and must be recorded
before its window starts. Resolution waits 72 hours after the window. A catalogue that
cannot be fetched, is partial, or holds fewer than 10 events is never NO: it stays pending,
then INDETERMINATE after 30 days once failures span at least a day. The floor of 10 is set
under the quietest week of 2021-2026 (16). From `v2`, NO also needs no gap over 96 hours
without an event (the longest seen 2011-2026 was 66). Neither proves completeness: a
catalogue thinned evenly across the week, holding 10-32 events, would still resolve NO.
The one `v1` question issued before this rule resolves under `v1` and is scored apart.

A forecast must be recorded within five minutes of its issue time, the clock may not run
behind the ledger, and one job runs at a time (`jobs.lock`). The system clock is trusted.

## Acceptance criteria
P0: no record can be overwritten; post-cutoff evidence and late or backdated forecasts are
rejected; alteration of rows or snapshots is detected; fixtures reproduce identical
results. P1: an offline test runs ingestion through resolution for YES, NO and
INDETERMINATE; a live run yields a traceable unresolved forecast.

## Live smoke run, 2026-12-25
`run-once` against the real service registered `quake-m50-global-weekly-v1:2026-12-28` and
issued three unresolved forecasts of YES: base-rate 0.458, persistence 0.376, negbin-52w
0.632. A second run added none. It resolves no earlier than 2027-01-07. This shows the
pipeline runs; it says nothing about skill.

## Not done
Schema migrations (only version 1 exists), request rate limiting beyond bounded retries,
`ingest` as a separate command (`issue` ingests), disputes and resolution corrections,
forecast config hashes, CPU/RAM accounting,
container packaging, scheduling, backup/restore.
