"""Run all qualification checks in spec order."""

from __future__ import annotations

from ..models import CheckResult
from . import bmc, eventlog, firmware, inventory, power, system, thermal


def run_all_checks(snap: dict, profile: dict, baseline: dict,
                   ctx: dict) -> list[CheckResult]:
    """ctx: uses_https, auth_mode, default_credentials, now, sel_since."""
    return [
        system.conn_01(snap, ctx),
        system.auth_01(snap, ctx),
        system.sys_01(snap, ctx),
        system.sys_02(snap, ctx, profile),
        inventory.inv_01(snap, profile),
        inventory.inv_02(snap, profile),
        inventory.inv_03(snap, profile),
        inventory.inv_04(snap, profile),
        firmware.fw_01(snap, baseline),
        thermal.thm_01(snap, profile),
        thermal.thm_02(snap, profile),
        power.pwr_01(snap, profile),
        power.pwr_02(snap, profile),
        eventlog.sel_01(snap, profile, ctx),
        eventlog.sel_02(snap, profile, ctx),
        bmc.bmc_01(snap, profile, ctx),
    ]
