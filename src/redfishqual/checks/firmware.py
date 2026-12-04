"""FW-01: firmware versions vs the baseline (numeric version compare)."""

from __future__ import annotations

from ..models import Status, version_at_least
from .common import result, skip

ALIASES = {
    "bios": ("bios", "system bios", "uefi"),
    "bmc": ("bmc", "idrac", "ilo", "xcc", "manager"),
    "nic": ("nic", "network", "ethernet", "cx", "connectx"),
}


def _match(firmware: list[dict], component: str) -> dict | None:
    needles = ALIASES.get(component, (component,))
    for fw in firmware:
        hay = f"{fw.get('id', '')} {fw.get('name', '')}".lower()
        if any(n in hay for n in needles):
            return fw
    return None


def fw_01(snap: dict, baseline: dict):
    firmware = snap.get("firmware") or []
    if not baseline:
        return skip("FW-01", "Firmware vs baseline",
                    "no firmware baseline supplied")
    if not firmware:
        return skip("FW-01", "Firmware vs baseline",
                    "no FirmwareInventory collected")
    failures, warnings, oks = [], [], []
    for comp, minimum in baseline.items():
        fw = _match(firmware, comp)
        if fw is None:
            warnings.append(f"{comp}: not reported in FirmwareInventory")
            continue
        if version_at_least(fw["version"], minimum):
            oks.append(f"{comp} {fw['version']} >= {minimum}")
        else:
            failures.append(f"{comp} {fw['version']} < minimum {minimum}")
    uri = firmware[0]["uri"] if firmware else ""
    if failures:
        return result("FW-01", "Firmware vs baseline", Status.FAIL,
                      "; ".join(failures + oks),
                      "Update the flagged component to the baseline (or "
                      "newer) before onboarding; re-run to verify.",
                      uri=uri)
    if warnings:
        return result("FW-01", "Firmware vs baseline", Status.WARN,
                      "; ".join(oks + warnings),
                      "Confirm the unreported component's version via the "
                      "vendor tool and record it in the ticket.",
                      uri=uri)
    return result("FW-01", "Firmware vs baseline", Status.PASS,
                  "; ".join(oks), uri=uri)
