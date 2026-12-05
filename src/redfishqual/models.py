"""Core data models: check results, statuses, reports, version parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum


class Status(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"


@dataclass
class CheckResult:
    check_id: str
    name: str
    status: Status
    evidence: str
    remediation: str = ""
    uri: str = ""  # Redfish resource URI the evidence came from

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CheckResult":
        return cls(
            check_id=d["check_id"],
            name=d["name"],
            status=Status(d["status"]),
            evidence=d.get("evidence", ""),
            remediation=d.get("remediation", ""),
            uri=d.get("uri", ""),
        )


@dataclass
class Report:
    target: str
    profile_name: str
    mode: str  # "onboarding" | "post-repair"
    tool_version: str
    generated_at: str
    checks: list[CheckResult] = field(default_factory=list)
    snapshot: dict = field(default_factory=dict)
    comparison: dict | None = None
    tool_errors: list[str] = field(default_factory=list)
    request_count: int = 0

    @property
    def verdict(self) -> str:
        if self.comparison and self.comparison.get("verdict"):
            return self.comparison["verdict"]
        statuses = [c.status for c in self.checks]
        if Status.FAIL in statuses:
            return "FAIL"
        if Status.WARN in statuses:
            return "WARN"
        return "PASS"

    @property
    def exit_code(self) -> int:
        # A real FAIL always wins (exit 2). A crashed check is a tool
        # error (exit 3) and outranks WARN, because part of the audit
        # did not run.
        if self.verdict == "FAIL":
            return 2
        if self.tool_errors:
            return 3
        return {"PASS": 0, "WARN": 1}[self.verdict]

    def counts(self) -> dict:
        out = {s.value: 0 for s in Status}
        for c in self.checks:
            out[c.status.value] += 1
        return out

    def to_dict(self) -> dict:
        return {
            "target": self.target,
            "profile_name": self.profile_name,
            "mode": self.mode,
            "tool_version": self.tool_version,
            "generated_at": self.generated_at,
            "verdict": self.verdict,
            "exit_code": self.exit_code,
            "counts": self.counts(),
            "checks": [c.to_dict() for c in self.checks],
            "snapshot": self.snapshot,
            "comparison": self.comparison,
            "tool_errors": self.tool_errors,
            "request_count": self.request_count,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Report":
        return cls(
            target=d["target"],
            profile_name=d.get("profile_name", ""),
            mode=d.get("mode", "onboarding"),
            tool_version=d.get("tool_version", ""),
            generated_at=d.get("generated_at", ""),
            checks=[CheckResult.from_dict(c) for c in d.get("checks", [])],
            snapshot=d.get("snapshot", {}),
            comparison=d.get("comparison"),
            tool_errors=d.get("tool_errors", []),
            request_count=d.get("request_count", 0),
        )


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(ts: str) -> datetime | None:
    """Parse an ISO-8601 timestamp (Redfish 'Created'/'DateTime' fields)."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


_VERSION_PART = re.compile(r"\d+|[a-zA-Z]+")


def parse_version(v: str) -> tuple:
    """Parse a firmware version string into a comparable tuple.

    Splits on non-alphanumeric separators, compares numeric segments
    numerically and alpha segments lexically. '2.10.0' > '2.9.0';
    '7.00.00' == '7.0.0'. Missing trailing segments count as 0.
    """
    if v is None:
        return ()
    parts: list[tuple[int, object]] = []
    for seg in re.split(r"[.\-_/ ]+", str(v).strip()):
        if not seg:
            continue
        for tok in _VERSION_PART.findall(seg):
            if tok.isdigit():
                parts.append((0, int(tok)))
            else:
                parts.append((1, tok.lower()))
    return tuple(parts)


def version_at_least(found: str, minimum: str) -> bool:
    """True when `found` >= `minimum` under numeric version comparison."""
    f, m = parse_version(found), parse_version(minimum)
    n = max(len(f), len(m))
    f = f + ((0, 0),) * (n - len(f))
    m = m + ((0, 0),) * (n - len(m))
    return f >= m
