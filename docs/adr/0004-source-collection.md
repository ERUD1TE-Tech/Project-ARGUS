# ADR 0004: Broad source collection

Date: 2026-12-25. Status: accepted (the owner asked for as many sources as possible).

`argus collect` snapshots every due source in `src/argus/sources.json` (195 now) into its
own ledger, separate from the forecast ledger so a source can never disturb a forecast.
Publishers mostly serve only the current version, so these timestamps are the only record of
what was available when.

## Rules
- Free keys are read from `%LOCALAPPDATA%/argus/keys.json` (or `ARGUS_KEYS`), never stored:
  URLs keep a placeholder and echoed keys are blanked. Without a key a source just waits.
- No personal data. Left out on purpose: sanctions lists naming individuals, live
  aircraft positions, user-profile feeds, sites that refuse automated clients (never worked
  around), and FRED, whose terms restrict storage and AI use.
- One request at a time per publisher; daily, or weekly for large slow files.
- Raw bytes only, treated as untrusted data. Nothing is parsed until a question needs it.
- Each entry carries a terms note. Many say "not reviewed": collection is private research
  use, nothing is republished, and each source's terms must be read before its data is
  redistributed or relied on commercially.

## Not yet true
Collected data does not improve any forecast by itself. A source earns a place only through
a registered method that beats the baseline prospectively.
