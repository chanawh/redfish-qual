"""CONN-01, AUTH-01, SYS-01, SYS-02."""

from __future__ import annotations

from ..models import Status
from .common import health_verdict, result, skip

DEFAULT_CREDENTIALS = {
    ("admin", "admin"), ("root", "root"), ("admin", "password"),
    ("ADMIN", "ADMIN"), ("root", "calvin"), ("administrator", "administrator"),
}


def conn_01(snap: dict, ctx: dict):
    version = snap.get("redfish_version", "")
    if version:
        return result("CONN-01", "Service root reachable", Status.PASS,
                      f"HTTP 200 from /redfish/v1/, RedfishVersion {version}",
                      uri="/redfish/v1/")
    return result("CONN-01", "Service root reachable", Status.WARN,
                  "Service root answered but reported no RedfishVersion",
                  "Check BMC firmware; version field is required by the spec.",
                  uri="/redfish/v1/")


def auth_01(snap: dict, ctx: dict):
    warnings = []
    if not ctx.get("uses_https"):
        warnings.append("plain HTTP (credentials and data unencrypted)")
    if ctx.get("default_credentials"):
        warnings.append("well-known default credentials in use")
    if ctx.get("auth_mode") == "anonymous":
        warnings.append("no credentials supplied; service answered anonymously")
    if warnings:
        return result("AUTH-01", "Authentication", Status.WARN,
                      "Authenticated session established; " + "; ".join(warnings),
                      "Use HTTPS and rotate default BMC credentials before onboarding.",
                      uri="/redfish/v1/")
    return result("AUTH-01", "Authentication", Status.PASS,
                  "Login succeeded over HTTPS with non-default credentials",
                  uri="/redfish/v1/")


def sys_01(snap: dict, ctx: dict):
    system = snap.get("system") or {}
    if not system:
        return skip("SYS-01", "System health", "no System resource collected")
    verdict = health_verdict(system.get("health", ""))
    evidence = (f"Health={system.get('health') or 'unknown'}, "
                f"State={system.get('state') or 'unknown'}")
    if verdict is Status.PASS and system.get("state") == "Enabled":
        return result("SYS-01", "System health", Status.PASS, evidence,
                      uri=system.get("uri", ""))
    if verdict is Status.FAIL or system.get("state") not in ("Enabled", ""):
        return result("SYS-01", "System health", Status.FAIL, evidence,
                      "Investigate the failing subsystem flagged in the SEL "
                      "before onboarding.", uri=system.get("uri", ""))
    return result("SYS-01", "System health", Status.WARN, evidence,
                  "Review warning-level subsystems in the SEL.",
                  uri=system.get("uri", ""))


def sys_02(snap: dict, ctx: dict, profile: dict):
    system = snap.get("system") or {}
    expected = profile["expected"]["power_state"]
    if not system or not system.get("power_state"):
        return skip("SYS-02", "Power state", "PowerState not reported")
    found = system["power_state"]
    if found == expected:
        return result("SYS-02", "Power state", Status.PASS,
                      f"PowerState={found} (expected {expected})",
                      uri=system.get("uri", ""))
    return result("SYS-02", "Power state", Status.FAIL,
                  f"PowerState={found} (expected {expected})",
                  "Power the host on via the BMC, then re-run qualification.",
                  uri=system.get("uri", ""))
