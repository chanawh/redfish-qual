"""Unit tests: version comparison, profiles, SEL windows, compare, scorecard."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from redfishqual.checks.eventlog import window_entries
from redfishqual.compare import compare_reports
from redfishqual.models import CheckResult, Report, Status, version_at_least
from redfishqual.profiles import load_firmware_baseline, load_profile
from redfishqual.scorecard import build_scorecard

REPO = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def test_version_prerelease_ordering():
    # A pre-release never satisfies the same version's release minimum.
    assert not version_at_least("2.10.0-rc1", "2.10.0")
    assert version_at_least("2.10.0", "2.10.0-rc1")
    assert version_at_least("2.10.1-rc1", "2.10.0")
    assert version_at_least("v2.10.0", "2.10.0")
    assert version_at_least("7.00.00", "7.0.0")
    assert not version_at_least("2.10.0a", "2.10.0")
    assert not version_at_least("2.10.0-beta2", "2.10.0-rc1")
    assert version_at_least("2.10.0-rc2", "2.10.0-rc1")
    assert version_at_least("P79 v1.45", "P79 v1.40")
    assert not version_at_least("P79 v1.39", "P79 v1.40")


def test_version_numeric_not_string():
    assert version_at_least("2.10.0", "2.9.0")
    assert not version_at_least("2.9.0", "2.10.0")
    assert version_at_least("7.00.00", "7.0.0")
    assert version_at_least("22.31.1014", "22.31.1014")
    assert not version_at_least("22.31.999", "22.31.1014")
    assert version_at_least("3.0", "2.99.99")
    assert not version_at_least("", "1.0")


def test_profile_defaults_merge():
    profile = load_profile(REPO / "profiles/example-server.yaml")
    assert profile["name"] == "gpu-server-8x"
    assert profile["expected"]["memory"]["dimm_count"] == 32
    assert profile["thresholds"]["sel_lookback_days"] == 7


def test_firmware_baseline_load():
    baseline = load_firmware_baseline(REPO / "profiles/firmware-baseline.yaml")
    assert baseline == {
        "bios": {"min_version": "2.10.0", "match": None},
        "bmc": {"min_version": "7.00.00", "match": None},
        "nic": {"min_version": "22.31.1014", "match": None},
    }


def test_firmware_baseline_custom_match_honored(tmp_path):
    from redfishqual.checks.firmware import fw_01
    from redfishqual.models import Status

    baseline = {"nic": {"min_version": "22.31.1014",
                        "match": ["connectx"]}}
    snap = {"firmware": [
        {"id": "cx6", "name": "ConnectX-6 Firmware",
         "version": "22.31.1014", "uri": "/fw/cx6"},
        {"id": "nic1", "name": "NIC Firmware",
         "version": "1.0", "uri": "/fw/nic1"},
    ]}
    result = fw_01(snap, baseline)
    assert result.status is Status.PASS
    assert "cx6" in result.evidence


def test_firmware_tokenize():
    from redfishqual.checks.firmware import tokenize

    assert "nic" in tokenize("NIC.Slot.1-1")
    assert "nic" in tokenize("NIC1")
    assert "nic" not in tokenize("Electronics")
    assert "bios" in tokenize("SystemBIOS")
    assert "connectx" in tokenize("ConnectX-6")


def _entry(created, mid="X.1.0.Test", severity="OK"):
    return {"created": created, "message_id": mid, "severity": severity,
            "message": "", "uri": ""}


def test_sel_window_lookback():
    entries = [_entry("2026-12-03T00:00:00Z"), _entry("2026-11-20T00:00:00Z"),
               _entry("not-a-date")]
    window, unparseable = window_entries(entries, NOW, 7)
    assert len(window) == 2  # recent + unparseable (conservative)
    assert unparseable == 1


def test_sel_window_since_repair_time():
    entries = [_entry("2026-12-03T10:00:00Z"), _entry("2026-12-04T08:00:00Z")]
    since = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)
    window, _ = window_entries(entries, NOW, 7, since=since)
    assert len(window) == 1
    assert window[0]["created"].startswith("2026-12-04")


def _report(statuses: dict, snapshot=None, mode="onboarding"):
    checks = [CheckResult(cid, cid, Status(s), f"{cid} evidence")
              for cid, s in statuses.items()]
    return Report(target="http://bmc", profile_name="p", mode=mode,
                  tool_version="1.0.0", generated_at="2026-12-04T00:00:00Z",
                  checks=checks, snapshot=snapshot or {})


def test_compare_fixed_and_no_regression_passes():
    before = _report({"INV-02": "FAIL", "SEL-01": "FAIL", "THM-01": "PASS"})
    after = _report({"INV-02": "PASS", "SEL-01": "PASS", "THM-01": "PASS"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "PASS"
    assert {e["check_id"] for e in comp["fixed"]} == {"INV-02", "SEL-01"}
    assert comp["regressions"] == [] and comp["still_failing"] == []


def test_compare_regression_fails():
    before = _report({"INV-02": "FAIL", "THM-02": "PASS"})
    after = _report({"INV-02": "PASS", "THM-02": "FAIL"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "FAIL"
    assert comp["regressions"][0]["check_id"] == "THM-02"


def test_compare_still_failing_fails():
    before = _report({"INV-02": "FAIL"})
    after = _report({"INV-02": "FAIL"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "FAIL"
    assert comp["still_failing"][0]["check_id"] == "INV-02"


def test_compare_baseline_skip_current_fail_is_new_failure():
    # Spec repro: baseline {FW-01: SKIP, INV-02: FAIL},
    # current {FW-01: FAIL, INV-02: PASS} must not return PASS.
    before = _report({"FW-01": "SKIP", "INV-02": "FAIL"})
    after = _report({"FW-01": "FAIL", "INV-02": "PASS"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "FAIL"
    assert [e["check_id"] for e in comp["new_failures"]] == ["FW-01"]
    assert [e["check_id"] for e in comp["fixed"]] == ["INV-02"]


def test_compare_missing_from_baseline_current_fail_is_new_failure():
    before = _report({"INV-02": "FAIL"})
    after = _report({"INV-02": "PASS", "THM-01": "FAIL"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "FAIL"
    assert [e["check_id"] for e in comp["new_failures"]] == ["THM-01"]


def test_compare_baseline_skip_current_warn_is_new_warning():
    before = _report({"FW-01": "SKIP", "INV-02": "FAIL"})
    after = _report({"FW-01": "WARN", "INV-02": "PASS"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "WARN"
    assert [e["check_id"] for e in comp["new_warnings"]] == ["FW-01"]


def test_compare_pass_to_skip_is_lost_coverage_warn():
    before = _report({"THM-01": "PASS", "INV-02": "FAIL"})
    after = _report({"THM-01": "SKIP", "INV-02": "PASS"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "WARN"
    assert [e["check_id"] for e in comp["lost_coverage"]] == ["THM-01"]


def test_compare_fail_to_skip_still_failing():
    before = _report({"INV-02": "FAIL"})
    after = _report({"INV-02": "SKIP"})
    comp = compare_reports(before, after)
    assert comp["verdict"] == "FAIL"
    assert [e["check_id"] for e in comp["still_failing"]] == ["INV-02"]


def test_compare_inventory_diffs():
    snap_before = {"memory": [{"id": "DIMM1", "capacity_mib": 65536},
                              {"id": "DIMM2", "capacity_mib": 65536}],
                   "firmware": [{"id": "bios", "version": "2.9.0"}],
                   "system": {"serial": "SN-1"}}
    snap_after = {"memory": [{"id": "DIMM1", "capacity_mib": 65536}],
                  "firmware": [{"id": "bios", "version": "2.12.0"}],
                  "system": {"serial": "SN-1"}}
    comp = compare_reports(_report({}, snap_before), _report({}, snap_after))
    diffs = " | ".join(comp["inventory_diffs"])
    assert "DIMM2 present before, missing after" in diffs
    assert "firmware bios: 2.9.0 -> 2.12.0" in diffs


def test_report_exit_codes():
    assert _report({"A": "PASS"}).exit_code == 0
    assert _report({"A": "WARN"}).exit_code == 1
    assert _report({"A": "FAIL", "B": "WARN"}).exit_code == 2


def test_scorecard_aggregation():
    r1 = _report({"INV-02": "FAIL", "THM-01": "PASS"}).to_dict()
    r2 = _report({"INV-02": "FAIL", "THM-01": "PASS"}).to_dict()
    r2["generated_at"] = "2026-12-05T00:00:00Z"
    card = build_scorecard([r1, r2])
    assert card["report_count"] == 2
    assert card["check_failure_frequency"] == {"INV-02": 2}
    assert card["targets"]["http://bmc"]["repeat_failures"] == {"INV-02": 2}
    assert card["targets"]["http://bmc"]["latest_verdict"] == "FAIL"
