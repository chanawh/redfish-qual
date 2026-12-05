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
        "storage": {"drive_count": 4, "min_total_gib": 0,
                    "min_life_percent": 0},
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


NUMERIC_FIELDS = (
    "expected.cpu.count", "expected.memory.dimm_count",
    "expected.memory.total_gib", "expected.storage.drive_count",
    "expected.storage.min_total_gib", "expected.storage.min_life_percent",
    "expected.nic.count",
    "expected.nic.link_up_min", "expected.psu.count",
    "expected.fans.min_count", "expected.power.min_watts",
    "expected.power.max_watts", "thresholds.temp_margin_c",
    "thresholds.sel_lookback_days", "thresholds.sel_repeat_limit",
    "thresholds.bmc_clock_tolerance_s",
)
STRING_FIELDS = ("name", "expected.power_state", "expected.cpu.model_contains")


def _get(profile: dict, dotted: str):
    node = profile
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def validate_profile(profile: dict) -> dict:
    """Fail fast with a named key when a profile is structurally wrong.

    A bad profile is a tool error (exit 3), never a traceback that
    looks like WARN (exit 1).
    """
    def walk(defaults: dict, values: dict, prefix: str):
        for key, default in defaults.items():
            dotted = f"{prefix}{key}"
            if isinstance(default, dict):
                if not isinstance(values.get(key), dict):
                    raise ValueError(f"{dotted} must be a mapping")
                walk(default, values[key], dotted + ".")

    walk(DEFAULTS, profile, "")
    for dotted in NUMERIC_FIELDS:
        value = _get(profile, dotted)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{dotted} must be a number, got {value!r}")
    for dotted in STRING_FIELDS:
        value = _get(profile, dotted)
        if not isinstance(value, str):
            raise ValueError(f"{dotted} must be a string, got {value!r}")
    if not isinstance(_get(profile, "expected.psu.redundancy"), bool):
        raise ValueError("expected.psu.redundancy must be true or false")
    ignore = _get(profile, "thresholds.sel_ignore_message_ids")
    if not isinstance(ignore, list) or not all(
            isinstance(x, str) for x in ignore):
        raise ValueError(
            "thresholds.sel_ignore_message_ids must be a list of strings")
    return profile


def load_profile(path: str | Path) -> dict:
    data = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Profile {path} is not a YAML mapping")
    return validate_profile(_merge(DEFAULTS, data))


def load_firmware_baseline(path: str | Path | None) -> dict:
    """Return {component: {"min_version": str, "match": list | None}}.

    The baseline YAML may override the built-in match aliases per
    component:

        nic:
          min_version: "22.31.1014"
          match: ["connectx", "ethernet", "nic"]
    """
    if not path:
        return {}
    data = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"Firmware baseline {path} is not a YAML mapping")
    out: dict[str, dict] = {}
    for comp, spec in data.items():
        name = str(comp).lower()
        if isinstance(spec, dict):
            if "min_version" not in spec:
                raise ValueError(
                    f"firmware baseline entry '{comp}' has no min_version")
            match = spec.get("match")
            if match is not None and (
                    not isinstance(match, list)
                    or not all(isinstance(m, str) for m in match)):
                raise ValueError(
                    f"firmware baseline entry '{comp}': match must be "
                    "a list of strings")
            out[name] = {"min_version": str(spec["min_version"]),
                         "match": match}
        elif isinstance(spec, (str, int, float)):
            out[name] = {"min_version": str(spec), "match": None}
        else:
            raise ValueError(
                f"firmware baseline entry '{comp}' must be a mapping "
                "with min_version or a version string")
    return out
