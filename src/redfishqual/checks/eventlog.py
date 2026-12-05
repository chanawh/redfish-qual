"""SEL-01, SEL-02: event-log severity and repeated events.

Window logic: onboarding counts entries inside the lookback window
(default 7 days before `now`); post-repair mode counts only entries at
or after the repair time.

Entries are classified as in_window, before_window, future, or
unparseable. Future-dated and unparseable entries are counted
conservatively (in-window): a future timestamp is evidence the BMC
clock is wrong, not a reason to ignore the event. When the BMC clock
skew (BMC-01's measurement) exceeds the window length, timestamps
cannot be trusted to place entries at all, so before-window entries
are counted too and the evidence says so. Normal in-window /
out-of-window behavior is unchanged when the clock is sane.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from ..models import Status, parse_iso
from .common import result, skip


def classify_entries(entries: list[dict], now: datetime,
                     lookback_days: int, since: datetime | None = None,
                     skew_s: float | None = None,
                     tolerance_s: float = 300):
    """Return (effective_entries, counts, clock_note).

    counts: {"in_window", "before_window", "future", "unparseable"}.
    effective_entries is what the checks evaluate: in-window +
    future + unparseable, plus before-window entries when the BMC
    clock skew exceeds the window length.
    """
    start = since if since is not None else now - timedelta(days=lookback_days)
    window_len_s = max((now - start).total_seconds(), 0)
    clock_unreliable = skew_s is not None and skew_s > window_len_s
    effective: list[dict] = []
    counts = {"in_window": 0, "before_window": 0, "future": 0,
              "unparseable": 0}
    for e in entries:
        ts = parse_iso(e.get("created", ""))
        if ts is None:
            counts["unparseable"] += 1
            effective.append(e)
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if ts > now:
            counts["future"] += 1
            effective.append(e)
        elif ts >= start:
            counts["in_window"] += 1
            effective.append(e)
        else:
            counts["before_window"] += 1
            if clock_unreliable:
                effective.append(e)
    notes = []
    if counts["future"]:
        notes.append(
            f"{counts['future']} entr(ies) dated in the future "
            "(BMC clock ahead) counted")
    if clock_unreliable:
        note = (f"BMC clock is off by {int(skew_s)}s; timestamps may "
                "be unreliable, entries before the window counted")
        if since is not None:
            note += "; repair-time comparison may be unreliable"
        notes.append(note)
    elif skew_s is not None and skew_s > tolerance_s:
        notes.append(
            f"BMC clock is off by {int(skew_s)}s; timestamps may be "
            "unreliable")
    if counts["unparseable"]:
        notes.append(
            f"{counts['unparseable']} entr(ies) with unparseable "
            "timestamps counted")
    return effective, counts, "; ".join(notes)


def window_entries(entries: list[dict], now: datetime,
                   lookback_days: int, since: datetime | None = None):
    """Backward-compatible wrapper: (effective_entries, unparseable)."""
    effective, counts, _ = classify_entries(entries, now, lookback_days,
                                            since)
    return effective, counts["unparseable"]


def _window_label(ctx: dict, profile: dict) -> str:
    if ctx.get("sel_since") is not None:
        return f"since repair time {ctx['sel_since'].strftime('%Y-%m-%dT%H:%M:%SZ')}"
    return f"last {profile['thresholds']['sel_lookback_days']} days"


def _classify(snap: dict, profile: dict, ctx: dict):
    th = profile["thresholds"]
    return classify_entries(
        snap["sel_entries"], ctx["now"], th["sel_lookback_days"],
        ctx.get("sel_since"), skew_s=ctx.get("bmc_clock_skew_s"),
        tolerance_s=th.get("bmc_clock_tolerance_s", 300))


def _counts_note(counts: dict, clock_note: str) -> str:
    text = (f"window: {counts['in_window']} in, "
            f"{counts['before_window']} before, {counts['future']} "
            f"future, {counts['unparseable']} unparseable")
    return f"{text}; {clock_note}" if clock_note else text


def sel_01(snap: dict, profile: dict, ctx: dict):
    entries = snap.get("sel_entries")
    if entries is None:
        return skip("SEL-01", "Event log severity", "no SEL collected")
    if not entries and any("LogServices" in m for m in snap.get("missing", [])):
        return skip("SEL-01", "Event log severity",
                    "no LogServices entries exposed by this BMC")
    th = profile["thresholds"]
    window, counts, clock_note = _classify(snap, profile, ctx)
    ignore = set(th.get("sel_ignore_message_ids") or [])
    critical = [e for e in window
                if e["severity"] == "Critical"
                and e["message_id"] not in ignore]
    label = _window_label(ctx, profile)
    note = _counts_note(counts, clock_note)
    if critical:
        first = critical[0]
        return result(
            "SEL-01", "Event log severity", Status.FAIL,
            f"{len(critical)} Critical entr(ies) {label}; first: "
            f"{first['message_id']} '{first['message']}' "
            f"at {first['created']} ({note})",
            "Root-cause the Critical event before onboarding; attach "
            "this report to the vendor ticket with the SEL extract.",
            uri=first["uri"])
    return result("SEL-01", "Event log severity", Status.PASS,
                  f"No Critical entries {label} "
                  f"({len(window)} entries counted; {note})")


def sel_02(snap: dict, profile: dict, ctx: dict):
    entries = snap.get("sel_entries")
    if entries is None:
        return skip("SEL-02", "Repeated events", "no SEL collected")
    if not entries and any("LogServices" in m for m in snap.get("missing", [])):
        return skip("SEL-02", "Repeated events",
                    "no LogServices entries exposed by this BMC")
    th = profile["thresholds"]
    window, counts, clock_note = _classify(snap, profile, ctx)
    ignore = set(th.get("sel_ignore_message_ids") or [])
    counts_by_id = Counter(e["message_id"] for e in window
                           if e["message_id"]
                           and e["message_id"] not in ignore)
    limit = th["sel_repeat_limit"]
    floods = {mid: n for mid, n in counts_by_id.items() if n > limit}
    label = _window_label(ctx, profile)
    note = _counts_note(counts, clock_note)
    if floods:
        detail = ", ".join(f"{mid} x{n}" for mid, n in
                           sorted(floods.items(), key=lambda kv: -kv[1]))
        return result("SEL-02", "Repeated events", Status.WARN,
                      f"Repeated MessageIds {label} (limit {limit}): "
                      f"{detail} ({note})",
                      "A repeating event usually means an intermittent "
                      "fault (flapping link, marginal DIMM, thermal "
                      "cycling); correlate timestamps before closing.")
    return result("SEL-02", "Repeated events", Status.PASS,
                  f"No MessageId repeats more than {limit}x {label} "
                  f"({note})")
