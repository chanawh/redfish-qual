#!/usr/bin/env python3
"""Demo driver: run redfish-qual against the DMTF Redfish Mockup Server.

Scenarios (outputs under evidence/demo/):
  1. dmtf-rackmount   - DMTF public-rackmount1 mockup, matched profile
  2. healthy          - fault-injection fixture, no faults
  3. failing          - DIMM critical + SEL critical + PSU failed + old BIOS
  4. post-repair      - scenario 3's host after repair (pre-repair SEL
                        entry still in the log; repair-time excludes it)
  5. scorecard        - aggregate of the demo reports

Requires the DMTF mockup server checkout (default /tmp/dmtf-mockup-server,
override with DMTF_SERVER_DIR). Run with the project venv python.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from conftest import build_mockup  # noqa: E402

DMTF_DIR = Path(os.environ.get("DMTF_SERVER_DIR", "/tmp/dmtf-mockup-server"))
PORT = 8322
NOW = "2026-12-04T12:00:00Z"
OUT = REPO / "evidence" / "demo"
QUAL = REPO / ".venv" / "bin" / "redfish-qual"
PY = REPO / ".venv" / "bin" / "python"


def start_server(mockdir: Path, short_form: bool = False):
    cmd = [str(PY), str(DMTF_DIR / "redfishMockupServer.py"),
           "-D", str(mockdir), "-p", str(PORT)]
    if short_form:
        cmd.append("-S")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=DMTF_DIR)
    for _ in range(50):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/redfish/v1/",
                                   timeout=1)
            return proc
        except Exception:
            time.sleep(0.2)
    proc.kill()
    raise RuntimeError(f"DMTF server did not start for {mockdir}")


def run_qual(name: str, profile: str, baseline: str, *extra) -> int:
    out_dir = OUT / name
    cmd = [str(QUAL), "run", "--target", f"http://127.0.0.1:{PORT}",
           "--profile", str(REPO / "profiles" / profile),
           "--firmware-baseline", str(REPO / "profiles" / baseline),
           "--out-dir", str(out_dir), "--now", NOW, *extra]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    (OUT / f"{name}.console.txt").write_text(proc.stdout + proc.stderr)
    print(f"[{name}] exit {proc.returncode}")
    print(proc.stdout)
    return proc.returncode


def scenario(name: str, mockdir: Path, profile: str, baseline: str,
             short_form: bool = False, *extra) -> int:
    server = start_server(mockdir, short_form)
    try:
        return run_qual(name, profile, baseline, *extra)
    finally:
        server.kill()
        server.wait()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    mockroot = OUT / "mockups"
    healthy = build_mockup(mockroot / "healthy", {})
    failing = build_mockup(mockroot / "failing", {
        "dimm_critical": True, "sel_critical": True,
        "psu_failed": True, "old_bios": True})
    repaired = build_mockup(mockroot / "repaired", {"sel_critical": True})

    codes = {}
    codes["dmtf-rackmount"] = scenario(
        "dmtf-rackmount", DMTF_DIR / "public-rackmount1",
        "dmtf-public-rackmount1.yaml", "dmtf-rackmount-baseline.yaml",
        short_form=True)
    codes["healthy"] = scenario("healthy", healthy, "example-server.yaml",
                                "firmware-baseline.yaml")
    codes["failing"] = scenario("failing", failing, "example-server.yaml",
                                "firmware-baseline.yaml")
    codes["post-repair"] = scenario(
        "post-repair", repaired, "example-server.yaml",
        "firmware-baseline.yaml", False,
        "--mode", "post-repair",
        "--baseline", str(OUT / "failing" / "report.json"),
        "--repair-time", "2026-12-04T00:00:00Z")

    proc = subprocess.run(
        [str(QUAL), "scorecard", "--reports", str(OUT),
         "--out", str(OUT / "scorecard.md")],
        capture_output=True, text=True)
    (OUT / "scorecard.console.txt").write_text(proc.stdout + proc.stderr)
    print(proc.stdout)
    print("exit codes:", codes)


if __name__ == "__main__":
    main()
