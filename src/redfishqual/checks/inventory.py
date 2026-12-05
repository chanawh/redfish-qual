"""INV-01..04: CPU, memory, storage, NICs vs the expected profile."""

from __future__ import annotations

from ..models import Status
from .common import result, skip


def inv_01(snap: dict, profile: dict):
    procs = snap.get("processors") or []
    exp = profile["expected"]["cpu"]
    if not procs:
        return skip("INV-01", "CPU inventory", "no Processor resources collected")
    # Real BMCs list empty sockets (State Absent) and accelerators
    # (ProcessorType GPU/FPGA) in the same collection. Count only
    # populated CPUs; note the rest instead of failing on them.
    cpus = [p for p in procs
            if p.get("processor_type", "") in ("", "CPU")
            and p.get("state") != "Absent"]
    absent = [p for p in procs if p.get("state") == "Absent"]
    accelerators = [p for p in procs
                    if p.get("processor_type", "") not in ("", "CPU")
                    and p.get("state") != "Absent"]
    models = [p["model"] for p in cpus if p.get("model")]
    problems = []
    if len(cpus) != exp["count"]:
        problems.append(f"populated CPU count {len(cpus)} != expected "
                        f"{exp['count']}")
    needle = (exp.get("model_contains") or "").lower()
    if needle and not any(needle in m.lower() for m in models):
        problems.append(f"no CPU model contains '{exp['model_contains']}' "
                        f"(found: {'; '.join(models) or 'none reported'})")
    bad = [p for p in cpus if p["health"] == "Critical"]
    if bad:
        problems.append(f"{len(bad)} CPU(s) Critical: "
                        + ", ".join(p['id'] for p in bad))
    warnings = [f"{p['id']} Warning" for p in cpus
                if p["health"] == "Warning"]
    evidence = f"{len(cpus)} populated CPU(s): " \
               f"{'; '.join(models) or 'model not reported'}"
    if absent:
        evidence += f"; {len(absent)} absent socket(s) ignored"
    if accelerators:
        evidence += ("; accelerators present: "
                     + ", ".join(p["id"] for p in accelerators))
    if problems:
        return result("INV-01", "CPU inventory", Status.FAIL,
                      evidence + " | " + "; ".join(problems),
                      "Wrong CPU population vs order: hold onboarding and "
                      "raise a vendor ticket with this report.",
                      uri=procs[0]["uri"])
    if warnings:
        return result("INV-01", "CPU inventory", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Check thermal readings and MCE/machine-check "
                      "events in the SEL for the flagged CPU; schedule "
                      "replacement if errors repeat.",
                      uri=procs[0]["uri"])
    return result("INV-01", "CPU inventory", Status.PASS, evidence,
                  uri=procs[0]["uri"])


def inv_02(snap: dict, profile: dict):
    mem = snap.get("memory") or []
    exp = profile["expected"]["memory"]
    if not mem:
        return skip("INV-02", "Memory inventory", "no Memory resources collected")
    # Empty slots appear as State Absent; they are not populated DIMMs.
    present = [m for m in mem if m.get("state") != "Absent"]
    absent = [m for m in mem if m.get("state") == "Absent"]
    total_gib = sum(m.get("capacity_mib", 0) for m in present) / 1024
    problems, warnings = [], []
    if len(present) != exp["dimm_count"]:
        problems.append(f"populated DIMM count {len(present)} != expected "
                        f"{exp['dimm_count']}")
    if abs(total_gib - exp["total_gib"]) > 1:
        problems.append(f"total {total_gib:.0f} GiB != expected "
                        f"{exp['total_gib']} GiB")
    for m in present:
        if m["health"] == "Critical" or m["state"] not in ("Enabled", ""):
            problems.append(f"{m['id']} health={m['health'] or '?'}, "
                            f"state={m['state'] or '?'}")
        elif m["health"] == "Warning":
            warnings.append(f"{m['id']} Warning")
    evidence = f"{len(present)} populated DIMMs, {total_gib:.0f} GiB total"
    if absent:
        evidence += f"; {len(absent)} empty slot(s) ignored"
    if problems:
        return result("INV-02", "Memory inventory", Status.FAIL,
                      evidence + " | " + "; ".join(problems),
                      "Reseat/replace the flagged DIMM, then re-run; a "
                      "missing DIMM after repair means the slot or CPU "
                      "channel needs vendor investigation.",
                      uri=mem[0]["uri"])
    if warnings:
        return result("INV-02", "Memory inventory", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Monitor correctable-error counts; schedule DIMM "
                      "replacement at next maintenance window.",
                      uri=mem[0]["uri"])
    return result("INV-02", "Memory inventory", Status.PASS, evidence,
                  uri=mem[0]["uri"])


def inv_03(snap: dict, profile: dict):
    drives = snap.get("drives") or []
    exp = profile["expected"]["storage"]
    if not drives:
        return skip("INV-03", "Storage inventory", "no Drive resources collected")
    present = [d for d in drives if d.get("state") != "Absent"]
    total_gib = sum(d.get("capacity_bytes", 0) for d in present) / (1024 ** 3)
    problems = []
    if len(present) != exp["drive_count"]:
        problems.append(f"populated drive count {len(present)} != expected "
                        f"{exp['drive_count']}")
    if exp.get("min_total_gib") and total_gib < exp["min_total_gib"]:
        problems.append(f"total {total_gib:.0f} GiB < minimum "
                        f"{exp['min_total_gib']} GiB")
    warnings = []
    min_life = exp.get("min_life_percent") or 0
    for d in present:
        if d["health"] == "Critical" or d["state"] not in ("Enabled", ""):
            problems.append(f"{d['id']} health={d['health'] or '?'}, "
                            f"state={d['state'] or '?'}")
        elif d["health"] == "Warning":
            warnings.append(f"{d['id']} Warning")
        life = d.get("life_percent")
        if min_life and isinstance(life, (int, float)) and life < min_life:
            warnings.append(
                f"{d['id']} media life {life:g}% < minimum {min_life:g}%")
    evidence = f"{len(present)} populated drives, {total_gib:.0f} GiB total"
    if problems:
        return result("INV-03", "Storage inventory", Status.FAIL,
                      evidence + " | " + "; ".join(problems),
                      "Replace the failed drive and verify rebuild before "
                      "onboarding.", uri=drives[0]["uri"])
    if warnings:
        return result("INV-03", "Storage inventory", Status.WARN,
                      evidence + " | " + "; ".join(warnings),
                      "Check predicted-failure and media-life attributes "
                      "on the flagged drive; schedule replacement before "
                      "it becomes a failure.", uri=drives[0]["uri"])
    return result("INV-03", "Storage inventory", Status.PASS, evidence,
                  uri=drives[0]["uri"])


def inv_04(snap: dict, profile: dict):
    nics = snap.get("nics") or []
    exp = profile["expected"]["nic"]
    if not nics:
        return skip("INV-04", "NIC inventory",
                    "no EthernetInterfaces collected")
    up = [n for n in nics if n["link_status"] == "LinkUp"]
    problems = []
    if len(nics) < exp["count"]:
        problems.append(f"interface count {len(nics)} < expected {exp['count']}")
    if len(up) < exp.get("link_up_min", 1):
        problems.append(f"only {len(up)} link(s) up, need "
                        f"{exp.get('link_up_min', 1)}")
    evidence = (f"{len(nics)} interfaces, {len(up)} LinkUp: "
                + ", ".join(f"{n['id']}={n['link_status'] or '?'}" for n in nics))
    if problems:
        return result("INV-04", "NIC inventory", Status.FAIL,
                      evidence + " | " + "; ".join(problems),
                      "Check cabling/switch port and NIC seating; verify "
                      "link before imaging the host.", uri=nics[0]["uri"])
    return result("INV-04", "NIC inventory", Status.PASS, evidence,
                  uri=nics[0]["uri"])
