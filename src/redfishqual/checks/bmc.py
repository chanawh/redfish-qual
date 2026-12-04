"""BMC-01: manager health and clock skew."""

from __future__ import annotations

from ..models import Status, parse_iso
from .common import health_verdict, result, skip


def bmc_01(snap: dict, profile: dict, ctx: dict):
    mgr = snap.get("manager") or {}
    if not mgr:
        return skip("BMC-01", "BMC health", "no Manager resource collected")
    verdict = health_verdict(mgr.get("health", ""))
    tolerance = profile["thresholds"]["bmc_clock_tolerance_s"]
    evidence = (f"Manager health={mgr.get('health') or 'unknown'}, "
                f"firmware={mgr.get('firmware_version') or 'unknown'}")
    failures, warnings = [], []
    if verdict is Status.FAIL:
        failures.append("manager health Critical")
    elif verdict is Status.WARN:
        warnings.append("manager health Warning")
    mgr_time = parse_iso(mgr.get("datetime", ""))
    if mgr_time is None:
        warnings.append("manager clock not reported")
    else:
        skew = abs((mgr_time - ctx["now"]).total_seconds())
        evidence += f", clock skew {skew:.0f}s (tolerance {tolerance}s)"
        if skew > tolerance:
            warnings.append(f"clock skew {skew:.0f}s exceeds tolerance")
    if failures:
        return result("BMC-01", "BMC health", Status.FAIL,
                      evidence + " | " + "; ".join(failures),
                      "BMC itself is unhealthy: reset/update the BMC "
                      "before trusting any other telemetry.",
                      uri=mgr.get("uri", ""))
    if warnings:
        return result("BMC-01", "BMC health", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Sync the BMC clock (NTP): skewed BMC time breaks "
                      "SEL correlation during vendor investigations.",
                      uri=mgr.get("uri", ""))
    return result("BMC-01", "BMC health", Status.PASS, evidence,
                  uri=mgr.get("uri", ""))
