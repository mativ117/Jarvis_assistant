"""Pure, read-only action triage for Jarvis (no IO, model or side effects).

Recommendations originate from separately authorized sources. Evidence is not
proof of accuracy. This module cannot authorize or execute any action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Iterable

_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z", re.ASCII)


class Category(str, Enum):
    SECURITY = "security"
    FINANCE = "finance"
    SCHEDULE = "schedule"
    SYSTEM = "system"


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class Sensitivity(str, Enum):
    PUBLIC = "public"
    PRIVATE = "private"
    SECRET = "secret"


def _valid_text(value: object, max_len: int) -> bool:
    return (
        type(value) is str
        and 0 < len(value.strip()) <= max_len
        and value == value.strip()
        and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value)
    )


def _aware(value: object) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


@dataclass(frozen=True, slots=True)
class Recommendation:
    """One *proposal* from a known caller, never an executable command."""

    identifier: str
    category: Category
    severity: Severity
    title: str = field(repr=False)
    evidence_source: str = field(repr=False)
    evidence_at: datetime
    due_at: datetime | None = None
    sensitivity: Sensitivity = Sensitivity.PRIVATE
    estimated_benefit_eur: int | None = None

    def __post_init__(self) -> None:
        if type(self.identifier) is not str or not _ID.fullmatch(self.identifier):
            raise ValueError("Invalid recommendation identifier")
        if not isinstance(self.category, Category) or not isinstance(self.severity, Severity):
            raise ValueError("Invalid category or severity")
        if not isinstance(self.sensitivity, Sensitivity):
            raise ValueError("Invalid sensitivity")
        if not _valid_text(self.title, 160) or not _valid_text(self.evidence_source, 120):
            raise ValueError("Invalid recommendation text")
        if not _aware(self.evidence_at) or (self.due_at is not None and not _aware(self.due_at)):
            raise ValueError("Datetimes must include UTC offsets")
        if self.estimated_benefit_eur is not None and (
            type(self.estimated_benefit_eur) is not int
            or not 0 <= self.estimated_benefit_eur <= 1_000_000_000
        ):
            raise ValueError("Invalid estimate")


@dataclass(frozen=True, slots=True)
class RecommendationView:
    """UI-safe metadata; sensitive title/source never included in notifications."""

    identifier: str
    category: Category
    severity: Severity
    freshness: str
    offline: bool
    notification: str
    due_at: datetime | None
    # Full content is deliberately NOT part of this view; separate authenticated
    # local user interface access must resolve it from approved local sources.
    # Only `notification` is suitable for a locked-screen notification.


_FRESH_FOR = {
    Category.SECURITY: timedelta(hours=12),
    Category.FINANCE: timedelta(days=7),
    Category.SCHEDULE: timedelta(days=1),
    Category.SYSTEM: timedelta(days=1),
}
_SEVERITY_ORDER = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.NORMAL: 2, Severity.LOW: 3}


def prioritize(
    recommendations: Iterable[Recommendation], *, now: datetime, offline: bool, limit: int = 5
) -> tuple[RecommendationView, ...]:
    """Deterministically rank proposals. No reads, writes or notifications.

    ``offline`` reflects connectivity only; freshness depends on evidence age.
    Caller must authenticate access to the underlying private recommendation.
    """
    if not _aware(now):
        raise ValueError("now must include UTC offset")
    if type(offline) is not bool or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid options")
    items = tuple(recommendations)
    if len(items) > 10_000 or any(type(item) is not Recommendation for item in items):
        raise ValueError("Invalid recommendation collection")
    identifiers = [item.identifier for item in items]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Duplicate recommendation identifiers")

    def ordering(item: Recommendation) -> tuple[int, int, float, str]:
        # Security alerts marked critical always outrank speculative benefits.
        is_due = item.due_at is not None and item.due_at <= now + timedelta(hours=24)
        due = item.due_at.timestamp() if item.due_at is not None else float("inf")
        return (_SEVERITY_ORDER[item.severity], 0 if is_due else 1, due, item.identifier)

    views = []
    for item in sorted(items, key=ordering)[:limit]:
        age = now - item.evidence_at
        freshness = "unverified" if age < timedelta(0) else (
            "stale" if age > _FRESH_FOR[item.category] else "recent"
        )
        notification = (
            item.title if item.sensitivity is Sensitivity.PUBLIC
            else "Une recommandation privée nécessite votre attention."
        )
        views.append(RecommendationView(
            identifier=item.identifier, category=item.category,
            severity=item.severity, freshness=freshness, offline=offline,
            notification=notification,
            due_at=item.due_at if item.sensitivity is Sensitivity.PUBLIC else None,
        ))
    return tuple(views)
