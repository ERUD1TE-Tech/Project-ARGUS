# ADR 0003: Operation and the AI forecaster

Date: 2026-12-25. Status: accepted (the owner asked for Claude to be the AI behind ARGUS).

## Operation
`argus daily <backup-dir>` resolves, forecasts, backs up and appends one line to
`daily.log`. It needs no AI and is meant for an OS scheduler. A backup refuses to overwrite
if the ledger no longer contains the head it recorded last time.

## The AI is one more method
Claude forecasts as `claude-judgment` through `brief` and `submit`. It is scored, matched
and held to the promotion rule like any baseline, and cannot resolve outcomes or edit
records. Its version is `<model id>:protocol-1`; model changes are never pooled.

Protocol 1: the forecaster is shown `brief` (the baselines' own evidence snapshot and their
probabilities) and may use general background knowledge. It does not fetch other sources.
Seeing the baselines means its errors are not independent of theirs.

An LLM has no verifiable knowledge boundary, so these forecasts are prospective only and
are never replayed over the past.

The AI forecast depends on a person's Claude session being open, so weeks can be missed.
Missed weeks show in `score`, and the promotion rule refuses a method that skipped any.
