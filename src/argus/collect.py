"""Snapshot many public sources on a schedule, keeping what was available when.

Raw bytes only: parsing waits until a question needs a source. Most publishers serve only
the current version, so these timestamps are the history that cannot be fetched later.
Retrieved content is data and is never executed or followed.
"""

import hashlib
import json
import os
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

from . import usgs
from .contracts import iso, parse_utc

REGISTRY = Path(__file__).with_name("sources.json")
KEY_FILE = Path(os.environ.get("ARGUS_KEYS") or
                Path(os.environ.get("LOCALAPPDATA", Path.home())) / "argus" / "keys.json")


def load_keys() -> dict:
    """Free API keys live outside the repository and the ledger. No file, no keyed sources."""
    try:
        return json.loads(KEY_FILE.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}


def expand(url: str, now) -> str:
    """Fill the date placeholders some publishers need."""
    ago = lambda days: now - timedelta(days=days)
    values = {
        "TODAY": f"{now:%Y-%m-%d}", "D2": f"{ago(2):%Y%m%d}", "D2_SLASH": f"{ago(2):%Y/%m/%d}",
        "D7": f"{ago(7):%Y-%m-%d}", "D30": f"{ago(30):%Y-%m-%d}", "YEAR": f"{now.year}",
        "NEXT_YEAR": f"{now.year + 1}", "MONTH": f"{now:%B}",
        "EPOCH": f"{int(now.timestamp())}", "EPOCH_7": f"{int(ago(7).timestamp())}",
    }
    for key, value in values.items():
        url = url.replace("{" + key + "}", value)
    return url


def status(ledger, sources: list) -> dict:
    """Per source: when it last worked and how many times it failed since."""
    state = {s["id"]: {"last_ok": None, "failures_since": 0, "snapshots": set()} for s in sources}
    for run in ledger.all("run"):
        entry = state.get(run.get("source_id"))
        if entry is None:
            continue
        if run["status"] == "ok":
            entry.update(last_ok=run["at"], failures_since=0)
            entry["snapshots"].add(run["evidence_id"])
        else:
            entry["failures_since"] += 1
            entry["last_error"] = run["reason"]
    for entry in state.values():
        entry["snapshots"] = len(entry["snapshots"])
    return state


def collect(ledger, fetcher=usgs.fetch, sources: list | None = None, pause: float = 1.0,
            keys: dict | None = None) -> dict:
    """Fetch every due source. One publisher is asked one thing at a time."""
    sources = json.loads(REGISTRY.read_text(encoding="utf-8")) if sources is None else sources
    keys = load_keys() if keys is None else keys
    waiting = sorted({s["key"] for s in sources if s.get("key") and not keys.get(s["key"])})
    usable = [s for s in sources if not s.get("key") or keys.get(s["key"])]
    state, now = status(ledger, sources), ledger.now()
    due = [s for s in usable
           if not state[s["id"]]["last_ok"]
           or now - parse_utc(state[s["id"]]["last_ok"]) >= timedelta(days=s["every_days"], hours=-2)]
    hosts = {}
    for source in due:
        hosts.setdefault(urllib.parse.urlsplit(source["url"]).netloc, []).append(source)

    def one_host(group):
        results = []
        for i, source in enumerate(group):
            if i:
                time.sleep(pause)
            url = expand(source["url"], now)
            key = keys.get(source.get("key"), "")
            try:
                extra = {"headers": {source["header"]: key}} if "header" in source else {}
                raw = fetcher(url.replace("{KEY}", key), attempts=2, **extra)
                if key:  # some services echo the request back
                    raw = raw.replace(key.encode(), b"***")
                results.append((source, url, raw, None))  # url keeps the {KEY} placeholder
            except (usgs.SourceError, ValueError) as exc:
                error = str(exc).replace(key, "***") if key else str(exc)
                results.append((source, url, None, error))
        return results

    stored, failed = 0, {}
    with ThreadPoolExecutor(10) as pool:
        for results in pool.map(one_host, hosts.values()):
            for source, url, raw, error in results:  # written from this thread only
                run = {"job": "collect", "source_id": source["id"], "at": iso(ledger.now())}
                if raw:
                    evidence_id = ledger.add_snapshot(
                        raw, source_id=source["id"], url=url,
                        dependency_group=urllib.parse.urlsplit(url).netloc,
                        content=hashlib.sha256(raw).hexdigest())
                    run.update(status="ok", evidence_id=evidence_id)
                    stored += 1
                else:
                    failed[source["id"]] = error or "empty response"
                    run.update(status="failed", reason=failed[source["id"]])
                ledger.add_run(uuid.uuid4().hex, **run)
    return {"registered": len(sources), "due": len(due), "stored": stored, "failed": failed,
            "waiting_for_keys": waiting}
