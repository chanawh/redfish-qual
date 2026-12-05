"""Run all qualification checks in spec order.

Each check is crash-isolated: an exception in one check becomes a SKIP
result ("Check crashed: ...") plus a tool-error record, so the run
completes and reports everything else. The exit code becomes 3 when a
check crashed and nothing FAILed (a real FAIL still wins with exit 2).
"""

from __future__ import annotations

from ..models import CheckResult, Status
from . import bmc, eventlog, firmware, inventory, power, system, thermal


def _safe(check_id: str, name: str, fn, errors: list[str]) -> CheckResult:
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - isolation is the point
        errors.append(f"{check_id}: {type(exc).__name__}: {exc}")
        return CheckResult(
            check_id, name, Status.SKIP,
            f"Check crashed: {type(exc).__name__}: {exc}",
            "Tool bug: re-run with the raw evidence attached to a bug "
            "report; treat this check as not evaluated.")


def run_all_checks(snap: dict, profile: dict, baseline: dict,
                   ctx: dict) -> tuple[list[CheckResult], list[str]]:
    """ctx: uses_https, auth_mode, default_credentials, now, sel_since.

    Returns (results, tool_errors).
    """
    errors: list[str] = []
    plan = [
        ("CONN-01", "Service root reachable",
         lambda: system.conn_01(snap, ctx)),
        ("AUTH-01", "Authentication", lambda: system.auth_01(snap, ctx)),
        ("SYS-01", "System health", lambda: system.sys_01(snap, ctx)),
        ("SYS-02", "Power state", lambda: system.sys_02(snap, ctx, profile)),
        ("INV-01", "CPU inventory", lambda: inventory.inv_01(snap, profile)),
        ("INV-02", "Memory inventory",
         lambda: inventory.inv_02(snap, profile)),
        ("INV-03", "Storage inventory",
         lambda: inventory.inv_03(snap, profile)),
        ("INV-04", "NIC inventory", lambda: inventory.inv_04(snap, profile)),
        ("FW-01", "Firmware vs baseline",
         lambda: firmware.fw_01(snap, baseline)),
        ("THM-01", "Temperatures", lambda: thermal.thm_01(snap, profile)),
        ("THM-02", "Fans", lambda: thermal.thm_02(snap, profile)),
        ("PWR-01", "PSUs", lambda: power.pwr_01(snap, profile)),
        ("PWR-02", "Power draw", lambda: power.pwr_02(snap, profile)),
        ("SEL-01", "Event log severity",
         lambda: eventlog.sel_01(snap, profile, ctx)),
        ("SEL-02", "Repeated events",
         lambda: eventlog.sel_02(snap, profile, ctx)),
        ("BMC-01", "BMC health", lambda: bmc.bmc_01(snap, profile, ctx)),
    ]
    return [_safe(cid, name, fn, errors) for cid, name, fn in plan], errors
