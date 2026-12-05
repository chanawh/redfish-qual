"""End-to-end CLI tests: exit codes, post-repair flow, scorecard."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from redfishqual.cli import main

REPO = Path(__file__).resolve().parents[1]
PROFILE = str(REPO / "profiles/example-server.yaml")
BASELINE = str(REPO / "profiles/firmware-baseline.yaml")
NOW = "2026-12-04T12:00:00Z"


def _run(runner, url, out_dir, *extra):
    return runner.invoke(main, [
        "run", "--target", url, "--profile", PROFILE,
        "--firmware-baseline", BASELINE, "--out-dir", str(out_dir),
        "--now", NOW, *extra])


def test_cli_healthy_exit_1_http_auth_warning(serve, tmp_path):
    result = _run(CliRunner(), serve(), tmp_path / "out")
    assert result.exit_code == 1, result.output  # AUTH-01 HTTP warning only
    report = json.loads((tmp_path / "out/report.json").read_text())
    assert report["verdict"] == "WARN"
    assert report["counts"]["FAIL"] == 0
    assert (tmp_path / "out/report.md").exists()
    assert (tmp_path / "out/raw").is_dir()


def test_cli_failing_exit_2(serve, tmp_path):
    result = _run(CliRunner(), serve({"dimm_critical": True}),
                  tmp_path / "out")
    assert result.exit_code == 2, result.output
    report = json.loads((tmp_path / "out/report.json").read_text())
    assert report["verdict"] == "FAIL"


def test_cli_unreachable_exit_3(tmp_path):
    result = _subprocess_run("http://127.0.0.1:1", tmp_path / "out",
                             "--timeout", "1")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "TOOL ERROR" in result.stderr


# ---- Fix 2: exit-code contract (subprocess = real CLI entry) -----------

import subprocess
import sys


def _subprocess_run(url, out_dir, *extra, profile=PROFILE):
    return subprocess.run(
        [sys.executable, "-m", "redfishqual", "run", "--target", url,
         "--profile", profile, "--firmware-baseline", BASELINE,
         "--out-dir", str(out_dir), "--now", NOW, *extra],
        capture_output=True, text=True, timeout=60)


def test_bad_profile_cpu_scalar_exits_3_naming_key(serve, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: bad\nexpected:\n  cpu: 2\n")
    result = _subprocess_run(serve(), tmp_path / "out", profile=str(bad))
    assert result.returncode == 3, result.stdout + result.stderr
    assert "expected.cpu" in result.stderr
    assert "Traceback" not in result.stderr


def test_list_shaped_profile_exits_3(serve, tmp_path):
    bad = tmp_path / "list.yaml"
    bad.write_text("- just\n- a\n- list\n")
    result = _subprocess_run(serve(), tmp_path / "out", profile=str(bad))
    assert result.returncode == 3, result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_malformed_baseline_json_exits_3(serve, tmp_path):
    bad = tmp_path / "baseline.json"
    bad.write_text("{not json")
    result = _subprocess_run(serve(), tmp_path / "out",
                             "--mode", "post-repair",
                             "--baseline", str(bad),
                             "--repair-time", "2026-12-04T00:00:00Z")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_baseline_missing_checks_exits_3(serve, tmp_path):
    bad = tmp_path / "baseline.json"
    bad.write_text(json.dumps({"target": "http://x"}))
    result = _subprocess_run(serve(), tmp_path / "out",
                             "--mode", "post-repair",
                             "--baseline", str(bad),
                             "--repair-time", "2026-12-04T00:00:00Z")
    assert result.returncode == 3, result.stdout + result.stderr
    assert "checks" in result.stderr


def test_bad_repair_time_exits_3(serve, tmp_path):
    result = _subprocess_run(serve(), tmp_path / "out",
                             "--mode", "post-repair",
                             "--baseline", str(tmp_path / "nope.json"),
                             "--repair-time", "not-a-time")
    assert result.returncode == 3, result.stdout + result.stderr


def test_crashing_check_skips_and_exits_3(serve, tmp_path, monkeypatch):
    from redfishqual.checks import system as system_checks

    def boom(snap, ctx):
        raise RuntimeError("synthetic crash")

    monkeypatch.setattr(system_checks, "sys_01", boom)
    result = _run(CliRunner(), serve(), tmp_path / "out")
    assert result.exit_code == 3, result.output
    report = json.loads((tmp_path / "out/report.json").read_text())
    sys01 = next(c for c in report["checks"] if c["check_id"] == "SYS-01")
    assert sys01["status"] == "SKIP"
    assert "Check crashed: RuntimeError" in sys01["evidence"]
    assert report["tool_errors"]


def test_cli_session_auth_run(serve, tmp_path, monkeypatch):
    monkeypatch.setenv("REDFISH_PASSWORD", "s3cret")
    result = _run(CliRunner(), serve({"session_auth": True}),
                  tmp_path / "out", "--session-auth",
                  "--username", "admin")
    assert result.exit_code == 1, result.output  # WARN: HTTP transport
    report = json.loads((tmp_path / "out/report.json").read_text())
    assert report["verdict"] == "WARN"


def test_crashing_check_plus_real_fail_exits_2(serve, tmp_path, monkeypatch):
    from redfishqual.checks import system as system_checks

    def boom(snap, ctx):
        raise RuntimeError("synthetic crash")

    monkeypatch.setattr(system_checks, "sys_01", boom)
    result = _run(CliRunner(), serve({"dimm_critical": True}),
                  tmp_path / "out")
    assert result.exit_code == 2, result.output


def test_cli_post_repair_verifies_fix(serve, tmp_path):
    runner = CliRunner()
    before = _run(runner, serve({"dimm_critical": True, "sel_critical": True}),
                  tmp_path / "before")
    assert before.exit_code == 2
    # Repaired host: DIMM replaced; the pre-repair Critical SEL entry is
    # still in the log but predates --repair-time, so it must not fail.
    after = _run(runner, serve({"sel_critical": True}), tmp_path / "after",
                 "--mode", "post-repair",
                 "--baseline", str(tmp_path / "before/report.json"),
                 "--repair-time", "2026-12-04T00:00:00Z")
    report = json.loads((tmp_path / "after/report.json").read_text())
    comp = report["comparison"]
    fixed = {e["check_id"] for e in comp["fixed"]}
    assert {"INV-02", "SEL-01"} <= fixed
    assert comp["still_failing"] == []
    assert comp["regressions"] == []
    # AUTH-01 HTTP warning predates the repair and is unchanged: carried.
    assert {e["check_id"] for e in comp["carried_warnings"]} == {"AUTH-01"}
    assert after.exit_code in (0, 1)  # AUTH-01 HTTP warning may remain


def test_cli_post_repair_regression_fails(serve, tmp_path):
    runner = CliRunner()
    _run(runner, serve(), tmp_path / "before")
    after = _run(runner, serve({"fan_zero": True}), tmp_path / "after",
                 "--mode", "post-repair",
                 "--baseline", str(tmp_path / "before/report.json"),
                 "--repair-time", "2026-12-04T00:00:00Z")
    assert after.exit_code == 2
    report = json.loads((tmp_path / "after/report.json").read_text())
    assert report["comparison"]["regressions"][0]["check_id"] == "THM-02"


def test_cli_scorecard(serve, tmp_path):
    runner = CliRunner()
    _run(runner, serve({"dimm_critical": True}), tmp_path / "reports/a")
    _run(runner, serve(), tmp_path / "reports/b")
    result = runner.invoke(main, ["scorecard", "--reports",
                                  str(tmp_path / "reports")])
    assert result.exit_code == 0, result.output
    assert "INV-02" in result.output
    assert "Provider scorecard" in result.output
