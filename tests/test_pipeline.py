"""Offline: a deterministic synthetic catalogue and a controllable clock. No network."""

import http.client
import json
import math
import sqlite3
import tempfile
import unittest
import urllib.parse
from unittest import mock
from dataclasses import replace
from datetime import date, UTC, datetime, timedelta

from argus import collect, forecast, metrics, ml, ops, replay, resolve, score, usgs, flu, watch
from argus.contracts import ContractError, Forecast, iso, parse_utc, validate_probabilities
from argus.ledger import Ledger

NOW = datetime(2026, 3, 4, 12, tzinfo=UTC)  # a Wednesday
TARGET = datetime(2026, 3, 9, tzinfo=UTC)


def catalogue(url, per_week=lambda week: 20 + (week % 5) * 7):
    """GeoJSON for the queried window: per_week(n) events in the n-th week since 1970-01-05."""
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    start, end = parse_utc(query["starttime"]), parse_utc(query["endtime"])
    features, moment = [], forecast.monday(start)
    while moment < end:
        week = (moment - datetime(1970, 1, 5, tzinfo=UTC)).days // 7
        for i in range(per_week(week)):
            when = moment + timedelta(hours=i * 5 % 168)  # spread over the week
            features.append({"id": f"{week}-{i}", "properties": {
                "type": "earthquake", "status": "reviewed", "mag": 5.5,
                "updated": int(when.timestamp() * 1000),
                "time": int(when.timestamp() * 1000)}})
        moment += forecast.WEEK
    return json.dumps({"metadata": {"count": len(features)}, "features": features}).encode()


def thin_start(url):
    """Twelve events in the first twelve hours of each week, then silence."""
    return catalogue(url, lambda w: 12)


def down(url):
    raise usgs.SourceError("source unavailable")


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path, self.now = temp.name, NOW
        self.ledger = self.open()

    def open(self):
        ledger = Ledger(self.path, clock=lambda: self.now)
        self.addCleanup(ledger.close)
        return ledger

    def issued(self):
        forecast.issue(self.ledger, catalogue)
        return self.ledger.all("forecast")[0]


class Contracts(Base):
    def test_invalid_probabilities_and_categories(self):
        for bad in ({"YES": 1.2, "NO": -0.2}, {"YES": math.nan, "NO": 0.5},
                    {"YES": True, "NO": False}, {"YES": 0.6, "NO": 0.6},
                    {"YES": 0.5}, {"YES": 0.5, "NO": 0.4, "MAYBE": 0.1}):
            with self.subTest(bad=bad), self.assertRaises(ContractError):
                validate_probabilities(bad, ("YES", "NO"))

    def test_ambiguous_contract_rejected(self):
        good = forecast.question_for(TARGET)
        for change in ({"resolution_rule": "  "}, {"horizon_end": good.horizon_start},
                       {"expiry": good.horizon_end}, {"threshold": 1.5}):
            with self.subTest(change=change), self.assertRaises(ContractError):
                self.ledger.add_question(replace(good, **change))

    def test_no_future_evidence(self):
        record = self.issued()
        self.now = NOW + timedelta(hours=1)
        late = self.ledger.add_snapshot(b"later", source_id="s", url="u",
                                        dependency_group="s", content="later")
        data = {**record, "forecast_id": "x", "evidence_ids": [late]}
        with self.assertRaisesRegex(ContractError, "after the information cutoff"):
            self.ledger.add_forecast(Forecast(**data))

    def test_evidence_records_event_and_revision_time(self):
        record = self.issued()
        evidence = self.ledger.get(f"evidence:{record['evidence_ids'][0]}")
        self.assertLess(evidence["event_time_max"], record["information_cutoff"])
        newer = self.ledger.add_snapshot(b"n", source_id="s", url="u", dependency_group="s",
                                         content="n", event_time_max=iso(NOW + timedelta(days=1)))
        with self.assertRaisesRegex(ContractError, "event after the information cutoff"):
            self.ledger.add_forecast(Forecast(**{**record, "forecast_id": "y",
                                                 "evidence_ids": [newer]}))

    def test_no_late_or_backdated_forecast(self):
        record = self.issued()
        self.now = TARGET + timedelta(minutes=1)
        with self.assertRaisesRegex(ContractError, "already started"):
            self.ledger.add_forecast(Forecast(**{**record, "forecast_id": "late",
                                                 "issue_time": iso(self.now)}))

    def test_no_overwrite(self):
        record = self.issued()
        changed = {**record, "probabilities": {"YES": 0.01, "NO": 0.99}}
        with self.assertRaisesRegex(ContractError, "immutable"):
            self.ledger.add_forecast(Forecast(**changed))
        self.assertFalse(self.ledger.add_forecast(Forecast(**record)))
        for sql in ("UPDATE records SET payload='{}'", "DELETE FROM records",
                    "INSERT OR REPLACE INTO records SELECT seq,kind,key,created_at,'{}',"
                    "prev_hash,hash FROM records"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.ledger.db.execute(sql)

    def test_tampering_is_detected(self):
        self.issued()
        _, head = self.ledger.verify()
        snapshot = next(self.ledger.snapshots.iterdir())
        original = snapshot.read_bytes()
        snapshot.write_bytes(original[:-4])
        with self.assertRaisesRegex(ContractError, "altered"):
            self.ledger.verify()
        snapshot.write_bytes(original)
        db = self.ledger.db
        db.executescript("DROP TRIGGER no_delete; DROP TRIGGER no_update; DROP TRIGGER no_replace;")
        db.execute("DELETE FROM records WHERE seq=(SELECT max(seq) FROM records)")
        self.ledger.verify()  # a chopped tail is self-consistent...
        with self.assertRaisesRegex(ContractError, "checkpoint"):
            self.ledger.verify(head)  # ...only an external checkpoint catches it
        db.execute("UPDATE records SET payload='{}' WHERE seq=1")
        with self.assertRaisesRegex(ContractError, "record 1 was altered"):
            self.ledger.verify()


class Pipeline(Base):
    def test_issue_is_reproducible_idempotent_and_survives_restart(self):
        first = forecast.issue(self.ledger, catalogue)
        self.assertEqual(first["issued"], ["base-rate", "persistence", "negbin-52w"])
        self.ledger.close()
        self.ledger = self.open()
        again = forecast.issue(self.ledger, down)  # served from the cached snapshot
        self.assertEqual(again["issued"], [])
        self.assertEqual(again["probability_yes"], first["probability_yes"])
        self.assertEqual(len(self.ledger.all("forecast")), 3)
        self.assertEqual(len(self.ledger.all("evidence")), 1)

    def test_duplicate_ingestion_and_revision(self):
        forecast.issue(self.ledger, catalogue)
        self.now = NOW + timedelta(hours=7)  # cache expired, identical data refetched
        forecast.issue(self.ledger, catalogue)
        self.assertEqual(len(self.ledger.all("evidence")), 1)
        self.now = NOW + timedelta(hours=14)
        forecast.issue(self.ledger, lambda url: catalogue(url, lambda w: 40 if w % 2 else 10))
        revisions = [f for f in self.ledger.all("forecast") if f["supersedes"]]
        self.assertTrue(revisions)
        self.assertEqual(len(self.ledger.all("evidence")), 2)

    def test_abstains_when_source_is_missing_or_incomplete(self):
        for fetcher in (down, lambda url: catalogue(url, lambda w: 1), lambda url: b"<html>"):
            self.assertEqual(forecast.issue(self.ledger, fetcher)["status"], "abstained")
        self.assertEqual(self.ledger.all("forecast"), [])
        self.assertEqual(score.score(self.ledger)["abstained"], 1)

    def run_to_resolution(self, events_in_window):
        forecast.issue(self.ledger, catalogue)
        self.now = TARGET + timedelta(days=11)
        self.assertEqual(resolve.resolve(self.ledger, down)[0]["outcome"], "pending")
        return resolve.resolve(self.ledger, lambda url: catalogue(url, lambda w: events_in_window))

    def test_positive(self):
        self.assertEqual(self.run_to_resolution(forecast.THRESHOLD + 1)[0]["outcome"], "YES")
        report = score.score(self.ledger)
        p = self.ledger.all("forecast")[0]["probabilities"]["YES"]
        self.assertAlmostEqual(report["initial"]["methods"]["base-rate"]["brier"], (p - 1) ** 2)
        self.assertTrue(report["initial"]["insufficient_sample"])
        self.assertEqual(resolve.resolve(self.ledger, down), [])  # resolved once

    def test_negative(self):
        self.assertEqual(self.run_to_resolution(forecast.THRESHOLD)[0]["outcome"], "NO")

    def test_missing_is_indeterminate_not_no(self):
        self.assertEqual(self.run_to_resolution(0)[0]["outcome"], "pending")
        self.now = TARGET + timedelta(days=40)
        self.assertEqual(resolve.resolve(self.ledger, down)[0]["outcome"], "INDETERMINATE")
        report = score.score(self.ledger)
        self.assertEqual((report["indeterminate"], report["resolved_yes_no"]), (1, 0))

    def test_not_resolved_before_the_settle_delay(self):
        forecast.issue(self.ledger, catalogue)
        self.now = TARGET + timedelta(days=8)
        self.assertEqual(resolve.resolve(self.ledger, catalogue), [])

    def test_thin_catalogue_is_not_no(self):
        self.assertEqual(self.run_to_resolution(1)[0]["outcome"], "pending")
        almost = lambda url: catalogue(url, lambda w: forecast.MIN_PLAUSIBLE - 1)
        self.assertEqual(resolve.resolve(self.ledger, almost)[0]["outcome"], "pending")
        self.assertEqual(self.ledger.all("resolution"), [])
        with self.assertRaisesRegex(ContractError, "unknown evidence"):
            self.ledger.add_resolution(forecast.question_for(TARGET).question_id, "NO",
                                       observed=20, evidence_ids=["nope"], reason="x")

    def test_long_quiet_gap_is_not_no(self):
        forecast.issue(self.ledger, catalogue)
        self.now = TARGET + timedelta(days=11)
        result = resolve.resolve(self.ledger, thin_start)[0]
        self.assertEqual(result["outcome"], "pending")
        self.assertIn("gap", result["reason"])

    def test_one_failure_long_after_expiry_stays_pending(self):
        forecast.issue(self.ledger, catalogue)
        self.now = TARGET + timedelta(days=60)
        self.assertEqual(resolve.resolve(self.ledger, down)[0]["outcome"], "pending")

    def test_backdated_and_rolled_back_clock_rejected(self):
        record = self.issued()
        self.now = NOW + timedelta(days=2)
        with self.assertRaisesRegex(ContractError, "backdated"):
            self.ledger.add_forecast(Forecast(**{**record, "forecast_id": "old"}))
        self.now = NOW - timedelta(days=1)
        with self.assertRaisesRegex(ContractError, "clock"):
            self.ledger.add_run("r", job="x")

    def test_window_opening_mid_fetch_abstains(self):
        self.now = TARGET - timedelta(seconds=30)

        def slow(url):
            self.now = TARGET + timedelta(seconds=30)
            return catalogue(url)

        self.assertEqual(forecast.issue(self.ledger, slow)["status"], "abstained")

    def test_second_job_is_locked_out(self):
        other = self.open()
        with self.ledger.lock(), self.assertRaisesRegex(ContractError, "another job"):
            with other.lock(timeout=0):
                pass

    def test_two_fresh_ledgers_reproduce_the_same_probabilities(self):
        first = forecast.issue(self.ledger, catalogue)
        with tempfile.TemporaryDirectory() as path:
            other = Ledger(path, clock=lambda: self.now)
            self.assertEqual(forecast.issue(other, catalogue)["probability_yes"],
                             first["probability_yes"])
            other.close()

    def test_skipped_weeks_are_reported(self):
        forecast.issue(self.ledger, catalogue)
        self.now = NOW + timedelta(weeks=3)
        forecast.issue(self.ledger, catalogue)
        self.assertEqual(score.score(self.ledger)["weeks_never_registered"], 2)
        self.now = NOW + timedelta(weeks=13)  # the scheduler stopped
        self.assertEqual(score.score(self.ledger)["weeks_never_registered"], 11)


class Replay(Base):
    def test_no_future_weeks_reach_a_forecast(self):
        counts = [20 + (i * 7) % 31 for i in range(80)]
        before = dict(replay.walk(counts, 32, 60))
        target = 70
        tampered = counts[:target - 1] + [999] * (len(counts) - target + 1)
        self.assertEqual(dict(replay.walk(tampered, 32, 60))[target], before[target])
        self.assertEqual(min(before), 61)

    def test_replay_is_registered_labelled_and_leaves_the_cohort_alone(self):
        report = replay.replay(self.ledger, catalogue)
        self.assertEqual(report["status"], "ok")
        sizes = [r["matched_n"] for r in report["results"].values()]
        self.assertEqual(sum(sizes), 3 * 260 - 261)
        self.assertEqual(set(report["promotion"].values()),
                         {"retrospective evidence cannot promote a method"})
        self.assertEqual(self.ledger.all("forecast"), [])
        self.assertEqual(score.score(self.ledger)["initial"]["matched_n"], 0)

    def test_failed_experiments_stay_on_record(self):
        self.assertEqual(replay.replay(self.ledger, down)["status"], "failed")
        replay.replay(self.ledger, down)
        operations = score.score(self.ledger)["operations"]
        self.assertEqual(operations["experiments_attempted"], 2)
        self.assertEqual(operations["runs"], {"replay:failed": 2})


class Metrics(unittest.TestCase):
    def test_identical_cases_only(self):
        table = {"base-rate": {"a": 0.5, "b": 0.5}, "other": {"a": 0.9}}
        summary = metrics.summarise(table, {"a": 1, "b": 0})
        self.assertEqual(summary["matched_n"], 1)
        self.assertAlmostEqual(summary["methods"]["other"]["brier"], 0.01)
        self.assertAlmostEqual(summary["methods"]["other"]["brier_minus_base_rate"], -0.24)
        self.assertNotIn("interval_95", summary["methods"]["other"])

    def test_calibration_bins_carry_counts(self):
        bins = metrics.calibration_bins([(0.11, 0), (0.19, 1), (1.0, 1)])
        self.assertEqual([(b["from"], b["n"], b["observed"]) for b in bins],
                         [(0.1, 2, 0.5), (0.9, 1, 1.0)])

    def table(self, n=120):
        cases = [f"{i:03}" for i in range(n)]
        outcomes = {c: i % 2 for i, c in enumerate(cases)}
        return cases, outcomes, {"base-rate": {c: 0.5 for c in cases},
                                 "good": {c: 0.1 + 0.8 * outcomes[c] for c in cases}}

    def may(self, table, outcomes, method="good", prospective=True):
        return metrics.promotion(table, outcomes, method, prospective=prospective)

    def test_promotion_needs_enough_prospective_evidence(self):
        cases, outcomes, table = self.table()
        interval = metrics.summarise(table, outcomes)["methods"]["good"]["interval_95"]
        self.assertAlmostEqual(interval[0], -0.24)
        self.assertAlmostEqual(interval[1], -0.24)
        self.assertTrue(self.may(table, outcomes)[0])
        self.assertFalse(self.may(table, outcomes, prospective=False)[0])
        self.assertFalse(self.may(table, outcomes, "base-rate")[0])
        _, short_outcomes, short = self.table(103)
        self.assertIn("103 of 104", self.may(short, short_outcomes)[1])

    def test_cannot_win_by_choosing_weeks(self):
        cases, outcomes, table = self.table(240)
        table["picky"] = {c: 0.0 for c in cases if not outcomes[c]}
        self.assertIn("skipped", self.may(table, outcomes, "picky")[1])
        self.assertTrue(self.may(table, outcomes)[0])  # and cannot block others

    def test_edge_weeks_are_not_underweighted(self):
        values = [1.0] * 4 + [-0.1] * 26  # worse on average, all of it in the first weeks
        low, high = metrics.block_interval(values)
        self.assertGreater(high, 0)

    def test_later_cases_cannot_reopen_the_decision(self):
        cases, outcomes, table = self.table(300)
        for c in cases[:104]:
            table["good"][c] = 0.5
        self.assertFalse(self.may(table, outcomes)[0])


class Operations(Base):
    def test_ai_forecast_is_recorded_and_scored_like_any_method(self):
        with self.assertRaisesRegex(ContractError, "run `issue` first"):
            ops.submit(self.ledger, 0.5, "m", "r")
        forecast.issue(self.ledger, catalogue)
        self.assertEqual(len(ops.brief(self.ledger)["last_26_weekly_counts"]), 26)
        self.assertFalse(ops.submit(self.ledger, 0.6, "claude-x", "because")["revision"])
        self.assertTrue(ops.submit(self.ledger, 0.7, "claude-x", "revised")["revision"])
        with self.assertRaises(ContractError):
            ops.submit(self.ledger, 1.5, "claude-x", "bad")
        with self.assertRaises(ContractError):
            ops.submit(self.ledger, 0.5, "claude-x", "  ")
        report = score.score(self.ledger)
        self.assertEqual(report["questions_not_forecast"]["claude-judgment"], 0)

    def test_ai_cannot_forecast_a_window_that_has_opened(self):
        forecast.issue(self.ledger, catalogue)
        self.now = TARGET + timedelta(hours=1)  # next week is now a different question
        with self.assertRaises(ContractError):
            ops.submit(self.ledger, 0.5, "claude-x", "late")

    def test_backup_restores_and_refuses_a_shortened_ledger(self):
        forecast.issue(self.ledger, catalogue)
        with tempfile.TemporaryDirectory() as to:
            first = ops.backup(self.ledger, to)
            restored = Ledger(to, clock=lambda: self.now)
            self.assertEqual(restored.verify(first["head"])[0], first["records"])
            restored.close()
            db = self.ledger.db
            db.executescript("DROP TRIGGER no_delete;")
            db.execute("DELETE FROM records WHERE seq=(SELECT max(seq) FROM records)")
            with self.assertRaisesRegex(ContractError, "checkpoint"):
                ops.backup(self.ledger, to)

    def test_daily_leaves_a_log_line_even_on_failure(self):
        with tempfile.TemporaryDirectory() as to:
            weekly = lambda url: cdc([1000 + 100 * (i % 7) for i in range(180)])
            self.assertTrue(ops.daily(self.ledger, to, catalogue, weekly)["ok"])
            self.now = NOW + timedelta(days=1)
            (self.ledger.dir / "snapshots").joinpath(
                next(self.ledger.snapshots.glob("*.gz")).name).write_bytes(b"junk")
            self.assertFalse(ops.daily(self.ledger, to, down)["ok"])
        lines = (self.ledger.dir / "daily.log").read_text().splitlines()
        self.assertEqual(len(lines), 2)


class Collection(Base):
    SOURCES = [{"id": "a", "url": "https://one.invalid/{TODAY}", "every_days": 1},
               {"id": "b", "url": "https://two.invalid/x", "every_days": 7}]

    def fetch(self, url, attempts):
        if "two" in url:
            raise usgs.SourceError("HTTP 500")
        return b"data"

    def run_once(self):
        return collect.collect(self.ledger, self.fetch, self.SOURCES, pause=0, keys={})

    def test_stores_what_works_records_what_fails_and_respects_cadence(self):
        first = self.run_once()
        self.assertEqual((first["stored"], list(first["failed"])), (1, ["b"]))
        self.assertIn("2026-03-04", self.ledger.all("evidence")[0]["url"])
        self.assertEqual(self.run_once()["due"], 1)  # only the failed one is retried
        state = collect.status(self.ledger, self.SOURCES)
        self.assertEqual((state["a"]["snapshots"], state["b"]["failures_since"]), (1, 2))
        self.now = NOW + timedelta(days=1)
        self.assertEqual(self.run_once()["due"], 2)
        with tempfile.TemporaryDirectory() as to:
            self.assertEqual(ops.backup(self.ledger, to, full=False)["records"],
                             self.ledger.verify()[0])

    def test_keys_are_used_but_never_stored(self):
        source = [{"id": "k", "url": "https://k.invalid/?key={KEY}", "every_days": 1, "key": "svc"}]
        waiting = collect.collect(self.ledger, self.fetch, source, pause=0, keys={})
        self.assertEqual((waiting["due"], waiting["waiting_for_keys"]), (0, ["svc"]))
        seen = []

        def echo(url, attempts):
            seen.append(url)
            return b"you sent SECRET123"

        collect.collect(self.ledger, echo, source, pause=0, keys={"svc": "SECRET123"})
        self.assertEqual(seen, ["https://k.invalid/?key=SECRET123"])
        evidence = self.ledger.all("evidence")[0]
        self.assertEqual(self.ledger.read_snapshot(evidence["evidence_id"]), b"you sent ***")
        self.assertNotIn("SECRET123", "".join(str(row) for row in self.ledger.rows()))

    def test_header_keys_are_sent_but_not_put_in_the_url(self):
        source = [{"id": "h", "url": "https://h.invalid/x", "every_days": 1, "key": "svc",
                   "header": "token"}]
        seen = []

        def fetch(url, attempts, headers):
            seen.append((url, headers))
            return b"ok"

        collect.collect(self.ledger, fetch, source, pause=0, keys={"svc": "SECRET123"})
        self.assertEqual(seen, [("https://h.invalid/x", {"token": "SECRET123"})])
        self.assertNotIn("SECRET123", "".join(str(row) for row in self.ledger.rows()))

    def test_registry_is_well_formed(self):
        sources = json.loads(collect.REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(len({s["id"] for s in sources}), len(sources))
        for source in sources:
            url = collect.expand(source["url"], NOW)
            self.assertNotIn("{", url.replace("{KEY}", ""), source["id"])
            self.assertEqual("{KEY}" in url or "header" in source, "key" in source)
            self.assertTrue(url.startswith(("https://", "http://data.gdeltproject.org/")))
            self.assertIn(source["every_days"], (1, 7))
            self.assertTrue(source["terms"])


def cdc(values, coverage=90.0, last=date(2026, 2, 28)):
    """A CDC table of weekly values ending on `last` (a Saturday)."""
    weeks = [last - timedelta(weeks=len(values) - 1 - i) for i in range(len(values))]
    return json.dumps([{"weekendingdate": f"{w}T00:00:00.000", "totalconfflunewadm": str(v),
                        "totalconfflunewadmperchosprep": str(coverage)}
                       for w, v in zip(weeks, values)]).encode()


class Flu(Base):
    HISTORY = [1000 + 100 * (i % 7) for i in range(180)]

    def issue(self):
        return flu.issue(self.ledger, lambda url: cdc(self.HISTORY))

    def test_question_opens_next_sunday_and_both_families_stay_apart(self):
        out = self.issue()
        self.assertEqual((out["status"], out["question_id"].split(":")[1]), ("ok", "2026-03-08"))
        self.assertEqual(set(out["issued"]), {"base-rate", "persistence"})
        self.assertEqual(flu.brief(self.ledger)["latest_week"], "2026-02-28")
        self.assertEqual(score.score(self.ledger, flu.FAMILY)["questions"], 1)
        self.assertEqual(score.score(self.ledger)["questions"], 0)
        self.assertEqual(resolve.resolve(self.ledger, None), [])

    def test_resolves_rise_from_the_week_before(self):
        self.issue()
        self.now = NOW + timedelta(weeks=5)
        after = self.HISTORY + [2000, 2500]  # weeks ending 03-07 and 03-14
        out = flu.resolve(self.ledger, lambda url: cdc(after, last=date(2026, 3, 14)))
        self.assertEqual((out[0]["outcome"], out[0]["observed"], out[0]["week_before"]),
                         ("YES", 2500, 2000))
        self.assertEqual(score.score(self.ledger, flu.FAMILY)["resolved_yes_no"], 1)

    def test_thin_reporting_is_never_no(self):
        self.issue()
        self.now = NOW + timedelta(weeks=5)
        thin = lambda url: cdc(self.HISTORY + [2000, 300], coverage=30, last=date(2026, 3, 14))
        self.assertEqual(flu.resolve(self.ledger, thin)[0]["outcome"], "waiting")
        self.now = NOW + timedelta(weeks=12)
        self.assertEqual(flu.resolve(self.ledger, thin)[0]["outcome"], "INDETERMINATE")

    def test_stale_table_abstains(self):
        out = flu.issue(self.ledger, lambda url: cdc(self.HISTORY, last=date(2025, 12, 6)))
        self.assertEqual(out["status"], "abstained")

    def test_watch_never_calls_missing_data_quiet(self):
        report = watch.watch(self.ledger)
        self.assertEqual((report["status"], len(report["not_checked"])), ("incomplete", 3))


class Challenger(Base):
    def test_probability_above_is_interpolated_and_bounded(self):
        values = [float(i) for i in range(len(ml.LEVELS))]  # quantile i sits at value i
        self.assertAlmostEqual(ml.above(values, 6.0), 0.5)
        self.assertAlmostEqual(ml.above(values, 6.5), 0.45)
        self.assertEqual(ml.above(values, -1), ml.LIMITS[1])
        self.assertEqual(ml.above(values, 99), ml.LIMITS[0])

    def test_recorded_once_on_baseline_evidence_and_hidden_from_the_judge(self):
        question_id = forecast.issue(self.ledger, catalogue)["question_id"]
        predict = lambda series, horizon: [30.0 + i for i in range(len(ml.LEVELS))]
        for _ in range(2):
            self.assertEqual(ml.issue(self.ledger, question_id, predict)["status"], "ok")
        mine = [f for f in self.ledger.all("forecast") if f["method_id"] == ml.METHOD]
        self.assertEqual(len(mine), 1)
        base = next(f for f in self.ledger.all("forecast") if f["method_id"] == "base-rate")
        self.assertEqual(mine[0]["evidence_ids"], base["evidence_ids"])
        self.assertNotIn(ml.METHOD, ops.brief(self.ledger)["forecasts"])

    def test_a_broken_model_is_recorded_not_raised(self):
        question_id = forecast.issue(self.ledger, catalogue)["question_id"]

        def broken(series, horizon):
            raise RuntimeError("no weights")

        self.assertEqual(ml.issue(self.ledger, question_id, broken)["status"], "failed")
        self.assertFalse([f for f in self.ledger.all("forecast") if f["method_id"] == ml.METHOD])


class Versions(Base):
    def test_changed_method_is_not_pooled_and_is_registered(self):
        forecast.issue(self.ledger, catalogue)
        self.now = NOW + timedelta(weeks=1)
        with mock.patch.object(forecast, "RECENT_WEEKS", 26):
            forecast.issue(self.ledger, catalogue)
        report = score.score(self.ledger)
        names = set(report["questions_not_forecast"])
        self.assertEqual(len([n for n in names if n.startswith("negbin-52w@")]), 2)
        self.assertIn("base-rate", names)
        self.assertEqual(report["operations"]["method_versions_registered"], 4)

    def test_interrupted_replay_is_recorded(self):
        def interrupted(url):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            replay.replay(self.ledger, interrupted)
        self.assertEqual(score.score(self.ledger)["operations"]["runs"], {"replay:failed": 1})


class Methods(unittest.TestCase):
    def test_hand_calculated_values(self):
        self.assertEqual(forecast.base_rate([1, 5, 5], 2), 3 / 5)
        self.assertEqual(forecast.persistence([1, 5, 1, 5], 2, 1), 1 / 3)
        poisson_mean_2 = 1 - math.exp(-2) * (1 + 2)
        self.assertAlmostEqual(forecast.negative_binomial([2, 2, 2], 1), poisson_mean_2)
        self.assertAlmostEqual(metrics.log_loss(0.25, 1), -math.log(0.25))

    def test_fetch_retries_then_reports(self):
        calls = []

        def opener(request, timeout):
            calls.append(timeout)
            raise http.client.IncompleteRead(b"")

        with self.assertRaisesRegex(usgs.SourceError, "3 attempts"):
            usgs.fetch("https://example.invalid", opener=opener, sleep=lambda s: None)
        self.assertEqual(len(calls), 3)

    def test_query_omits_limit_so_the_service_reports_a_count(self):
        self.assertNotIn("limit=", usgs.build_url(TARGET, TARGET + forecast.WEEK, 5.0))

    def test_parse_respects_window_and_deletions(self):
        start, end = TARGET, TARGET + forecast.WEEK

        def feature(name, when, status="reviewed"):
            return {"id": name, "properties": {"type": "earthquake", "status": status,
                                               "mag": 6, "time": int(when.timestamp() * 1000),
                                               "updated": int(when.timestamp() * 1000)}}

        features = [feature("a", start), feature("a", start), feature("b", end),
                    feature("c", start, "deleted")]
        raw = json.dumps({"metadata": {"count": 4}, "features": features}).encode()
        partial = json.dumps({"metadata": {"count": 80}, "features": features}).encode()
        with self.assertRaisesRegex(usgs.SourceError, "partial"):
            usgs.parse(partial, start, end, 5.0)
        self.assertEqual([e[0] for e in usgs.parse(raw, start, end, 5.0)], ["a"])
        self.assertEqual(iso(start), "2026-03-09T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
