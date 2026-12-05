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


_PRERELEASE_RANK = {"dev": 0, "alpha": 1, "beta": 2, "pre": 3,
                    "preview": 3, "rc": 4}


def parse_version(v: str) -> tuple:
    """Parse a firmware version into (core, is_release, rank, pre_num).

    The numeric core compares numerically ('2.10.0' > '2.9.0',
    '7.00.00' == '7.0.0', missing segments count as 0). Alpha
    segments after the numeric core are pre-release markers (rc,
    alpha, beta, pre, preview, dev, or a bare letter suffix like the
    'a' in '2.10.0a') and sort BELOW the same core without them, so
    '2.10.0-rc1' does not satisfy a '2.10.0' minimum while
    '2.10.1-rc1' does. Leading alpha prefixes ('v' in 'v1.45', 'P79'
    style prefixes) are ignored.
    """
    if v is None:
        return ((), 1, 0, 0)
    tokens = _VERSION_PART.findall(str(v).strip())
    core: list[int] = []
    rank = num = 0
    is_release = 1
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            core.append(int(tok))
            i += 1
            continue
        word = tok.lower()
        i += 1
        if word == "v" or not core:
            continue  # version prefix, not a pre-release marker
        if word in _PRERELEASE_RANK or len(word) == 1:
            is_release = 0
            rank = _PRERELEASE_RANK.get(word, 0)
            if i < len(tokens) and tokens[i].isdigit():
                num = int(tokens[i])
            break
        # Other alpha words after the core (e.g. 'rev') carry no
        # ordering meaning here; ignore them.
    return (tuple(core), is_release, rank, num)


def version_at_least(found: str, minimum: str) -> bool:
    """True when `found` >= `minimum` under numeric version comparison."""
    f_core, f_rel, f_rank, f_num = parse_version(found)
    m_core, m_rel, m_rank, m_num = parse_version(minimum)
    n = max(len(f_core), len(m_core))
    f_core += (0,) * (n - len(f_core))
    m_core += (0,) * (n - len(m_core))
    return (f_core, f_rel, f_rank, f_num) >= (m_core, m_rel, m_rank, m_num)
