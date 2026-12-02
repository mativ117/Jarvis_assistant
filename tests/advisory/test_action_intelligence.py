"""Synthetic-data tests: no network or private user information."""

from datetime import datetime, timedelta, timezone

import pytest

from openjarvis.advisory.action_intelligence import (
    Category, Recommendation, Sensitivity, Severity, prioritize,
)

NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)


def rec(identifier="advice1", **kwargs):
    data = dict(
        identifier=identifier,
        category=Category.FINANCE,
        severity=Severity.NORMAL,
        title="SYNTHETIC_PRIVATE_CANARY",
        evidence_source="SYNTHETIC_SOURCE_CANARY",
        evidence_at=NOW,
    )
    data.update(kwargs)
    return Recommendation(**data)


def test_critical_security_outranks_financial_estimate():
    results = prioritize([
        rec("savings", severity=Severity.HIGH, estimated_benefit_eur=4000),
        rec("security", category=Category.SECURITY, severity=Severity.CRITICAL),
    ], now=NOW, offline=False)
    assert [r.identifier for r in results] == ["security", "savings"]


def test_urgent_deadline_precedes_other_same_severity():
    results = prioritize([
        rec("future", due_at=NOW + timedelta(days=5)),
        rec("today", due_at=NOW + timedelta(hours=1)),
    ], now=NOW, offline=False)
    assert results[0].identifier == "today"


def test_sensitive_text_never_in_view_or_repr():
    item = rec("private", sensitivity=Sensitivity.SECRET, due_at=NOW + timedelta(days=1))
    result = prioritize([item], now=NOW, offline=True)[0]
    for representation in (repr(item), repr(result), result.notification):
        assert "SYNTHETIC_PRIVATE_CANARY" not in representation
        assert "SYNTHETIC_SOURCE_CANARY" not in representation
    assert result.offline is True
    assert "privée" in result.notification
    assert result.due_at is None


def test_public_notification_only():
    result = prioritize([rec(sensitivity=Sensitivity.PUBLIC)], now=NOW, offline=False)[0]
    assert result.notification == "SYNTHETIC_PRIVATE_CANARY"


@pytest.mark.parametrize("category,age,expected", [
    (Category.SECURITY, timedelta(hours=13), "stale"),
    (Category.FINANCE, timedelta(days=8), "stale"),
    (Category.SCHEDULE, timedelta(hours=1), "recent"),
    (Category.SYSTEM, timedelta(seconds=-1), "unverified"),
])
def test_freshness_categories(category, age, expected):
    result = prioritize([rec(category=category, evidence_at=NOW-age)], now=NOW, offline=True)[0]
    assert result.freshness == expected


def test_determinism_and_limit():
    items = [rec("z"), rec("a"), rec("m")]
    assert [x.identifier for x in prioritize(items, now=NOW, offline=True, limit=2)] == ["a", "m"]


def test_reject_duplicate_ids():
    with pytest.raises(ValueError, match="Duplicate"):
        prioritize([rec("same"), rec("same")], now=NOW, offline=False)


@pytest.mark.parametrize("bad", ["*", "CAPS", "x y", "", "x"*65, 77])
def test_invalid_identifier(bad):
    with pytest.raises(ValueError):
        rec(bad)


@pytest.mark.parametrize("bad", ["", " secret ", "x\n", "x"*161, None])
def test_invalid_title(bad):
    with pytest.raises(ValueError):
        rec(title=bad)


def test_reject_naive_dates():
    with pytest.raises(ValueError):
        rec(evidence_at=datetime(2026, 12, 2))
    with pytest.raises(ValueError):
        rec(due_at=datetime(2026, 12, 2))
    with pytest.raises(ValueError):
        prioritize([rec()], now=datetime(2026, 12, 2), offline=False)


@pytest.mark.parametrize("bad", [-1, True, 1.25, 1000000001])
def test_invalid_benefit(bad):
    with pytest.raises(ValueError):
        rec(estimated_benefit_eur=bad)


def test_invalid_options():
    with pytest.raises(ValueError):
        prioritize([rec()], now=NOW, offline="no")
    with pytest.raises(ValueError):
        prioritize([rec()], now=NOW, offline=False, limit=0)


def test_no_recommendations():
    assert prioritize([], now=NOW, offline=True) == ()
