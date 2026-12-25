"""Versioned forecast contracts and their validation. All times are UTC."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

SCHEMA_VERSION = 1
OUTCOMES = ("YES", "NO", "INDETERMINATE")


class ContractError(ValueError):
    pass


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ContractError(message)


def iso(moment: datetime) -> str:
    require(moment.tzinfo is not None, "naive datetime")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"not a UTC timestamp: {text!r}") from exc


def validate_probabilities(probabilities: dict, categories: tuple) -> None:
    """Categories must be exactly the declared, exhaustive set and sum to one."""
    require(set(probabilities) == set(categories), f"categories must be {categories}")
    for name, p in probabilities.items():
        require(
            type(p) in (int, float) and math.isfinite(p) and 0 <= p <= 1,
            f"invalid probability for {name}: {p!r}",
        )
    require(abs(sum(probabilities.values()) - 1) < 1e-9, "probabilities do not sum to 1")


@dataclass(frozen=True)
class Question:
    """Binary question: does the count of matching events in [start, end) exceed threshold?"""

    question_id: str
    event_type: str
    geography: str
    target_definition: str
    min_magnitude: float
    threshold: int
    min_plausible: int
    max_gap_hours: int
    horizon_start: str
    horizon_end: str
    settle_hours: int
    expiry: str
    resolution_rule: str
    resolution_source: str
    outcome_type: str = "binary"
    schema_version: int = SCHEMA_VERSION

    def validate(self) -> None:
        for name in ("question_id", "event_type", "geography", "target_definition",
                     "resolution_rule", "resolution_source"):
            require(bool(str(getattr(self, name)).strip()), f"ambiguous contract: empty {name}")
        require(self.outcome_type == "binary", "only binary outcomes are implemented")
        require(type(self.threshold) is int and self.threshold >= 0, "threshold must be an int >= 0")
        require(type(self.min_plausible) is int and 1 <= self.min_plausible <= self.threshold,
                "min_plausible must be between 1 and the threshold")
        require(type(self.max_gap_hours) is int and self.max_gap_hours > 0, "max_gap_hours must be > 0")
        require(math.isfinite(self.min_magnitude), "min_magnitude must be finite")
        start, end = parse_utc(self.horizon_start), parse_utc(self.horizon_end)
        require(start < end, "horizon_start must precede horizon_end")
        require(self.settle_hours >= 0, "settle_hours must be >= 0")
        require(parse_utc(self.expiry) > end + timedelta(hours=self.settle_hours),
                "expiry must follow horizon_end plus the settle delay")


@dataclass(frozen=True)
class ChangeQuestion:
    """Binary question: is a weekly figure higher than the week before it?"""

    question_id: str
    event_type: str
    geography: str
    target_definition: str
    min_plausible: int
    horizon_start: str
    horizon_end: str
    settle_hours: int
    expiry: str
    resolution_rule: str
    resolution_source: str
    outcome_type: str = "binary"
    schema_version: int = SCHEMA_VERSION

    def validate(self) -> None:
        for name in ("question_id", "event_type", "geography", "target_definition",
                     "resolution_rule", "resolution_source"):
            require(bool(str(getattr(self, name)).strip()), f"ambiguous contract: empty {name}")
        require(self.outcome_type == "binary", "only binary outcomes are implemented")
        require(type(self.min_plausible) is int and self.min_plausible >= 1, "min_plausible must be >= 1")
        start, end = parse_utc(self.horizon_start), parse_utc(self.horizon_end)
        require(start < end, "horizon_start must precede horizon_end")
        require(self.settle_hours >= 0, "settle_hours must be >= 0")
        require(parse_utc(self.expiry) > end + timedelta(hours=self.settle_hours),
                "expiry must follow horizon_end plus the settle delay")


@dataclass(frozen=True)
class Forecast:
    """One immutable issued forecast. A revision is a new record naming `supersedes`."""

    forecast_id: str
    question_id: str
    issue_time: str
    information_cutoff: str
    method_id: str
    probabilities: dict
    evidence_ids: list
    dependency_groups: list
    base_rate: float
    uncertainty: dict
    rationale: str
    assumptions: list
    model_version: str
    run_id: str
    supersedes: str | None = None
    schema_version: int = SCHEMA_VERSION

    def validate(self) -> None:
        require(bool(self.forecast_id and self.method_id and self.model_version), "missing identity")
        require(bool(self.evidence_ids), "a forecast needs evidence; abstain instead")
        validate_probabilities(self.probabilities, ("YES", "NO"))
        require(parse_utc(self.information_cutoff) <= parse_utc(self.issue_time),
                "information_cutoff is after issue_time")
