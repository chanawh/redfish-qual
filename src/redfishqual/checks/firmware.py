"""FW-01 firmware vs baseline.

Matching is token-based, not substring-based: ids and names are split
on non-alphanumerics and camelCase boundaries, lowercased, and matched
as whole tokens against the component's alias list, so "nic" does not
match "Electronics". Purely numeric suffixes are stripped from tokens
(NIC1, NIC2 -> nic), so every member of a component family is found.
All matches are evaluated: a component passes only when every match
meets the minimum.
"""

from __future__ import annotations

import re

from ..models import Status, version_at_least
from .common import result, skip

ALIASES = {
    "bios": ("bios", "uefi"),
    "bmc": ("bmc", "idrac", "ilo", "xcc", "manager"),
    "nic": ("nic", "ethernet", "connectx", "network", "cx"),
}

_CAMEL_LOWER = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_CAMEL_ACRONYM = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^A-Za-z0-9]+")
_TRAILING_DIGITS = re.compile(r"\d+$")


def tokenize(text: str) -> set[str]:
    """Whole-token families, e.g. 'NIC.Slot.1-1' -> {'nic', 'slot'}.

    Each alphanumeric segment contributes its own family plus its
    camelCase parts, so "ConnectX" yields both "connectx" and
    "connect"/"x", and "SystemBIOS" yields "bios".
    """
    tokens: set[str] = set()
    for segment in _NON_ALNUM.split(text or ""):
        if not segment:
            continue
        family = _TRAILING_DIGITS.sub("", segment.lower())
        if family:
            tokens.add(family)
        spaced = _CAMEL_ACRONYM.sub(" ", _CAMEL_LOWER.sub(" ", segment))
        for part in spaced.split():
            part_family = _TRAILING_DIGITS.sub("", part.lower())
            if part_family:
                tokens.add(part_family)
    return tokens


def _matches(entry: dict, aliases) -> bool:
    entry_tokens = tokenize(entry.get("id", "")) | tokenize(
        entry.get("name", ""))
    alias_tokens: set[str] = set()
    for alias in aliases:
        alias_tokens |= tokenize(alias)
    return bool(entry_tokens & alias_tokens)


def fw_01(snap: dict, baseline: dict):
    firmware = snap.get("firmware") or []
    if not baseline:
        return skip("FW-01", "Firmware vs baseline",
                    "no firmware baseline supplied")
    if not firmware:
        return skip("FW-01", "Firmware vs baseline",
                    "no FirmwareInventory collected")
    failures, warnings, oks = [], [], []
    for comp, spec in sorted(baseline.items()):
        if isinstance(spec, dict):
            minimum = spec.get("min_version", "")
            aliases = spec.get("match") or ALIASES.get(comp, (comp,))
        else:  # tolerate plain {component: min_version} dicts
            minimum, aliases = str(spec), ALIASES.get(comp, (comp,))
        matches = [fw for fw in firmware if _matches(fw, aliases)]
        if not matches:
            warnings.append(f"{comp}: not reported in FirmwareInventory")
            continue
        for fw in matches:
            label = fw.get("id") or fw.get("name") or comp
            version = (fw.get("version") or "").strip()
            if not version:
                warnings.append(f"{comp} {label}: version not reported")
            elif version_at_least(version, minimum):
                oks.append(f"{comp} {label} {version} >= {minimum}")
            else:
                failures.append(
                    f"{comp} {label} {version} < minimum {minimum}")
    uri = firmware[0]["uri"] if firmware else ""
    if failures:
        return result("FW-01", "Firmware vs baseline", Status.FAIL,
                      "; ".join(failures + warnings + oks),
                      "Update every flagged component to the baseline "
                      "(or newer) before onboarding; re-run to verify.",
                      uri=uri)
    if warnings:
        return result("FW-01", "Firmware vs baseline", Status.WARN,
                      "; ".join(warnings + oks),
                      "Confirm the unreported component's version via "
                      "the vendor tool and record it in the ticket.",
                      uri=uri)
    return result("FW-01", "Firmware vs baseline", Status.PASS,
                  "; ".join(oks), uri=uri)
