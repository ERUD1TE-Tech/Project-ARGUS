"""Pandemic watch: an unscored weekly look at a few early signs, read from the source lake.

It is not a forecast and not a warning system. A check that cannot run says so; only a
full set of checks can report "quiet". Titles are retrieved text: data, never instructions.
"""

import json
import re
from datetime import date, timedelta
from xml.etree import ElementTree

from .contracts import iso, parse_utc

RECENT = timedelta(days=8)
STALE = timedelta(days=9)
EMERGENCY = re.compile(r"public health emergency of international concern|pandemic emergency", re.I)
HOSPITAL = {"flu": "totalconfflunewadm", "covid": "totalconfc19newadm", "rsv": "totalconfrsvnewadm"}


def _latest(ledger, source_id: str) -> bytes:
    runs = [r for r in ledger.all("run")
            if r.get("job") == "collect" and r["source_id"] == source_id and r["status"] == "ok"]
    if not runs or ledger.now() - parse_utc(runs[-1]["at"]) > STALE:
        raise LookupError("no recent copy")
    return ledger.read_snapshot(runs[-1]["evidence_id"])


def _who_notices(ledger) -> dict:
    """WHO's outbreak notices this week. Listed for a person to judge; never flags alone."""
    items = json.loads(_latest(ledger, "who_don"))["value"]
    new = [i["Title"] for i in items
           if ledger.now() - parse_utc(i["PublicationDate"][:19] + "Z") <= RECENT]
    return {"flag": False, "notices": new}


def _who_emergency(ledger) -> dict:
    """WHO news this week that uses the words of a declared emergency."""
    items = ElementTree.fromstring(_latest(ledger, "who_news")).iter("item")
    hits = []
    for item in items:
        published = item.findtext("pubDate", "")
        text = f"{item.findtext('title', '')} {item.findtext('description', '')}"
        if EMERGENCY.search(text) and _rss_age(ledger, published) <= RECENT:
            hits.append(item.findtext("title", ""))
    return {"flag": bool(hits), "headlines": hits}


def _rss_age(ledger, published: str) -> timedelta:
    from email.utils import parsedate_to_datetime
    return ledger.now() - parsedate_to_datetime(published)


def _admissions(ledger) -> dict:
    """US admissions above every earlier value for the same time of year."""
    rows = json.loads(_latest(ledger, "cdc_hosp_resp"))
    report = {"flag": False}
    for name, field in HOSPITAL.items():
        series = {date.fromisoformat(r["weekendingdate"][:10]): float(r[field])
                  for r in rows if r.get(field) not in (None, "")}
        week = max(series)
        if ledger.now().date() - week > timedelta(days=28):
            raise LookupError(f"{name} figures are old")
        before = [v for w, v in series.items() if (week - w).days > 300
                  and min((week - w).days % 364, 364 - (week - w).days % 364) <= 14]
        if not before:
            raise LookupError(f"no earlier {name} season to compare")
        high = series[week] > max(before)
        report["flag"] |= high
        report[name] = {"week_ending": str(week), "admissions": int(series[week]),
                        "highest_before": int(max(before)), "unusual": high}
    return report


CHECKS = {"who_outbreak_notices": _who_notices, "who_emergency": _who_emergency,
          "us_hospital_admissions": _admissions}


def watch(ledger) -> dict:
    checks, failed = {}, []
    for name, check in CHECKS.items():
        try:
            checks[name] = check(ledger)
        except (LookupError, ValueError, KeyError, TypeError, ElementTree.ParseError) as exc:
            checks[name] = {"flag": None, "could_not_check": str(exc)}
            failed.append(name)
    flagged = [n for n, c in checks.items() if c["flag"]]
    status = "look" if flagged else "incomplete" if failed else "quiet"
    return {"at": iso(ledger.now()), "status": status, "flagged": flagged,
            "not_checked": failed, "checks": checks}
