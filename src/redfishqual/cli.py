"""redfish-qual CLI.

Exit codes: 0 all pass, 1 warnings only, 2 any fail, 3 tool/connection
error. Credentials come from REDFISH_USERNAME / REDFISH_PASSWORD or an
interactive prompt; they are never written to reports.
"""

from __future__ import annotations

import getpass
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import click
import yaml

from . import __version__
from .checks import run_all_checks
from .checks.system import DEFAULT_CREDENTIALS
from .client import RedfishClient, ToolError
from .collector import Collector, public_snapshot
from .compare import compare_reports
from .models import Report, parse_iso, utcnow_iso
from .profiles import load_firmware_baseline, load_profile
from .report import render_console, write_outputs
from .scorecard import build_scorecard, load_reports, render_scorecard_markdown


@click.group()
@click.version_option(__version__)
def main():
    """Audit a server BMC over Redfish: onboarding and post-repair reports."""


@main.command()
@click.option("--target", required=True,
              help="BMC base URL, e.g. https://10.0.0.5 or http://127.0.0.1:8000")
@click.option("--profile", "profile_path", required=True,
              type=click.Path(exists=True), help="YAML expected-hardware profile")
@click.option("--firmware-baseline", type=click.Path(exists=True),
              help="YAML firmware minimum versions")
@click.option("--mode", type=click.Choice(["onboarding", "post-repair"]),
              default="onboarding")
@click.option("--baseline", type=click.Path(exists=True),
              help="Pre-repair report.json (required for post-repair mode)")
@click.option("--repair-time",
              help="ISO-8601 repair completion time; only SEL entries at/after "
                   "it count in post-repair mode")
@click.option("--out-dir", default="redfish-qual-out",
              help="Directory for report.json/report.md/raw evidence")
@click.option("--format", "formats", default="all",
              help="Comma list: console,json,markdown or all")
@click.option("--insecure", is_flag=True,
              help="Skip TLS verification (lab BMCs with self-signed certs)")
@click.option("--timeout", type=float, default=15.0)
@click.option("--no-expand", is_flag=True,
              help="Never use $expand (some BMCs misbehave with it)")
@click.option("--session-auth", is_flag=True,
              help="Use a Redfish session (X-Auth-Token) instead of "
                   "Basic auth; creates and deletes one session")
@click.option("--username", envvar="REDFISH_USERNAME",
              help="BMC username (or REDFISH_USERNAME)")
@click.option("--prompt-password", is_flag=True,
              help="Prompt for the BMC password instead of REDFISH_PASSWORD")
@click.option("--now", "now_override",
              help="Override 'now' (ISO-8601) for SEL/clock windows; testing aid")
def run(target, profile_path, firmware_baseline, mode, baseline,
        repair_time, out_dir, formats, insecure, timeout, no_expand,
        session_auth, username, prompt_password, now_override):
    """Run a qualification audit against TARGET."""
    if mode == "post-repair" and not baseline:
        raise click.UsageError("--baseline is required for post-repair mode")
    if mode == "post-repair" and not repair_time:
        raise click.UsageError("--repair-time is required for post-repair mode")

    profile = load_profile(profile_path)
    fw_baseline = load_firmware_baseline(firmware_baseline)
    password = os.environ.get("REDFISH_PASSWORD")
    if username and prompt_password:
        password = getpass.getpass("BMC password: ")
    now = parse_iso(now_override) if now_override else datetime.now(timezone.utc)
    if now is None:
        raise click.UsageError(f"Could not parse --now value: {now_override}")
    sel_since = parse_iso(repair_time) if repair_time else None
    if repair_time and sel_since is None:
        raise click.UsageError(f"Could not parse --repair-time: {repair_time}")

    if session_auth and not username:
        raise click.UsageError("--session-auth requires --username")
    client = RedfishClient(target, username=username, password=password,
                           verify_tls=not insecure, timeout=timeout,
                           use_expand=not no_expand,
                           session_auth=session_auth)
    if session_auth:
        client.create_session()  # ToolError -> entry() handler
    try:
        snap = Collector(client).collect()  # ToolError -> entry() handler
    finally:
        client.close()

    ctx = {
        "uses_https": client.uses_https,
        "auth_mode": "credentials" if username else "anonymous",
        "default_credentials": (username, password) in DEFAULT_CREDENTIALS,
        "now": now,
        "sel_since": sel_since if mode == "post-repair" else None,
    }
    checks, tool_errors = run_all_checks(snap, profile, fw_baseline, ctx)
    report = Report(
        target=target, profile_name=profile.get("name", ""),
        mode=mode, tool_version=__version__, generated_at=utcnow_iso(),
        checks=checks, snapshot=public_snapshot(snap),
        tool_errors=tool_errors, request_count=client.request_count,
    )
    if mode == "post-repair":
        baseline_data = json.loads(Path(baseline).read_text())
        if (not isinstance(baseline_data, dict)
                or "target" not in baseline_data
                or not isinstance(baseline_data.get("checks"), list)):
            raise ValueError(
                "baseline report must be a redfish-qual report.json "
                "containing 'target' and 'checks'")
        baseline_report = Report.from_dict(baseline_data)
        report.comparison = compare_reports(baseline_report, report)

    fmt_set = {"console", "json", "markdown"} if formats == "all" else {
        f.strip() for f in formats.split(",") if f.strip()}
    written = write_outputs(report, Path(out_dir), client.raw, fmt_set)
    if "console" in fmt_set:
        render_console(report)
    for kind in ("json", "markdown"):
        if kind in written:
            click.echo(f"{kind} report: {written[kind]}")
    click.echo(f"raw evidence: {written['raw_dir']}")
    sys.exit(report.exit_code)


@main.command()
@click.option("--reports", "reports_dir", required=True,
              type=click.Path(exists=True),
              help="Directory containing report.json files")
@click.option("--out", "out_path", help="Write markdown scorecard here")
def scorecard(reports_dir, out_path):
    """Aggregate qualification reports into a provider scorecard."""
    reports = load_reports(reports_dir)
    if not reports:
        click.echo("No report.json files found.", err=True)
        sys.exit(3)
    card = build_scorecard(reports)
    md = render_scorecard_markdown(card)
    click.echo(md)
    if out_path:
        Path(out_path).write_text(md)
        click.echo(f"scorecard written: {out_path}")


def entry() -> None:
    """Console entry point enforcing the exit-code contract.

    0 pass, 1 warn, 2 fail, 3 tool error. Bad input (profile,
    baseline, usage) is a tool error: it prints TOOL ERROR and exits
    3, never a traceback that looks like WARN (1) or a click usage
    error that looks like FAIL (2).
    """
    try:
        main(standalone_mode=False)
    except click.exceptions.Exit as exc:
        sys.exit(exc.exit_code)
    except SystemExit:
        raise
    except ToolError as exc:
        click.echo(f"TOOL ERROR ({exc.kind}): {exc.message}", err=True)
        sys.exit(3)
    except click.UsageError as exc:
        click.echo(f"TOOL ERROR (usage): {exc.format_message()}", err=True)
        sys.exit(3)
    except click.ClickException as exc:
        click.echo(f"TOOL ERROR (usage): {exc.format_message()}", err=True)
        sys.exit(3)
    except click.Abort:
        click.echo("TOOL ERROR (usage): aborted", err=True)
        sys.exit(3)
    except json.JSONDecodeError as exc:
        click.echo(f"TOOL ERROR (input): malformed JSON: {exc}", err=True)
        sys.exit(3)
    except yaml.YAMLError as exc:
        click.echo(f"TOOL ERROR (input): malformed YAML: {exc}", err=True)
        sys.exit(3)
    except ValueError as exc:
        click.echo(f"TOOL ERROR (input): {exc}", err=True)
        sys.exit(3)
    except OSError as exc:
        click.echo(f"TOOL ERROR (io): {exc}", err=True)
        sys.exit(3)


if __name__ == "__main__":
    entry()
