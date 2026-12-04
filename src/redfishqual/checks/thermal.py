"""THM-01, THM-02: temperatures and fans (legacy + subsystem schemas)."""

from __future__ import annotations

from ..models import Status
from .common import result, skip


def thm_01(snap: dict, profile: dict):
    thermal = snap.get("thermal") or {}
    if thermal.get("schema") == "missing":
        return skip("THM-01", "Temperatures",
                    "no Thermal/ThermalSubsystem resource on Chassis")
    temps = thermal.get("temperatures") or []
    if not temps:
        return skip("THM-01", "Temperatures",
                    "thermal resource present but no temperature sensors")
    margin = profile["thresholds"]["temp_margin_c"]
    failures, warnings, hottest = [], [], None
    for t in temps:
        reading, critical = t.get("reading_c"), t.get("upper_critical_c")
        if reading is None:
            warnings.append(f"{t['name']}: null reading")
            continue
        if hottest is None or reading > hottest[1]:
            hottest = (t["name"], reading, critical)
        if critical is not None:
            if reading >= critical:
                failures.append(f"{t['name']} {reading}C >= critical "
                                f"{critical}C")
            elif reading > critical - margin:
                warnings.append(f"{t['name']} {reading}C within {margin}C "
                                f"of critical {critical}C")
        if t.get("health") == "Critical":
            failures.append(f"{t['name']} sensor health Critical")
    evidence = (f"{len(temps)} sensors ({thermal['schema']} schema); "
                f"hottest {hottest[0]} {hottest[1]}C"
                + (f" (critical {hottest[2]}C)" if hottest[2] else "")
                if hottest else f"{len(temps)} sensors, no readings")
    uri = temps[0]["uri"]
    if failures:
        return result("THM-01", "Temperatures", Status.FAIL,
                      evidence + " | " + "; ".join(failures),
                      "Do not onboard: check airflow, fan operation and "
                      "heatsink seating; a sensor at critical under no "
                      "load points to a cooling fault, not workload.",
                      uri=uri)
    if warnings:
        return result("THM-01", "Temperatures", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Watch under load; a null reading usually means a "
                      "failed sensor or BMC firmware issue.",
                      uri=uri)
    return result("THM-01", "Temperatures", Status.PASS, evidence, uri=uri)


def thm_02(snap: dict, profile: dict):
    thermal = snap.get("thermal") or {}
    if thermal.get("schema") == "missing":
        return skip("THM-02", "Fans",
                    "no Thermal/ThermalSubsystem resource on Chassis")
    fans = [f for f in (thermal.get("fans") or [])
            if f.get("state") != "Absent"]
    min_count = profile["expected"]["fans"]["min_count"]
    if not fans:
        return skip("THM-02", "Fans", "thermal resource present but no fans")
    failures, warnings = [], []
    if len(fans) < min_count:
        failures.append(f"populated fan count {len(fans)} < minimum {min_count}")
    for f in fans:
        if f.get("speed") == 0:
            failures.append(f"{f['name']} at 0 {f['unit']}")
        elif f.get("speed") is None:
            warnings.append(f"{f['name']}: no speed reading")
        if f.get("health") == "Critical":
            failures.append(f"{f['name']} health Critical")
        elif f.get("health") == "Warning":
            warnings.append(f"{f['name']} health Warning")
    by_unit: dict[str, list] = {}
    for f in fans:
        if f.get("speed") is not None:
            by_unit.setdefault(f["unit"], []).append(f["speed"])
    if by_unit:
        parts = [f"{min(v)}-{max(v)} {unit}" for unit, v in by_unit.items()]
        evidence = f"{len(fans)} fans, speeds " + ", ".join(parts)
    else:
        evidence = f"{len(fans)} fans, no speed readings"
    uri = fans[0]["uri"]
    if failures:
        return result("THM-02", "Fans", Status.FAIL,
                      evidence + " | " + "; ".join(failures),
                      "Replace/reseat the stopped fan; verify the "
                      "replacement spins up and temperatures recover.",
                      uri=uri)
    if warnings:
        return result("THM-02", "Fans", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Monitor; a missing speed reading can precede fan "
                      "failure.", uri=uri)
    return result("THM-02", "Fans", Status.PASS, evidence, uri=uri)
