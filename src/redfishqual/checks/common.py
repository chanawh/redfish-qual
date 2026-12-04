"""Shared helpers for checks."""

from __future__ import annotations

from ..models import CheckResult, Status


def result(check_id, name, status, evidence, remediation="", uri=""):
    return CheckResult(check_id, name, status, evidence, remediation, uri)


def skip(check_id, name, reason, uri=""):
    return CheckResult(
        check_id, name, Status.SKIP,
        f"Skipped: {reason}",
        "Confirm the BMC exposes this resource; re-run after enabling it.",
        uri,
    )


def health_verdict(health: str) -> Status | None:
    """Map a Redfish Health value to a check status; None if unknown."""
    h = (health or "").strip().lower()
    if h == "ok":
        return Status.PASS
    if h == "warning":
        return Status.WARN
    if h == "critical":
        return Status.FAIL
    return None
