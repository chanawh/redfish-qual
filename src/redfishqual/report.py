"""Report rendering: rich console table, JSON, and markdown.

The markdown report is written to be attachable to a vendor ticket:
verdict first, evidence per check, resource URIs, remediation hints.
"""

from __future__ import annotations

import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .models import Report, Status

STATUS_STYLE = {
    Status.PASS: "green",
    Status.WARN: "yellow",
    Status.FAIL: "red",
    Status.SKIP: "dim",
}


def render_console(report: Report, console: Console | None = None) -> None:
    console = console or Console()
    console.print(f"[bold]redfish-qual[/bold] {report.tool_version}  "
                  f"target={report.target}  profile={report.profile_name}  "
                  f"mode={report.mode}")
    table = Table(show_lines=False, expand=True)
    table.add_column("Check", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Evidence")
    for c in report.checks:
        table.add_row(c.check_id,
                      f"[{STATUS_STYLE[c.status]}]{c.status.value}[/]",
                      c.evidence)
    console.print(table)
    counts = report.counts()
    style = {"PASS": "green", "WARN": "yellow", "FAIL": "red"}[report.verdict]
    console.print(f"[bold {style}]VERDICT: {report.verdict}[/]  "
                  f"({counts['PASS']} pass, {counts['WARN']} warn, "
                  f"{counts['FAIL']} fail, {counts['SKIP']} skip)  "
                  f"exit code {report.exit_code}")
    if report.request_count:
        console.print(f"Redfish requests made: {report.request_count}")
    for err in report.tool_errors:
        console.print(f"[red]TOOL ERROR[/] {err}")
    if report.comparison:
        comp = report.comparison
        console.print(f"Post-repair vs baseline "
                      f"({comp['baseline_generated_at']}, "
                      f"verdict {comp['baseline_verdict']}): "
                      f"{len(comp['fixed'])} fixed, "
                      f"{len(comp['regressions'])} regressions, "
                      f"{len(comp['still_failing'])} still failing, "
                      f"{len(comp.get('new_failures', []))} new failures, "
                      f"{len(comp.get('lost_coverage', []))} lost coverage")
        for d in comp["inventory_diffs"]:
            console.print(f"  inventory diff: {d}")


def render_markdown(report: Report) -> str:
    counts = report.counts()
    lines = [
        f"# Redfish Qualification Report — {report.verdict}",
        "",
        f"- **Target:** {report.target}",
        f"- **Profile:** {report.profile_name}",
        f"- **Mode:** {report.mode}",
        f"- **Generated:** {report.generated_at} (redfish-qual "
        f"{report.tool_version})",
        f"- **Result:** {counts['PASS']} pass, {counts['WARN']} warn, "
        f"{counts['FAIL']} fail, {counts['SKIP']} skip — exit code "
        f"{report.exit_code}",
        f"- **Redfish requests:** {report.request_count}",
        "",
        "| Check | Status | Evidence |",
        "|---|---|---|",
    ]
    for c in report.checks:
        ev = c.evidence.replace("|", "\\|")
        lines.append(f"| {c.check_id} {c.name} | {c.status.value} | {ev} |")
    lines += ["", "## Findings and remediation", ""]
    findings = [c for c in report.checks if c.status is not Status.PASS]
    if not findings:
        lines.append("No findings. All checks passed.")
    for c in findings:
        lines.append(f"### {c.check_id} {c.name} — {c.status.value}")
        lines.append(f"- Evidence: {c.evidence}")
        if c.uri:
            lines.append(f"- Resource: `{c.uri}`")
        if c.remediation:
            lines.append(f"- Next step: {c.remediation}")
        lines.append("")
    if report.tool_errors:
        lines += ["## Tool errors", "",
                  "These checks crashed and were not evaluated; the run "
                  "is incomplete (exit code 3 unless a check FAILed).", ""]
        for err in report.tool_errors:
            lines.append(f"- {err}")
        lines.append("")
    if report.comparison:
        comp = report.comparison
        lines += ["## Post-repair comparison", "",
                  f"Baseline: {comp['baseline_generated_at']} "
                  f"(verdict {comp['baseline_verdict']})", ""]
        for title, key in (("Fixed by the repair", "fixed"),
                           ("Regressions", "regressions"),
                           ("Still failing", "still_failing"),
                           ("New failures (no baseline verdict)",
                            "new_failures"),
                           ("Improved to warning", "improved_to_warn"),
                           ("New warnings (no baseline verdict)",
                            "new_warnings"),
                           ("Lost coverage (was checked, now SKIP)",
                            "lost_coverage"),
                           ("Carried warnings (unchanged, not repair scope)",
                            "carried_warnings")):
            lines.append(f"### {title}")
            if not comp.get(key):
                lines.append("- none")
            for e in comp.get(key, []):
                lines.append(f"- {e['check_id']} {e['name']}: "
                             f"{e['before']} -> {e['after']} — {e['evidence']}")
            lines.append("")
        lines.append("### Inventory differences")
        if not comp["inventory_diffs"]:
            lines.append("- none")
        for d in comp["inventory_diffs"]:
            lines.append(f"- {d}")
        lines.append("")
    snap = report.snapshot or {}
    system = snap.get("system") or {}
    lines += ["## Host summary", "",
              f"- System: {system.get('manufacturer', '?')} "
              f"{system.get('model', '?')} (serial "
              f"{system.get('serial', '?')})",
              f"- CPUs: {len(snap.get('processors') or [])}, DIMMs: "
              f"{len(snap.get('memory') or [])}, drives: "
              f"{len(snap.get('drives') or [])}, NICs: "
              f"{len(snap.get('nics') or [])}",
              f"- Thermal schema: {(snap.get('thermal') or {}).get('schema')}, "
              f"power schema: {(snap.get('power') or {}).get('schema')}",
              "",
              "Raw Redfish responses for every check are saved alongside "
              "this report in `raw/` as evidence.",
              ""]
    return "\n".join(lines)


def write_outputs(report: Report, out_dir: Path, raw: dict,
                  formats: set[str]) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    if "json" in formats:
        p = out_dir / "report.json"
        p.write_text(json.dumps(report.to_dict(), indent=2))
        written["json"] = p
    if "markdown" in formats:
        p = out_dir / "report.md"
        p.write_text(render_markdown(report))
        written["markdown"] = p
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(exist_ok=True)
    for uri, body in raw.items():
        name = uri.strip("/").replace("/", "__") or "root"
        (raw_dir / f"{name}.json").write_text(json.dumps(body, indent=2))
    written["raw_dir"] = raw_dir
    return written
