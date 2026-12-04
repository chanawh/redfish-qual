"""Provider scorecard (stretch goal, spec section 13).

Aggregates qualification report JSONs into per-target verdicts,
check-failure frequencies, repeat-failure rates and repair-verification
rates — the numbers a provider reliability review runs on.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path


def load_reports(directory: str | Path) -> list[dict]:
    reports = []
    for path in sorted(Path(directory).rglob("report*.json")):
        try:
            data = json.loads(path.read_text())
        except (ValueError, OSError):
            continue
        if isinstance(data, dict) and "checks" in data:
            data["_path"] = str(path)
            reports.append(data)
    return reports


def build_scorecard(reports: list[dict]) -> dict:
    by_target: dict[str, list[dict]] = defaultdict(list)
    for r in reports:
        by_target[r.get("target", "?")].append(r)

    targets = {}
    for target, reps in by_target.items():
        reps_sorted = sorted(reps, key=lambda r: r.get("generated_at", ""))
        latest = reps_sorted[-1]
        fail_counts = Counter()
        for r in reps_sorted:
            for c in r.get("checks", []):
                if c["status"] == "FAIL":
                    fail_counts[c["check_id"]] += 1
        targets[target] = {
            "reports": len(reps_sorted),
            "latest_verdict": latest.get("verdict"),
            "latest_generated_at": latest.get("generated_at"),
            "failing_checks_latest": [c["check_id"] for c in
                                      latest.get("checks", [])
                                      if c["status"] == "FAIL"],
            "repeat_failures": {cid: n for cid, n in fail_counts.items()
                                if n >= 2},
        }

    post_repair = [r for r in reports if r.get("mode") == "post-repair"
                   and r.get("comparison")]
    verified = sum(1 for r in post_repair
                   if r["comparison"]["fixed"]
                   and not r["comparison"]["regressions"]
                   and not r["comparison"]["still_failing"]
                   and not r["comparison"].get("new_failures"))
    check_failures = Counter()
    for r in reports:
        for c in r.get("checks", []):
            if c["status"] == "FAIL":
                check_failures[c["check_id"]] += 1

    return {
        "report_count": len(reports),
        "targets": targets,
        "check_failure_frequency": dict(check_failures.most_common()),
        "repair_verification": {
            "post_repair_reports": len(post_repair),
            "fully_verified": verified,
            "rate": (verified / len(post_repair)) if post_repair else None,
        },
    }


def render_scorecard_markdown(card: dict) -> str:
    lines = ["# Provider scorecard", "",
             f"Reports aggregated: {card['report_count']}", "",
             "| Target | Reports | Latest verdict | Failing checks | "
             "Repeat failures |", "|---|---|---|---|---|"]
    for target, t in sorted(card["targets"].items()):
        repeats = ", ".join(f"{k} x{v}" for k, v in
                            t["repeat_failures"].items()) or "none"
        failing = ", ".join(t["failing_checks_latest"]) or "none"
        lines.append(f"| {target} | {t['reports']} | {t['latest_verdict']} "
                     f"| {failing} | {repeats} |")
    rv = card["repair_verification"]
    rate = f"{rv['rate']:.0%}" if rv["rate"] is not None else "n/a"
    lines += ["", "## Check failure frequency", ""]
    for cid, n in card["check_failure_frequency"].items():
        lines.append(f"- {cid}: {n}")
    lines += ["", "## Repair verification", "",
              f"- Post-repair reports: {rv['post_repair_reports']}",
              f"- Fully verified (fault fixed, no regressions): "
              f"{rv['fully_verified']} ({rate})", ""]
    return "\n".join(lines)
