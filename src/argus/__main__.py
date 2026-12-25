"""Command line: python -m argus <command>. There is intentionally no --now option."""

import argparse
import json
import os
import sys
from datetime import timedelta
from pathlib import Path

from .collect import REGISTRY, collect, status
from . import flu
from .contracts import ContractError, parse_utc
from .forecast import issue
from .ledger import Ledger
from .ops import FAMILIES, backup, brief, daily, submit
from .replay import replay
from .resolve import resolve
from .score import score
from .usgs import SourceError
from .watch import watch


def health(ledger) -> dict:
    count, head = ledger.verify()
    fetches = ledger.retrievals()
    resolved = {r["question_id"] for r in ledger.all("resolution")}
    now = ledger.now()
    overdue = [q["question_id"] for q in ledger.all("question")
               if q["question_id"] not in resolved
               and now >= parse_utc(q["horizon_end"]) + timedelta(hours=q["settle_hours"] + 24)]
    age = (now - parse_utc(fetches[-1]["retrieved_at"])) if fetches else None
    return {"ok": not overdue, "records": count, "head": head, "overdue": overdue,
            "last_evidence_age_hours": None if age is None else round(age.total_seconds() / 3600, 1)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="argus")
    parser.add_argument("--data", default=os.environ.get("ARGUS_DATA", "data"))
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "issue", "resolve", "run-once", "replay", "health", "export", "sources", "watch",
                 "flu-replay"):
        sub.add_parser(name)
    for name in ("brief", "score"):
        sub.choices.pop(name, None)
        sub.add_parser(name).add_argument("--about", choices=FAMILIES, default="quake")
    for name in ("backup", "daily"):
        sub.add_parser(name).add_argument("to", help="backup directory")
    sub.add_parser("collect", help="snapshot every due source").add_argument("--backup")
    ai = sub.add_parser("submit", help="record an AI forecast for next week")
    ai.add_argument("probability", type=float)
    ai.add_argument("--about", choices=FAMILIES, default="quake")
    ai.add_argument("--model", required=True)
    ai.add_argument("--rationale", required=True)
    sub.add_parser("verify-ledger").add_argument("--expect", help="earlier head hash")
    args = parser.parse_args(argv)

    if args.command not in ("init", "issue", "run-once", "replay", "flu-replay", "daily", "collect") and not (
            Path(args.data) / "ledger.db").is_file():
        print(f"error: no ledger in {args.data}", file=sys.stderr)
        return 2
    ledger = Ledger(args.data)
    code = 0
    try:
        if args.command == "init":
            result = {"data": str(ledger.dir.resolve())}
        elif args.command == "issue":
            with ledger.lock():
                result = {"quake": issue(ledger), "flu": flu.issue(ledger)}
            code = int(any(r["status"] != "ok" for r in result.values()))
        elif args.command == "resolve":
            with ledger.lock():
                result = resolve(ledger) + flu.resolve(ledger)
            code = int(any(r["outcome"] == "pending" for r in result))
        elif args.command == "run-once":
            with ledger.lock():
                result = {"resolved": resolve(ledger), "issued": issue(ledger)}
            code = int(result["issued"]["status"] != "ok"
                       or any(r["outcome"] == "pending" for r in result["resolved"]))
        elif args.command == "replay":
            with ledger.lock():
                result = replay(ledger)
            code = 0 if result["status"] == "ok" else 1
        elif args.command == "collect":
            with ledger.lock():
                result = collect(ledger)
                if args.backup:
                    result["backup"] = backup(ledger, args.backup, full=False)
            code = int(result["stored"] == 0 and result["due"] > 0)
        elif args.command == "sources":
            result = status(ledger, json.loads(REGISTRY.read_text(encoding="utf-8")))
        elif args.command == "brief":
            result = brief(ledger, args.about)
        elif args.command == "submit":
            with ledger.lock():
                result = submit(ledger, args.probability, args.model, args.rationale, args.about)
        elif args.command == "backup":
            with ledger.lock():
                result = backup(ledger, args.to)
        elif args.command == "daily":
            result = daily(ledger, args.to)
            code = 0 if result["ok"] else 1
        elif args.command == "score":
            result = score(ledger, FAMILIES[args.about])
        elif args.command == "watch":
            result = watch(ledger)
        elif args.command == "flu-replay":
            with ledger.lock():
                result = flu.replay(ledger)
        elif args.command == "health":
            result = health(ledger)
            code = 0 if result["ok"] else 1
        elif args.command == "verify-ledger":
            count, head = ledger.verify(args.expect)
            result = {"ok": True, "records": count, "head": head}
        else:  # export: one JSON record per line
            ledger.verify()
            names = ("seq", "kind", "key", "created_at", "payload", "prev_hash", "hash")
            for row in ledger.rows():
                print(json.dumps(dict(zip(names, row))))
            return 0
        print(json.dumps(result, indent=2))
        return code
    except (ContractError, SourceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        ledger.close()


if __name__ == "__main__":
    sys.exit(main())
