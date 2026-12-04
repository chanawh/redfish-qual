"""YAML profile and firmware-baseline loading (spec section 7).

All thresholds and expected counts live in YAML, not code.
"""

from __future__ import annotations

from pathlib import Path

import yaml

DEFAULTS = {
    "name": "unnamed-profile",
    "expected": {
        "power_state": "On",
        "cpu": {"count": 2, "model_contains": ""},
        "memory": {"dimm_count": 32, "total_gib": 2048},
        "storage": {"drive_count": 4, "min_total_gib": 0},
        "nic": {"count": 2, "link_up_min": 1},
        "psu": {"count": 2, "redundancy": True},
        "fans": {"min_count": 4},
        "power": {"min_watts": 0, "max_watts": 100000},
    },
    "thresholds": {
        "temp_margin_c": 5,
        "sel_lookback_days": 7,
        "sel_repeat_limit": 3,
        "sel_ignore_message_ids": [],
        "bmc_clock_tolerance_s": 300,
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_profile(path: str | Path) -> dict:
    data = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Profile {path} is not a YAML mapping")
    return _merge(DEFAULTS, data)


def load_firmware_baseline(path: str | Path | None) -> dict:
    """Return {component: min_version} e.g. {'bios': '2.10.0'}."""
    if not path:
        return {}
    data = yaml.safe_load(Path(path).read_text()) or {}
    out: dict[str, str] = {}
    for comp, spec in data.items():
        if isinstance(spec, dict):
            out[str(comp).lower()] = str(spec.get("min_version", ""))
        else:
            out[str(comp).lower()] = str(spec)
    return out
