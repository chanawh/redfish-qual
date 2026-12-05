"""Per-check fault-injection tests (spec section 10: a test per check ID)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from redfishqual.checks import run_all_checks
from redfishqual.checks.system import DEFAULT_CREDENTIALS
from redfishqual.client import RedfishClient, ToolError
from redfishqual.collector import Collector
from redfishqual.models import Status
from redfishqual.profiles import load_firmware_baseline, load_profile

REPO = Path(__file__).resolve().parents[1]
PROFILE = load_profile(REPO / "profiles/example-server.yaml")
BASELINE = load_firmware_baseline(REPO / "profiles/firmware-baseline.yaml")
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def qualify(url, username=None, password=None, sel_since=None, profile=None):
    client = RedfishClient(url, username=username, password=password,
                           verify_tls=False, timeout=5)
    snap = Collector(client).collect()
    ctx = {
        "uses_https": client.uses_https,
        "auth_mode": "credentials" if username else "anonymous",
        "default_credentials": (username, password) in DEFAULT_CREDENTIALS,
        "now": NOW,
        "sel_since": sel_since,
    }
    checks, _errors = run_all_checks(snap, profile or PROFILE, BASELINE, ctx)
    return {c.check_id: c for c in checks}, snap


# ---- baseline ----------------------------------------------------------

def test_healthy_all_checks_pass_except_http_auth_warning(serve):
    checks, _ = qualify(serve())
    for cid, c in checks.items():
        if cid == "AUTH-01":
            assert c.status is Status.WARN  # plain HTTP lab server
            assert "HTTP" in c.evidence
        else:
            assert c.status is Status.PASS, f"{cid}: {c.evidence}"


def test_conn_01_reports_redfish_version(serve):
    checks, _ = qualify(serve())
    assert "1.16.0" in checks["CONN-01"].evidence


def test_auth_01_default_credentials_warn(serve):
    url = serve(auth=("admin", "admin"))
    checks, _ = qualify(url, "admin", "admin")
    assert checks["AUTH-01"].status is Status.WARN
    assert "default credentials" in checks["AUTH-01"].evidence


def test_auth_wrong_password_is_tool_error(serve):
    url = serve(auth=("qual", "s3cret"))
    with pytest.raises(ToolError) as exc:
        qualify(url, "qual", "wrong")
    assert exc.value.kind == "auth"


def test_unreachable_target_is_tool_error():
    client = RedfishClient("http://127.0.0.1:1", timeout=1, retries=0)
    with pytest.raises(ToolError):
        Collector(client).collect()


# ---- system ------------------------------------------------------------

def test_sys_01_critical_health_fails(serve):
    checks, _ = qualify(serve({"sys_critical": True}))
    assert checks["SYS-01"].status is Status.FAIL


def test_sys_02_power_off_fails(serve):
    checks, _ = qualify(serve({"power_state": "Off"}))
    assert checks["SYS-02"].status is Status.FAIL
    assert "Off" in checks["SYS-02"].evidence


# ---- inventory ---------------------------------------------------------

def test_inv_01_wrong_cpu_model_fails(serve):
    checks, _ = qualify(serve({"cpu_model": "AMD EPYC 9554"}))
    assert checks["INV-01"].status is Status.FAIL


def test_inv_01_cpu_count_mismatch_fails(serve):
    checks, _ = qualify(serve({"cpu_count": 1}))
    assert checks["INV-01"].status is Status.FAIL


def test_inv_02_dimm_critical_fails(serve):
    checks, _ = qualify(serve({"dimm_critical": True}))
    assert checks["INV-02"].status is Status.FAIL
    assert "DIMM7" in checks["INV-02"].evidence


def test_inv_02_dimm_missing_fails_count_and_capacity(serve):
    checks, _ = qualify(serve({"dimm_missing": True}))
    assert checks["INV-02"].status is Status.FAIL
    assert "31" in checks["INV-02"].evidence


def test_inv_01_cpu_warning_warns(serve):
    checks, _ = qualify(serve({"cpu_warning": True}))
    assert checks["INV-01"].status is Status.WARN
    assert "CPU1" in checks["INV-01"].evidence


def test_inv_03_drive_warning_warns(serve):
    checks, _ = qualify(serve({"drive_warning": True}))
    assert checks["INV-03"].status is Status.WARN
    assert "Drive0" in checks["INV-03"].evidence


def test_inv_03_low_life_warns_when_profile_sets_minimum(serve):
    import copy
    profile = copy.deepcopy(PROFILE)
    profile["expected"]["storage"]["min_life_percent"] = 10
    checks, _ = qualify(serve({"drive_low_life": True}), profile=profile)
    assert checks["INV-03"].status is Status.WARN
    assert "5%" in checks["INV-03"].evidence


def test_inv_03_drive_failed_fails(serve):
    checks, _ = qualify(serve({"drive_failed": True}))
    assert checks["INV-03"].status is Status.FAIL


def test_inv_03_drive_count_mismatch_fails(serve):
    checks, _ = qualify(serve({"drive_count": 3}))
    assert checks["INV-03"].status is Status.FAIL


def test_inv_04_all_links_down_fails(serve):
    checks, _ = qualify(serve({"nic_down": True}))
    assert checks["INV-04"].status is Status.FAIL


# ---- firmware ----------------------------------------------------------

def test_fw_01_old_bios_fails_numeric_compare(serve):
    # 2.9.0 < 2.10.0 numerically; a string compare would pass it.
    checks, _ = qualify(serve({"old_bios": True}))
    assert checks["FW-01"].status is Status.FAIL
    assert "2.9.0" in checks["FW-01"].evidence


def test_fw_01_old_bmc_fails(serve):
    checks, _ = qualify(serve({"old_bmc": True}))
    assert checks["FW-01"].status is Status.FAIL


def test_fw_01_second_nic_below_minimum_fails(serve):
    checks, _ = qualify(serve({"fw_two_nics": True}))
    assert checks["FW-01"].status is Status.FAIL
    assert "nic2" in checks["FW-01"].evidence
    assert "22.30.0000" in checks["FW-01"].evidence


def test_fw_01_electronics_does_not_match_nic(serve):
    checks, _ = qualify(serve({"fw_electronics": True}))
    assert checks["FW-01"].status is Status.PASS


def test_fw_01_slot_nics_both_evaluated(serve):
    checks, _ = qualify(serve({"fw_slot_nics": True}))
    assert checks["FW-01"].status is Status.FAIL
    assert "NIC.Slot.2-1" in checks["FW-01"].evidence


def test_fw_01_missing_version_warns_not_crashes(serve):
    checks, _ = qualify(serve({"fw_no_version": True}))
    assert checks["FW-01"].status is Status.WARN
    assert "nic1" in checks["FW-01"].evidence


# ---- thermal / power ---------------------------------------------------

def test_thm_01_temperature_over_critical_fails(serve):
    checks, _ = qualify(serve({"temp_over": True}))
    assert checks["THM-01"].status is Status.FAIL
    assert "97" in checks["THM-01"].evidence


def test_thm_01_within_margin_warns(serve):
    checks, _ = qualify(serve({"temp_margin": True}))
    assert checks["THM-01"].status is Status.WARN


def test_thm_01_null_reading_warns(serve):
    checks, _ = qualify(serve({"temp_null": True}))
    assert checks["THM-01"].status is Status.WARN
    assert "null" in checks["THM-01"].evidence


def test_thm_02_fan_at_zero_rpm_fails(serve):
    checks, _ = qualify(serve({"fan_zero": True}))
    assert checks["THM-02"].status is Status.FAIL
    assert "Fan3" in checks["THM-02"].evidence


def test_thm_02_fan_count_short_fails(serve):
    checks, _ = qualify(serve({"fan_count": 6}))
    assert checks["THM-02"].status is Status.FAIL


def test_pwr_01_psu_failed_redundancy_lost_fails(serve):
    checks, _ = qualify(serve({"psu_failed": True}))
    assert checks["PWR-01"].status is Status.FAIL


def test_pwr_02_power_out_of_range_warns(serve):
    checks, _ = qualify(serve({"power_watts": 3500}))
    assert checks["PWR-02"].status is Status.WARN


def test_missing_thermal_skips_not_crashes(serve):
    checks, _ = qualify(serve({"missing_thermal": True}))
    assert checks["THM-01"].status is Status.SKIP
    assert checks["THM-02"].status is Status.SKIP
    assert checks["PWR-01"].status is Status.PASS  # power still collected


def test_newer_subsystem_schema_collected(serve):
    checks, snap = qualify(serve({"newer_schema": True}))
    assert snap["thermal"]["schema"] == "subsystem"
    assert snap["power"]["schema"] == "subsystem"
    assert checks["THM-01"].status is Status.PASS
    assert checks["THM-02"].status is Status.PASS
    # PowerSubsystem carries no redundancy group in this schema:
    # honest WARN, not a silent pass.
    assert checks["PWR-01"].status is Status.WARN


# ---- event log ---------------------------------------------------------

def test_sel_01_critical_in_window_fails(serve):
    checks, _ = qualify(serve({"sel_critical": True}))
    assert checks["SEL-01"].status is Status.FAIL
    assert "DIMMFailure" in checks["SEL-01"].evidence


def test_sel_01_old_critical_outside_window_passes(serve):
    checks, _ = qualify(serve({"sel_old_critical": True}))
    assert checks["SEL-01"].status is Status.PASS


def test_sel_01_ignore_list_suppresses(serve):
    import copy
    profile = copy.deepcopy(PROFILE)
    profile["thresholds"]["sel_ignore_message_ids"] = ["Memory.1.0.DIMMFailure"]
    checks, _ = qualify(serve({"sel_critical": True}), profile=profile)
    assert checks["SEL-01"].status is Status.PASS


def test_sel_future_critical_fails_with_clock_note(serve):
    checks, _ = qualify(serve({"sel_future_critical": True}))
    assert checks["SEL-01"].status is Status.FAIL
    assert "future" in checks["SEL-01"].evidence


def test_sel_clock_2015_critical_not_passed(serve):
    checks, _ = qualify(serve({"clock_2015": True}))
    assert checks["SEL-01"].status is Status.FAIL
    assert "unreliable" in checks["SEL-01"].evidence
    assert checks["BMC-01"].status is Status.WARN  # clock skew warns


def test_sel_02_repeated_events_warn(serve):
    checks, _ = qualify(serve({"sel_flood": True}))
    assert checks["SEL-02"].status is Status.WARN
    assert "LinkFlap" in checks["SEL-02"].evidence


def test_sel_post_repair_window_excludes_pre_repair_entries(serve):
    since = datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)
    checks, _ = qualify(serve({"sel_critical": True}), sel_since=since)
    assert checks["SEL-01"].status is Status.PASS


# ---- BMC ---------------------------------------------------------------

def test_bmc_01_clock_skew_warns(serve):
    checks, _ = qualify(serve({"clock_skew": True}))
    assert checks["BMC-01"].status is Status.WARN
    assert "1200s" in checks["BMC-01"].evidence


def test_bmc_01_manager_critical_fails(serve):
    checks, _ = qualify(serve({"mgr_critical": True}))
    assert checks["BMC-01"].status is Status.FAIL


# ---- $expand (Fix 5) ----------------------------------------------------

def _collect(url, **client_kw):
    from redfishqual.client import RedfishClient
    from redfishqual.collector import Collector
    client = RedfishClient(url, **client_kw)
    snap = Collector(client).collect()
    return client, snap


def test_expand_used_and_saves_requests(serve):
    plain_client, _ = _collect(serve())
    expand_client, snap = _collect(serve({"expand_all": True}))
    assert expand_client.expand_queries > 0
    assert expand_client.request_count < plain_client.request_count
    assert snap["system"]["model"] == "GPU Server 8x"
    assert len(snap["processors"]) == 2


def test_no_expand_query_without_advertisement(serve):
    client, _ = _collect(serve())
    assert client.expand_queries == 0


def test_expand_error_falls_back_and_completes(serve):
    client, snap = _collect(serve({"expand_errors": True}))
    assert client.expand_failed is True
    assert snap["system"]["model"] == "GPU Server 8x"
    assert len(snap["processors"]) == 2


def test_no_expand_flag_disables(serve):
    client, _ = _collect(serve({"expand_all": True}), use_expand=False)
    assert client.expand_queries == 0


# ---- client robustness (Fix 8) ------------------------------------------

def test_retry_503_with_exponential_backoff(serve):
    from redfishqual.client import RedfishClient
    from redfishqual.collector import Collector

    client = RedfishClient(serve({"flaky_503": True}))
    delays = []
    client._sleep = delays.append
    client._jitter = lambda d: 0.0
    snap = Collector(client).collect()
    assert snap["system"]["model"] == "GPU Server 8x"
    assert delays == [0.5, 1.0]


def test_401_not_retried(serve):
    import pytest
    from redfishqual.client import RedfishClient, ToolError

    client = RedfishClient(serve(auth=("admin", "s3cret")),
                           username="admin", password="wrong")
    client._sleep = lambda s: None
    with pytest.raises(ToolError) as exc:
        client.get("/redfish/v1/")
    assert exc.value.kind == "auth"
    assert client.request_count == 1


def test_session_auth_lifecycle(serve):
    import requests
    from redfishqual.client import RedfishClient
    from redfishqual.collector import Collector

    url = serve({"session_auth": True})
    client = RedfishClient(url, username="admin", password="s3cret",
                           session_auth=True)
    client.create_session()
    snap = Collector(client).collect()
    assert snap["system"]["model"] == "GPU Server 8x"
    client.close()
    resp = requests.get(
        url + "/redfish/v1/SessionService/Sessions/1",
        headers={"X-Auth-Token": "test-token-123"}, timeout=5)
    assert resp.status_code == 404  # session deleted on exit


def test_session_auth_bad_password_rejected(serve):
    import pytest
    from redfishqual.client import RedfishClient, ToolError

    client = RedfishClient(serve({"session_auth": True}),
                           username="admin", password="wrong",
                           session_auth=True)
    with pytest.raises(ToolError) as exc:
        client.create_session()
    assert exc.value.kind == "auth"


# ---- real-BMC schema quirks (found against DMTF public-rackmount1) ------

def test_absent_sockets_slots_and_accelerators_ignored(serve):
    checks, _ = qualify(serve({"absent_parts": True}))
    assert checks["INV-01"].status is Status.PASS
    assert "absent socket" in checks["INV-01"].evidence
    assert "FPGA1" in checks["INV-01"].evidence
    assert checks["INV-02"].status is Status.PASS
    assert "empty slot" in checks["INV-02"].evidence


def test_fan_speed_percent_object_parsed(serve):
    checks, snap = qualify(serve({"newer_schema": True,
                                  "fan_speed_object": True}))
    fans = snap["thermal"]["fans"]
    assert fans[0]["speed"] == 2200 and fans[0]["unit"] == "RPM"
    assert checks["THM-02"].status is Status.PASS


# ---- evidence ----------------------------------------------------------

def test_raw_responses_captured_as_evidence(serve):
    url = serve()
    client = RedfishClient(url, verify_tls=False, timeout=5)
    Collector(client).collect()
    assert "/redfish/v1/" in client.raw
    assert "/redfish/v1/Systems/1" in client.raw
    assert client.request_count == len(client.raw)
