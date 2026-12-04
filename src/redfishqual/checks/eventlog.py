"""SEL-01, SEL-02: event-log severity and repeated events.

Window logic: onboarding counts entries inside the lookback window
(default 7 days before `now`); post-repair mode counts only entries at
or after the repair time. Entries with unparseable timestamps are
counted conservatively (in-window) and flagged in the evidence.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from ..models import Status, parse_iso
from .common import result, skip


def window_entries(entries: list[dict], now: datetime,
                   lookback_days: int, since: datetime | None = None):
    """Return (in_window_entries, unparseable_count)."""
    start = since if since is not None else now - timedelta(days=lookback_days)
    in_window, unparseable = [], 0
    for e in entries:
        ts = parse_iso(e.get("created", ""))
        if ts is None:
            unparseable += 1
            in_window.append(e)
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if start <= ts <= now:
            in_window.append(e)
    return in_window, unparseable


def _window_label(ctx: dict, profile: dict) -> str:
    if ctx.get("sel_since") is not None:
        return f"since repair time {ctx['sel_since'].strftime('%Y-%m-%dT%H:%M:%SZ')}"
    return f"last {profile['thresholds']['sel_lookback_days']} days"


def sel_01(snap: dict, profile: dict, ctx: dict):
    entries = snap.get("sel_entries")
    if entries is None:
        return skip("SEL-01", "Event log severity", "no SEL collected")
    if not entries and any("LogServices" in m for m in snap.get("missing", [])):
        return skip("SEL-01", "Event log severity",
                    "no LogServices entries exposed by this BMC")
    th = profile["thresholds"]
    window, unparseable = window_entries(
        entries, ctx["now"], th["sel_lookback_days"], ctx.get("sel_since"))
    ignore = set(th.get("sel_ignore_message_ids") or [])
    critical = [e for e in window
                if e["severity"] == "Critical"
                and e["message_id"] not in ignore]
    label = _window_label(ctx, profile)
    note = f"; {unparseable} entr(ies) with unparseable timestamps counted" \
        if unparseable else ""
    if critical:
        first = critical[0]
        return result(
            "SEL-01", "Event log severity", Status.FAIL,
            f"{len(critical)} Critical entr(ies) {label}; first: "
            f"{first['message_id']} '{first['message']}' "
            f"at {first['created']}{note}",
            "Root-cause the Critical event before onboarding; attach "
            "this report to the vendor ticket with the SEL extract.",
            uri=first["uri"])
    return result("SEL-01", "Event log severity", Status.PASS,
                  f"No Critical entries {label} "
                  f"({len(window)} entries in window){note}")


def sel_02(snap: dict, profile: dict, ctx: dict):
    entries = snap.get("sel_entries")
    if entries is None:
        return skip("SEL-02", "Repeated events", "no SEL collected")
    if not entries and any("LogServices" in m for m in snap.get("missing", [])):
        return skip("SEL-02", "Repeated events",
                    "no LogServices entries exposed by this BMC")
    th = profile["thresholds"]
    window, _ = window_entries(
        entries, ctx["now"], th["sel_lookback_days"], ctx.get("sel_since"))
    ignore = set(th.get("sel_ignore_message_ids") or [])
    counts = Counter(e["message_id"] for e in window
                     if e["message_id"] and e["message_id"] not in ignore)
    limit = th["sel_repeat_limit"]
    floods = {mid: n for mid, n in counts.items() if n > limit}
    label = _window_label(ctx, profile)
    if floods:
        detail = ", ".join(f"{mid} x{n}" for mid, n in
                           sorted(floods.items(), key=lambda kv: -kv[1]))
        return result("SEL-02", "Repeated events", Status.WARN,
                      f"Repeated MessageIds {label} (limit {limit}): {detail}",
                      "A repeating event usually means an intermittent "
                      "fault (flapping link, marginal DIMM, thermal "
                      "cycling); correlate timestamps before closing.")
    return result("SEL-02", "Repeated events", Status.PASS,
                  f"No MessageId repeats more than {limit}x {label}")
