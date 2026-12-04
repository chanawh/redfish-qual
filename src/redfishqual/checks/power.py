"""PWR-01, PWR-02: PSUs/redundancy and power draw."""

from __future__ import annotations

from ..models import Status
from .common import result, skip


def pwr_01(snap: dict, profile: dict):
    power = snap.get("power") or {}
    if power.get("schema") == "missing":
        return skip("PWR-01", "PSUs", "no Power/PowerSubsystem on Chassis")
    psus = power.get("psus") or []
    exp = profile["expected"]["psu"]
    if not psus:
        return skip("PWR-01", "PSUs", "power resource present but no PSUs")
    # Empty PSU bays report State Absent; count populated PSUs only.
    populated = [p for p in psus if p.get("state") != "Absent"]
    absent = [p for p in psus if p.get("state") == "Absent"]
    failures, warnings = [], []
    if len(populated) != exp["count"]:
        failures.append(f"populated PSU count {len(populated)} != expected "
                        f"{exp['count']}")
    for p in populated:
        if p["health"] == "Critical" or p["state"] not in ("Enabled", ""):
            failures.append(f"{p['name']} health={p['health'] or '?'}, "
                            f"state={p['state'] or '?'}")
        elif p["health"] == "Warning":
            warnings.append(f"{p['name']} Warning")
    healthy = sum(1 for p in populated if p["health"] == "OK")
    if exp.get("redundancy"):
        if power.get("redundancy") is False:
            failures.append("redundancy group not OK")
        elif power.get("redundancy") is None and healthy < len(populated):
            failures.append("redundancy lost (a PSU is not healthy)")
        elif power.get("redundancy") is None:
            warnings.append("redundancy not reported by BMC")
    evidence = f"{len(populated)} populated PSUs ({healthy} OK), " \
               f"redundancy={power.get('redundancy')}"
    if absent:
        evidence += f"; {len(absent)} empty bay(s) ignored"
    uri = psus[0]["uri"]
    if failures:
        return result("PWR-01", "PSUs", Status.FAIL,
                      evidence + " | " + "; ".join(failures),
                      "Replace the failed PSU and confirm redundancy is "
                      "restored before onboarding; a single-PSU host has "
                      "no power fault tolerance.", uri=uri)
    if warnings:
        return result("PWR-01", "PSUs", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Confirm redundancy state in the vendor tool.",
                      uri=uri)
    return result("PWR-01", "PSUs", Status.PASS, evidence, uri=uri)


def pwr_02(snap: dict, profile: dict):
    power = snap.get("power") or {}
    watts = power.get("power_watts")
    if watts is None:
        return skip("PWR-02", "Power draw", "no power consumption reported")
    exp = profile["expected"]["power"]
    if exp["min_watts"] <= watts <= exp["max_watts"]:
        return result("PWR-02", "Power draw", Status.PASS,
                      f"{watts} W within expected "
                      f"{exp['min_watts']}-{exp['max_watts']} W")
    return result("PWR-02", "Power draw", Status.WARN,
                  f"{watts} W outside expected "
                  f"{exp['min_watts']}-{exp['max_watts']} W",
                  "Abnormal draw at idle can indicate a stuck fan, "
                  "mis-seated component or wrong PSU rating; correlate "
                  "with THM checks.")
