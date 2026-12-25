"""USGS ComCat adapter (US public domain, no key). Retrieved content is data only."""

import http.client
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from .contracts import iso

SOURCE_ID = "usgs-comcat"
BASE_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
LIMIT = 20000  # service maximum; larger queries are refused with HTTP 400
MAX_BYTES = 40 * 1024 * 1024


class SourceError(RuntimeError):
    """Data is missing or unusable. Never to be read as 'nothing happened'."""


def build_url(start: datetime, end: datetime, min_magnitude: float) -> str:
    return BASE_URL + "?" + urllib.parse.urlencode({
        "format": "geojson", "starttime": iso(start), "endtime": iso(end),
        "minmagnitude": min_magnitude, "eventtype": "earthquake",
        "orderby": "time-asc",  # no "limit": the service then omits metadata.count
    })


def fetch(url: str, *, opener=urllib.request.urlopen, sleep=time.sleep, attempts=3,
          headers=None) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "argus-research/0.1", "Accept": "*/*"})
    for name, value in (headers or {}).items():
        request.add_unredirected_header(name, value)  # a token never follows a redirect
    for attempt in range(attempts):
        delay = 2 ** (attempt + 1)
        try:
            with opener(request, timeout=60) as response:
                raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise SourceError("response exceeds the size cap")
            return raw
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                raise SourceError(f"HTTP {exc.code}") from exc
            error = exc
            retry_after = str((exc.headers or {}).get("Retry-After", ""))
            if retry_after.isdigit():
                delay = max(delay, min(int(retry_after), 60))
        except (OSError, http.client.HTTPException) as exc:
            error = exc
        if attempt + 1 < attempts:
            sleep(delay)
    raise SourceError(f"fetch failed after {attempts} attempts: {error}")


def parse(raw: bytes, start: datetime, end: datetime, min_magnitude: float) -> list[list]:
    """Return sorted [id, origin_ms, magnitude, updated_ms] for events in [start, end)."""
    try:
        body = json.loads(raw)
        features = body["features"]
        if body["metadata"]["count"] != len(features):
            raise SourceError("response is partial: metadata count does not match")
        if len(features) >= LIMIT:
            raise SourceError("response may be truncated at the service limit")
        low, high = start.timestamp() * 1000, end.timestamp() * 1000
        events = {}
        for feature in features:
            props = feature["properties"]
            if props["type"] != "earthquake" or props["status"] == "deleted":
                continue
            when, mag = int(props["time"]), float(props["mag"])
            if low <= when < high and mag >= min_magnitude:
                events[str(feature["id"])] = [str(feature["id"]), when, mag, int(props["updated"])]
    except (ValueError, KeyError, TypeError) as exc:
        raise SourceError(f"malformed response: {exc!r}") from exc
    return sorted(events.values(), key=lambda e: (e[1], e[0]))


def times(events: list) -> dict:
    """Latest origin time and latest catalogue revision time in a parsed snapshot."""
    def latest(column):
        if not events:
            return None
        return iso(datetime.fromtimestamp(max(e[column] for e in events) / 1000, UTC))
    return {"event_time_max": latest(1), "revised_at_max": latest(3)}
