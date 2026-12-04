"""Post-repair comparison: did the repair fix the fault, and only the fault?

Compares a baseline (pre-repair) Report with the current Report:
- fixed: FAIL/WARN -> PASS
- regressions: PASS -> FAIL/WARN
- still failing: FAIL/WARN -> FAIL/WARN
- inventory diffs: counts, per-DIMM presence, firmware versions

Verdict: FAIL when an originally failing check still fails or a
regression appeared; WARN when repairs landed but warnings remain;
PASS when every originally failing check now passes with no regression.
"""

from __future__ import annotations

from .models import Report, Status


def _by_id(report: Report) -> dict:
    return {c.check_id: c for c in report.checks}


def _inventory_diffs(before: dict, after: dict) -> list[str]:
    diffs: list[str] = []

    def counts(snap: dict) -> dict:
        mem = snap.get("memory") or []
        return {
            "cpus": len(snap.get("processors") or []),
            "dimms": len(mem),
            "memory_gib": sum(m.get("capacity_mib", 0) for m in mem) / 1024,
            "drives": len(snap.get("drives") or []),
            "nics": len(snap.get("nics") or []),
            "psus": len((snap.get("power") or {}).get("psus") or []),
            "fans": len((snap.get("thermal") or {}).get("fans") or []),
        }

    cb, ca = counts(before), counts(after)
    for key in cb:
        if cb[key] != ca[key]:
            diffs.append(f"{key}: {cb[key]} -> {ca[key]}")

    dimms_before = {m["id"] for m in before.get("memory") or []}
    dimms_after = {m["id"] for m in after.get("memory") or []}
    for missing in sorted(dimms_before - dimms_after):
        diffs.append(f"DIMM {missing} present before, missing after")
    for added in sorted(dimms_after - dimms_before):
        diffs.append(f"DIMM {added} appeared after repair")

    fw_before = {f["id"]: f["version"] for f in before.get("firmware") or []}
    fw_after = {f["id"]: f["version"] for f in after.get("firmware") or []}
    for comp in sorted(set(fw_before) | set(fw_after)):
        if fw_before.get(comp) != fw_after.get(comp):
            diffs.append(f"firmware {comp}: {fw_before.get(comp)} -> "
                         f"{fw_after.get(comp)}")

    sb = (before.get("system") or {}).get("serial", "")
    sa = (after.get("system") or {}).get("serial", "")
    if sb and sa and sb != sa:
        diffs.append(f"system serial changed: {sb} -> {sa} (different host?)")
    return diffs


def compare_reports(baseline: Report, current: Report) -> dict:
    before, after = _by_id(baseline), _by_id(current)
    fixed, regressions, still_failing = [], [], []
    improved_to_warn, carried_warnings = [], []
    new_failures, new_warnings, lost_coverage = [], [], []
    for cid, new in after.items():
        old = before.get(cid)
        entry = {"check_id": cid, "name": new.name,
                 "before": old.status.value if old else "ABSENT",
                 "after": new.status.value,
                 "evidence": new.evidence}
        if old is None or old.status is Status.SKIP:
            # No baseline verdict to compare against: a current FAIL or
            # WARN is new evidence and must move the verdict. Without
            # this branch a SKIP->FAIL transition was silently masked.
            if new.status is Status.FAIL:
                new_failures.append(entry)
            elif new.status is Status.WARN:
                new_warnings.append(entry)
            continue
        if old.status is Status.FAIL:
            if new.status is Status.PASS:
                fixed.append(entry)
            elif new.status is Status.WARN:
                improved_to_warn.append(entry)
            else:
                # FAIL or SKIP: the fault is unproven fixed either way.
                still_failing.append(entry)
        elif old.status is Status.WARN:
            if new.status is Status.PASS:
                fixed.append(entry)
            elif new.status is Status.WARN:
                # Unchanged warning the repair was never meant to fix
                # (e.g. lab HTTP transport): carried, not still failing.
                carried_warnings.append(entry)
            elif new.status is Status.SKIP:
                lost_coverage.append(entry)
            else:
                still_failing.append(entry)  # WARN worsened to FAIL
        elif old.status is Status.PASS:
            if new.status in (Status.FAIL, Status.WARN):
                regressions.append(entry)
            elif new.status is Status.SKIP:
                # A resource that vanished after a repair is suspicious.
                lost_coverage.append(entry)

    if still_failing or regressions or new_failures:
        verdict = "FAIL"
    elif (improved_to_warn or new_warnings or lost_coverage
          or any(c.status is Status.WARN for c in current.checks)):
        verdict = "WARN"
    else:
        verdict = "PASS"

    return {
        "verdict": verdict,
        "fixed": fixed,
        "regressions": regressions,
        "still_failing": still_failing,
        "improved_to_warn": improved_to_warn,
        "carried_warnings": carried_warnings,
        "new_failures": new_failures,
        "new_warnings": new_warnings,
        "lost_coverage": lost_coverage,
        "inventory_diffs": _inventory_diffs(baseline.snapshot, current.snapshot),
        "baseline_generated_at": baseline.generated_at,
        "baseline_verdict": baseline.verdict,
    }
