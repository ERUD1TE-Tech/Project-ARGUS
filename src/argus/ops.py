"""Running ARGUS: backups, the daily job, and the door for an AI forecaster."""

import gzip
import json
import shutil
import sqlite3
import uuid
from pathlib import Path

from . import flu, forecast, ml
from .contracts import ContractError, Forecast, iso, require
from .ledger import Ledger, sha256
from .resolve import resolve

AI_METHOD = "claude-judgment"
AI_PROTOCOL = "protocol-1"  # bump when what the forecaster is shown or told changes (ADR 0003)


FAMILIES = {"quake": forecast.FAMILY, "flu": flu.FAMILY}


def brief(ledger, about: str = "quake") -> dict:
    """What a judgmental forecaster is shown: ledger evidence only, the same the baselines used."""
    shown = _brief(ledger, about)
    shown["forecasts"].pop(ml.METHOD, None)  # protocol-1 shows the baselines only
    return shown


def _brief(ledger, about: str) -> dict:
    if about == "flu":
        try:
            return flu.brief(ledger)
        except ValueError as exc:
            raise ContractError(str(exc)) from exc
    start = forecast.monday(ledger.now()) + forecast.WEEK
    question = forecast.question_for(start)
    mine = [f for f in ledger.all("forecast") if f["question_id"] == question.question_id]
    base = [f for f in mine if f["method_id"] == "base-rate"]
    require(bool(base), "no baseline forecast for next week yet; run `issue` first")
    evidence = ledger.get(f"evidence:{base[-1]['evidence_ids'][0]}")
    end = forecast.monday(forecast.parse_utc(evidence["available_at"]))
    events = forecast.usgs.parse(
        ledger.read_snapshot(evidence["evidence_id"]),
        end - forecast.HISTORY_WEEKS * forecast.WEEK, end, forecast.MIN_MAGNITUDE)
    counts = forecast.weekly_counts(events, end, forecast.HISTORY_WEEKS)
    return {
        "question": question.target_definition,
        "question_id": question.question_id,
        "closes": question.horizon_start,
        "weekly_counts_to": iso(end),
        "last_26_weekly_counts": counts[-26:],
        "share_above_threshold": {
            str(weeks): round(sum(c > question.threshold for c in counts[-weeks:]) / weeks, 3)
            for weeks in (26, 52, 260)},
        "forecasts": {f["method_id"]: round(f["probabilities"]["YES"], 3) for f in mine},
        "evidence_id": evidence["evidence_id"],
    }


def submit(ledger, probability: float, model: str, rationale: str, about: str = "quake") -> dict:
    """Record the AI's own forecast for next week, under the same gates as the baselines."""
    require(bool(model.strip()) and bool(rationale.strip()), "model and rationale are required")
    shown = brief(ledger, about)
    question_id = shown["question_id"]
    version = f"{model}:{AI_PROTOCOL}"
    prior = [f for f in ledger.all("forecast")
             if f["question_id"] == question_id and f["method_id"] == AI_METHOD]
    ledger.add_experiment(f"method:{AI_METHOD}:{version}", {
        "type": "method", "method_id": AI_METHOD, "model_version": version,
        "config": {"protocol": AI_PROTOCOL}})
    base = [f for f in ledger.all("forecast")
            if f["question_id"] == question_id and f["method_id"] == "base-rate"][-1]
    now = iso(ledger.now())
    ledger.add_forecast(Forecast(
        forecast_id=uuid.uuid4().hex,
        question_id=question_id,
        issue_time=now,
        information_cutoff=now,
        method_id=AI_METHOD,
        probabilities={"YES": probability, "NO": 1 - probability},
        evidence_ids=base["evidence_ids"],
        dependency_groups=base["dependency_groups"],
        base_rate=base["base_rate"],
        uncertainty={"kind": "judgmental"},
        rationale=rationale.strip(),
        assumptions=["an LLM's background knowledge has no verifiable cutoff: prospective only"],
        model_version=version,
        run_id=uuid.uuid4().hex,
        supersedes=prior[-1]["forecast_id"] if prior else None,
    ))
    return {"question_id": question_id, "method": AI_METHOD, "probability_yes": probability,
            "revision": bool(prior)}


def backup(ledger, destination, full: bool = True) -> dict:
    """Copy ledger and snapshots. Refuses if the ledger lost what an earlier backup saw.

    With full=False only newly copied snapshots are re-hashed, for large stores.
    """
    target = Path(destination)
    (target / "snapshots").mkdir(parents=True, exist_ok=True)
    head_file = target / "head.txt"
    previous = head_file.read_text().strip() if head_file.is_file() else None
    count, head = ledger.verify(previous, snapshots=full)  # old head = external checkpoint
    for path in ledger.snapshots.glob("*.gz"):
        if not (target / "snapshots" / path.name).is_file():
            shutil.copy2(path, target / "snapshots" / path.name)
            copied = gzip.decompress((target / "snapshots" / path.name).read_bytes())
            require(sha256(copied) == path.name[:-3], f"snapshot {path.name} did not copy intact")
    copy = sqlite3.connect(target / "ledger.db")
    try:
        ledger.db.backup(copy)
    finally:
        copy.close()
    restored = Ledger(target)  # a backup that cannot be verified is not a backup
    try:
        require(restored.verify(head, snapshots=full) == (count, head),
                "backup does not match the ledger")
    finally:
        restored.close()
    head_file.write_text(head)
    return {"records": count, "head": head, "to": str(target)}


def daily(ledger, destination, fetcher=forecast.usgs.fetch, flu_fetcher=None) -> dict:
    """Resolve, forecast, back up, and leave one line in daily.log whatever happens."""
    result = {"at": iso(ledger.now()), "ok": False}
    try:
        with ledger.lock():
            result["resolved"] = resolve(ledger, fetcher)
            result["issued"] = forecast.issue(ledger, fetcher)
            flu_fetcher = flu_fetcher or fetcher
            result["flu_resolved"] = flu.resolve(ledger, flu_fetcher)
            result["flu_issued"] = flu.issue(ledger, flu_fetcher)
            result["ml"] = [ml.issue(ledger, result[k]["question_id"])
                            for k in ("issued", "flu_issued")]
            result["backup"] = backup(ledger, destination)
        result["ok"] = (result["issued"]["status"] == result["flu_issued"]["status"] == "ok"
                        and not any(r["outcome"] == "pending" for r in result["resolved"])
                        and not any(r["status"] == "failed" for r in result["ml"]))
    except (ContractError, OSError, sqlite3.Error) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    with open(ledger.dir / "daily.log", "a", encoding="utf-8") as log:
        log.write(json.dumps(result) + "\n")
    return result
