"""Append-only, hash-chained SQLite ledger and content-addressed snapshot store.

Every record (question, evidence, forecast, resolution, run) is one row. Time rules are
enforced here, at the only write path, against the ledger's own clock. The hash chain is
tamper-evident, not tamper-proof: keep the printed head hash somewhere else and pass it
back to `verify` to detect truncation or a rewritten chain.
"""

import gzip
import hashlib
import json
import sqlite3
import uuid
import zlib
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .contracts import OUTCOMES, ContractError, Forecast, Question, iso, parse_utc, require

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    seq INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON records
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON records
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS no_replace BEFORE INSERT ON records
WHEN EXISTS (SELECT 1 FROM records WHERE seq = NEW.seq OR key = NEW.key)
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
PRAGMA user_version = 1;
"""
GENESIS = "0" * 64
MAX_ISSUE_LAG = timedelta(minutes=5)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _chain_hash(seq, kind, key, created_at, payload, prev_hash) -> str:
    return sha256(canonical([seq, kind, key, created_at, payload, prev_hash]).encode())


class Ledger:
    def __init__(self, data_dir, clock=lambda: datetime.now(UTC)):
        self.dir = Path(data_dir)
        self.snapshots = self.dir / "snapshots"
        self.snapshots.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.db = sqlite3.connect(self.dir / "ledger.db", timeout=30, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        require(self.db.execute("PRAGMA user_version").fetchone()[0] in (0, 1),
                "ledger was written by a newer version")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def now(self) -> datetime:
        return self.clock().replace(microsecond=0)

    @contextmanager
    def lock(self, timeout: float = 120):
        """One job at a time across processes; released by the OS if a job crashes."""
        guard = sqlite3.connect(self.dir / "jobs.lock", timeout=timeout, isolation_level=None)
        try:
            try:
                guard.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError as exc:
                raise ContractError("another job holds the ledger") from exc
            yield
        finally:
            guard.close()

    @contextmanager
    def _write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def _append(self, kind: str, key: str, payload: dict) -> bool:
        """Append once. Returns False for an identical repeat, raises for a conflicting one."""
        body = canonical(payload)
        with self._write():
            row = self.db.execute("SELECT payload FROM records WHERE key=?", (key,)).fetchone()
            if row:
                require(row[0] == body, f"immutable record {key} already exists with other content")
                return False
            last = self.db.execute(
                "SELECT seq, hash, created_at FROM records ORDER BY seq DESC LIMIT 1").fetchone()
            seq, prev = (last[0] + 1, last[1]) if last else (1, GENESIS)
            created = iso(self.now())
            require(not last or created >= last[2], "system clock is behind the ledger")
            self.db.execute(
                "INSERT INTO records VALUES (?,?,?,?,?,?,?)",
                (seq, kind, key, created, body, prev,
                 _chain_hash(seq, kind, key, created, body, prev)))
        return True

    def get(self, key: str) -> dict | None:
        row = self.db.execute("SELECT payload FROM records WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def all(self, kind: str) -> list[dict]:
        rows = self.db.execute("SELECT payload FROM records WHERE kind=? ORDER BY seq", (kind,))
        return [json.loads(r[0]) for r in rows]

    # -- evidence --------------------------------------------------------------

    def add_snapshot(self, raw: bytes, *, source_id: str, url: str, dependency_group: str,
                     content: object, event_time_max: str | None = None,
                     revised_at_max: str | None = None) -> str:
        """Every call also logs the retrieval, so freshness is known for unchanged data."""
        """Store bytes under their hash. `content` identifies duplicates of the same data.

        Availability is the moment this ledger received the bytes: nothing is ever
        claimed to have been known earlier than that.
        """
        evidence_id = sha256(canonical([source_id, url, content]).encode())
        if self.get(f"evidence:{evidence_id}"):
            self._log_retrieval(url, evidence_id, len(raw))
            return evidence_id
        digest = sha256(raw)
        path = self.snapshots / f"{digest}.gz"
        if not path.exists():
            temp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            temp.write_bytes(gzip.compress(raw, mtime=0))
            temp.replace(path)
        now = iso(self.now())
        self._append("evidence", f"evidence:{evidence_id}", {
            "evidence_id": evidence_id, "source_id": source_id, "url": url,
            "dependency_group": dependency_group, "retrieved_at": now, "available_at": now,
            "sha256": digest, "event_time_max": event_time_max,
            "revised_at_max": revised_at_max,
        })
        self._log_retrieval(url, evidence_id, len(raw))
        return evidence_id

    def _log_retrieval(self, url: str, evidence_id: str, size: int) -> None:
        self.add_run(uuid.uuid4().hex, job="fetch", url=url, evidence_id=evidence_id,
                     retrieved_at=iso(self.now()), bytes=size)

    def retrievals(self) -> list[dict]:
        return [r for r in self.all("run") if r["job"] == "fetch"]

    def read_snapshot(self, evidence_id: str) -> bytes:
        record = self.get(f"evidence:{evidence_id}")
        require(record is not None, f"unknown evidence {evidence_id}")
        try:
            raw = gzip.decompress((self.snapshots / f"{record['sha256']}.gz").read_bytes())
        except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
            raise ContractError(f"snapshot {record['sha256']} was altered") from exc
        require(sha256(raw) == record["sha256"], f"snapshot {record['sha256']} was altered")
        return raw

    # -- contracts -------------------------------------------------------------

    def add_question(self, question: Question) -> bool:
        question.validate()
        return self._append("question", f"question:{question.question_id}", asdict(question))

    def add_forecast(self, forecast: Forecast) -> bool:
        forecast.validate()
        question = self.get(f"question:{forecast.question_id}")
        require(question is not None, "forecast for an unregistered question")
        cutoff = parse_utc(forecast.information_cutoff)
        for evidence_id in forecast.evidence_ids:
            evidence = self.get(f"evidence:{evidence_id}")
            require(evidence is not None, f"unknown evidence {evidence_id}")
            require(parse_utc(evidence["available_at"]) <= cutoff,
                    "evidence became available after the information cutoff")
            newest = evidence["event_time_max"]
            require(newest is None or parse_utc(newest) <= cutoff,
                    "evidence contains an event after the information cutoff")
        key = f"forecast:{forecast.forecast_id}"
        if self.get(key) is None:  # a new record may not be backdated or issued late
            age = self.now() - parse_utc(forecast.issue_time)
            require(timedelta(0) <= age <= MAX_ISSUE_LAG, "issue_time is in the future or backdated")
            require(self.now() < parse_utc(question["horizon_start"]),
                    "the forecast window has already started")
        return self._append("forecast", key, asdict(forecast))

    def add_resolution(self, question_id: str, outcome: str, *, observed: int | None,
                       evidence_ids: list, reason: str, baseline: int | None = None) -> bool:
        question = self.get(f"question:{question_id}")
        require(question is not None, "resolution for an unregistered question")
        require(outcome in OUTCOMES, f"outcome must be one of {OUTCOMES}")
        due = parse_utc(question["horizon_end"]) + timedelta(hours=question["settle_hours"])
        require(self.now() >= due, "too early to resolve")
        if outcome == "INDETERMINATE":
            require(self.now() >= parse_utc(question["expiry"]),
                    "indeterminate is only allowed after expiry")
        else:
            require(bool(evidence_ids) and observed is not None, "YES/NO needs evidence")
            for evidence_id in evidence_ids:
                evidence = self.get(f"evidence:{evidence_id}")
                require(evidence is not None, f"unknown evidence {evidence_id}")
                require(any(r["evidence_id"] == evidence_id and parse_utc(r["retrieved_at"]) >= due
                            for r in self.retrievals()), "evidence was not retrieved after settling")
            require(outcome == "YES" or observed >= question["min_plausible"],
                    "count is implausibly low; missing data is not NO")
            # a change question is judged against the week before, a count question its threshold
            limit = question.get("threshold", baseline)
            require(limit is not None, "a change outcome needs the earlier figure")
            require("threshold" in question or baseline >= question["min_plausible"],
                    "the earlier figure is implausibly low")
            require("threshold" in question or observed >= question["min_plausible"],
                    "count is implausibly low; missing data is not NO")
            require((outcome == "YES") == (observed > limit),
                    "outcome contradicts the preregistered rule")
        # ponytail: one resolution per question; model disputes when a resolver needs them.
        record = {"question_id": question_id, "outcome": outcome, "observed": observed,
                  "evidence_ids": evidence_ids, "reason": reason}
        if baseline is not None:
            record["baseline"] = baseline
        return self._append("resolution", f"resolution:{question_id}", record)

    def add_experiment(self, experiment_id: str, spec: dict) -> None:
        """Register what will be tried before trying it, so failures and repeats stay visible."""
        self._append("experiment", f"experiment:{experiment_id}", spec)

    def add_run(self, run_id: str, **details) -> None:
        self._append("run", f"run:{run_id}", {"run_id": run_id, **details})

    # -- audit -----------------------------------------------------------------

    def rows(self):
        return self.db.execute(
            "SELECT seq,kind,key,created_at,payload,prev_hash,hash FROM records ORDER BY seq")

    def verify(self, expected_head: str | None = None, snapshots: bool = True) -> tuple[int, str]:
        """Recompute the chain and every snapshot hash. Returns (record count, head hash)."""
        prev, count, seen_expected = GENESIS, 0, expected_head in (None, GENESIS)
        newest = ""
        for seq, kind, key, created, body, prev_hash, digest in self.rows():
            count += 1
            require(seq == count and prev_hash == prev, f"chain broken at record {count}")
            require(_chain_hash(seq, kind, key, created, body, prev_hash) == digest,
                    f"record {seq} was altered")
            require(created >= newest, f"record {seq} is out of time order")
            newest = created
            if kind == "evidence" and snapshots:
                try:
                    self.read_snapshot(json.loads(body)["evidence_id"])
                except OSError as exc:
                    raise ContractError(f"snapshot missing for record {seq}") from exc
            prev = digest
            seen_expected = seen_expected or digest == expected_head
        require(seen_expected, "expected checkpoint hash is not in the chain")
        return count, prev
