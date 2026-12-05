"""Fault-injection Redfish mockup fixtures + local HTTP server.

Builds a DMTF-mockup-style JSON tree (index.json per resource) in a tmp
dir, with named faults injected by editing the JSON - exactly how the
DMTF Redfish Mockup Server workflow operates. Served over localhost by
a stdlib HTTP server; no external mockup download needed for tests.
"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pytest

NOW = "2026-12-04T12:00:00Z"
NOW_DT = None  # set in helpers


def _write(root: Path, uri: str, body: dict):
    path = root / uri.strip("/") / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body, indent=2))


def _coll(root: Path, uri: str, member_uris: list[str]):
    _write(root, uri, {
        "@odata.id": uri, "@odata.type": "#Collection.Collection",
        "Members": [{"@odata.id": m} for m in member_uris],
        "Members@odata.count": len(member_uris),
    })


def _ok(health="OK", state="Enabled"):
    return {"Health": health, "State": state}


def build_mockup(root: Path, faults: dict | None = None) -> Path:
    f = faults or {}
    root.mkdir(parents=True, exist_ok=True)

    _write(root, "/redfish/v1/", {
        "@odata.id": "/redfish/v1/", "RedfishVersion": "1.16.0",
        "Systems": {"@odata.id": "/redfish/v1/Systems"},
        "Chassis": {"@odata.id": "/redfish/v1/Chassis"},
        "Managers": {"@odata.id": "/redfish/v1/Managers"},
        "UpdateService": {"@odata.id": "/redfish/v1/UpdateService"},
        "ProtocolFeaturesSupported": {
            "ExpandQuery": (
                {"ExpandAll": True, "Levels": True, "MaxLevels": 2}
                if (f.get("expand_all") or f.get("expand_errors"))
                else {"ExpandAll": False})},
    })

    # ---- System -------------------------------------------------------
    _coll(root, "/redfish/v1/Systems", ["/redfish/v1/Systems/1"])
    _write(root, "/redfish/v1/Systems/1", {
        "@odata.id": "/redfish/v1/Systems/1",
        "Manufacturer": "Contoso", "Model": "GPU Server 8x",
        "SerialNumber": "SN-0001",
        "Status": _ok("Critical" if f.get("sys_critical") else "OK"),
        "PowerState": f.get("power_state", "On"),
        "ProcessorSummary": {"Count": f.get("cpu_count", 2),
                             "Model": f.get("cpu_model",
                                            "Intel Xeon Platinum 8480+")},
        "MemorySummary": {"TotalSystemMemoryGiB": 2048},
        "Processors": {"@odata.id": "/redfish/v1/Systems/1/Processors"},
        "Memory": {"@odata.id": "/redfish/v1/Systems/1/Memory"},
        "Storage": {"@odata.id": "/redfish/v1/Systems/1/Storage"},
        "EthernetInterfaces": {
            "@odata.id": "/redfish/v1/Systems/1/EthernetInterfaces"},
        "LogServices": {"@odata.id": "/redfish/v1/Systems/1/LogServices"},
    })

    cpu_uris = [f"/redfish/v1/Systems/1/Processors/CPU{i+1}"
                for i in range(f.get("cpu_count", 2))]
    extra_procs = []
    if f.get("absent_parts"):
        extra_procs = [
            ("/redfish/v1/Systems/1/Processors/CPU3",
             {"ProcessorType": "CPU", "Status": {"State": "Absent"}}),
            ("/redfish/v1/Systems/1/Processors/FPGA1",
             {"ProcessorType": "FPGA", "Model": "Stratix 10",
              "Status": _ok()}),
        ]
    _coll(root, "/redfish/v1/Systems/1/Processors",
          cpu_uris + [u for u, _ in extra_procs])
    for i, uri in enumerate(cpu_uris):
        cpu_health = "Warning" if (f.get("cpu_warning") and i == 0) else "OK"
        _write(root, uri, {
            "@odata.id": uri, "Id": uri.rsplit("/", 1)[-1],
            "ProcessorType": "CPU",
            "Model": f.get("cpu_model", "Intel Xeon Platinum 8480+"),
            "Status": _ok(cpu_health),
        })
    for uri, extra in extra_procs:
        _write(root, uri, {"@odata.id": uri,
                           "Id": uri.rsplit("/", 1)[-1], **extra})

    dimm_count = 32 - (1 if f.get("dimm_missing") else 0)
    dimm_uris = [f"/redfish/v1/Systems/1/Memory/DIMM{i+1}"
                 for i in range(dimm_count)]
    if f.get("absent_parts"):
        dimm_uris.append("/redfish/v1/Systems/1/Memory/DIMM33")
    _coll(root, "/redfish/v1/Systems/1/Memory", dimm_uris)
    for i, uri in enumerate(dimm_uris):
        if uri.endswith("DIMM33"):
            _write(root, uri, {"@odata.id": uri, "Id": "DIMM33",
                               "CapacityMiB": 0,
                               "Status": {"State": "Absent"}})
            continue
        health = "Critical" if (f.get("dimm_critical") and i == 6) else "OK"
        _write(root, uri, {
            "@odata.id": uri, "Id": f"DIMM{i+1}", "CapacityMiB": 65536,
            "Status": _ok(health),
        })

    drive_uris = [f"/redfish/v1/Systems/1/Storage/1/Drives/{i}"
                  for i in range(f.get("drive_count", 4))]
    _coll(root, "/redfish/v1/Systems/1/Storage",
          ["/redfish/v1/Systems/1/Storage/1"])
    _write(root, "/redfish/v1/Systems/1/Storage/1", {
        "@odata.id": "/redfish/v1/Systems/1/Storage/1",
        "Drives": [{"@odata.id": u} for u in drive_uris],
    })
    for i, uri in enumerate(drive_uris):
        health = "Critical" if (f.get("drive_failed") and i == 1) else "OK"
        if f.get("drive_warning") and i == 0:
            health = "Warning"
        drive = {
            "@odata.id": uri, "Id": f"Drive{i}",
            "CapacityBytes": 960_000_000_000, "Status": _ok(health),
        }
        if f.get("drive_low_life") and i == 0:
            drive["PredictedMediaLifeLeftPercent"] = 5
        _write(root, uri, drive)

    nic_uris = ["/redfish/v1/Systems/1/EthernetInterfaces/NIC1",
                "/redfish/v1/Systems/1/EthernetInterfaces/NIC2"]
    _coll(root, "/redfish/v1/Systems/1/EthernetInterfaces", nic_uris)
    for i, uri in enumerate(nic_uris):
        link = "LinkDown" if (f.get("nic_down") or i == 1) else "LinkUp"
        _write(root, uri, {
            "@odata.id": uri, "Id": f"NIC{i+1}", "LinkStatus": link,
            "MACAddress": f"00:11:22:33:44:5{i}", "Status": _ok(),
        })

    # ---- SEL ----------------------------------------------------------
    entries = [
        {"Id": "1", "Created": "2026-12-03T08:00:00Z", "Severity": "OK",
         "MessageId": "Base.1.0.PowerOn", "Message": "System powered on"},
        {"Id": "2", "Created": "2026-12-03T09:00:00Z", "Severity": "OK",
         "MessageId": "Base.1.0.SelfTestPassed", "Message": "POST passed"},
    ]
    if f.get("sel_critical"):
        entries.append({
            "Id": "3", "Created": "2026-12-03T10:00:00Z",
            "Severity": "Critical", "MessageId": "Memory.1.0.DIMMFailure",
            "Message": "DIMM7 uncorrectable ECC error"})
    if f.get("sel_old_critical"):
        entries.append({
            "Id": "4", "Created": "2026-11-20T10:00:00Z",
            "Severity": "Critical", "MessageId": "Memory.1.0.DIMMFailure",
            "Message": "Old DIMM fault, since replaced"})
    if f.get("sel_future_critical"):
        entries.append({
            "Id": "5", "Created": "2027-01-03T00:00:00Z",
            "Severity": "Critical", "MessageId": "Power.1.0.PSUFailure",
            "Message": "PSU failure (future-dated)"})
    if f.get("clock_2015"):
        entries.append({
            "Id": "6", "Created": "2015-02-20T00:00:00Z",
            "Severity": "Critical", "MessageId": "Memory.1.0.DIMMFailure",
            "Message": "DIMM failure (2015 clock)"})
    if f.get("sel_flood"):
        for i in range(5):
            entries.append({
                "Id": f"1{i}", "Created": f"2026-12-03T1{i}:00:00Z",
                "Severity": "Warning", "MessageId": "Network.1.0.LinkFlap",
                "Message": "NIC1 link flapped"})
    entry_uris = [f"/redfish/v1/Systems/1/LogServices/Log1/Entries/{e['Id']}"
                  for e in entries]
    _coll(root, "/redfish/v1/Systems/1/LogServices",
          ["/redfish/v1/Systems/1/LogServices/Log1"])
    _write(root, "/redfish/v1/Systems/1/LogServices/Log1", {
        "@odata.id": "/redfish/v1/Systems/1/LogServices/Log1",
        "Entries": {"@odata.id":
                    "/redfish/v1/Systems/1/LogServices/Log1/Entries"},
    })
    _coll(root, "/redfish/v1/Systems/1/LogServices/Log1/Entries", entry_uris)
    for e, uri in zip(entries, entry_uris):
        _write(root, uri, {"@odata.id": uri, **e})

    # ---- Chassis: thermal + power ------------------------------------
    _coll(root, "/redfish/v1/Chassis", ["/redfish/v1/Chassis/1"])
    chassis = {"@odata.id": "/redfish/v1/Chassis/1"}
    if f.get("newer_schema"):
        chassis["ThermalSubsystem"] = {
            "@odata.id": "/redfish/v1/Chassis/1/ThermalSubsystem"}
        chassis["PowerSubsystem"] = {
            "@odata.id": "/redfish/v1/Chassis/1/PowerSubsystem"}
        chassis["Sensors"] = {"@odata.id": "/redfish/v1/Chassis/1/Sensors"}
    elif not f.get("missing_thermal"):
        chassis["Thermal"] = {"@odata.id": "/redfish/v1/Chassis/1/Thermal"}
        chassis["Power"] = {"@odata.id": "/redfish/v1/Chassis/1/Power"}
    else:
        chassis["Power"] = {"@odata.id": "/redfish/v1/Chassis/1/Power"}
    _write(root, "/redfish/v1/Chassis/1", chassis)

    cpu_temp = 97 if f.get("temp_over") else (92 if f.get("temp_margin")
                                              else 62)
    fan_count = f.get("fan_count", 8)
    if f.get("newer_schema"):
        fan_uris = [f"/redfish/v1/Chassis/1/ThermalSubsystem/Fans/Fan{i+1}"
                    for i in range(fan_count)]
        _write(root, "/redfish/v1/Chassis/1/ThermalSubsystem", {
            "@odata.id": "/redfish/v1/Chassis/1/ThermalSubsystem",
            "Fans": {"@odata.id":
                     "/redfish/v1/Chassis/1/ThermalSubsystem/Fans"},
            "ThermalMetrics": {"TemperatureSummaryCelsius": {"Reading": 62}},
        })
        _coll(root, "/redfish/v1/Chassis/1/ThermalSubsystem/Fans", fan_uris)
        for i, uri in enumerate(fan_uris):
            fan = {"@odata.id": uri, "Id": f"Fan{i+1}", "Name": f"Fan{i+1}",
                   "Status": _ok()}
            if f.get("fan_speed_object"):
                # DMTF public-rackmount1 shape: SpeedPercent is an object.
                fan["SpeedPercent"] = {
                    "DataSourceUri": f"/redfish/v1/Chassis/1/Sensors/Fan{i+1}",
                    "Reading": 45, "SpeedRPM": 2200 + i * 100}
            else:
                fan["SpeedRPM"] = 0 if (f.get("fan_zero") and i == 2) else 4500
            _write(root, uri, fan)
        sensor_uris = [f"/redfish/v1/Chassis/1/Sensors/Temp{i+1}"
                       for i in range(3)]
        _coll(root, "/redfish/v1/Chassis/1/Sensors", sensor_uris)
        for i, uri in enumerate(sensor_uris):
            _write(root, uri, {
                "@odata.id": uri, "Id": f"Temp{i+1}", "Name": f"Temp{i+1}",
                "ReadingType": "Temperature",
                "Reading": cpu_temp if i == 0 else 40 + i,
                "Thresholds": {"UpperCritical": {"Reading": 95}},
                "Status": _ok()})
        psu_uris = [f"/redfish/v1/Chassis/1/PowerSubsystem/PowerSupplies/PSU{i+1}"
                    for i in range(4)]
        _write(root, "/redfish/v1/Chassis/1/PowerSubsystem", {
            "@odata.id": "/redfish/v1/Chassis/1/PowerSubsystem",
            "PowerSupplies": {"@odata.id":
                              "/redfish/v1/Chassis/1/PowerSubsystem/PowerSupplies"},
            "PowerMetrics": {"PowerConsumedWatts":
                             f.get("power_watts", 1450)},
        })
        _coll(root, "/redfish/v1/Chassis/1/PowerSubsystem/PowerSupplies",
              psu_uris)
        for i, uri in enumerate(psu_uris):
            health = "Critical" if (f.get("psu_failed") and i == 1) else "OK"
            _write(root, uri, {
                "@odata.id": uri, "Id": f"PSU{i+1}", "Name": f"PSU{i+1}",
                "Status": _ok(health)})
    else:
        if not f.get("missing_thermal"):
            _write(root, "/redfish/v1/Chassis/1/Thermal", {
                "@odata.id": "/redfish/v1/Chassis/1/Thermal",
                "Temperatures": [
                    {"Name": "CPU1 Temp", "ReadingCelsius": cpu_temp,
                     "UpperThresholdCritical": 95, "Status": _ok()},
                    {"Name": "CPU2 Temp", "ReadingCelsius": 64,
                     "UpperThresholdCritical": 95, "Status": _ok()},
                    {"Name": "Inlet Temp",
                     "ReadingCelsius": None if f.get("temp_null") else 24,
                     "UpperThresholdCritical": 45, "Status": _ok()},
                    {"Name": "GPU0 Temp", "ReadingCelsius": 71,
                     "UpperThresholdCritical": 95, "Status": _ok()},
                ],
                "Fans": [
                    {"Name": f"Fan{i+1}",
                     "Reading": 0 if (f.get("fan_zero") and i == 2) else 4500,
                     "Status": _ok()}
                    for i in range(fan_count)],
            })
        psu_failed = bool(f.get("psu_failed"))
        _write(root, "/redfish/v1/Chassis/1/Power", {
            "@odata.id": "/redfish/v1/Chassis/1/Power",
            "PowerSupplies": [
                {"Name": f"PSU{i+1}",
                 "Status": _ok("Critical" if (psu_failed and i == 1) else "OK")}
                for i in range(4)],
            "PowerControl": [{"PowerConsumedWatts":
                              f.get("power_watts", 1450)}],
            "Redundancy": [{"Status": _ok("Critical" if psu_failed else "OK")}],
        })

    # ---- Firmware + Manager ------------------------------------------
    _write(root, "/redfish/v1/UpdateService", {
        "@odata.id": "/redfish/v1/UpdateService",
        "FirmwareInventory": {
            "@odata.id": "/redfish/v1/UpdateService/FirmwareInventory"},
    })
    fw = [
        ("bios", "System BIOS", "2.9.0" if f.get("old_bios") else "2.12.0"),
        ("bmc", "BMC Firmware", "6.90.00" if f.get("old_bmc") else "7.10.00"),
        ("nic1", "NIC Firmware", "22.31.1014"),
    ]
    if f.get("fw_two_nics"):
        fw.append(("nic2", "NIC Firmware 2", "22.30.0000"))
    if f.get("fw_electronics"):
        fw.append(("electronics", "Electronics", "1.0"))
    if f.get("fw_slot_nics"):
        fw = [e for e in fw if e[0] != "nic1"] + [
            ("NIC.Slot.1-1", "NIC Slot 1 Firmware", "22.31.1014"),
            ("NIC.Slot.2-1", "NIC Slot 2 Firmware", "22.30.0000"),
        ]
    if f.get("fw_no_version"):
        fw = [(i, n, "" if i == "nic1" else v) for i, n, v in fw]
    fw_uris = [f"/redfish/v1/UpdateService/FirmwareInventory/{fid}"
               for fid, _, _ in fw]
    _coll(root, "/redfish/v1/UpdateService/FirmwareInventory", fw_uris)
    for (fid, name, version), uri in zip(fw, fw_uris):
        _write(root, uri, {"@odata.id": uri, "Id": fid, "Name": name,
                           "Version": version})

    _coll(root, "/redfish/v1/Managers", ["/redfish/v1/Managers/1"])
    mgr_time = "2026-12-04T12:20:00Z" if f.get("clock_skew") else NOW
    if f.get("clock_2015"):
        mgr_time = "2015-03-01T00:00:00Z"
    _write(root, "/redfish/v1/Managers/1", {
        "@odata.id": "/redfish/v1/Managers/1",
        "Status": _ok("Critical" if f.get("mgr_critical") else "OK"),
        "FirmwareVersion": "7.10.00", "DateTime": mgr_time,
        "LogServices": {"@odata.id": "/redfish/v1/Managers/1/LogServices"},
    })
    _coll(root, "/redfish/v1/Managers/1/LogServices",
          ["/redfish/v1/Managers/1/LogServices/Log1"])
    _write(root, "/redfish/v1/Managers/1/LogServices/Log1", {
        "@odata.id": "/redfish/v1/Managers/1/LogServices/Log1",
        "Entries": {"@odata.id":
                    "/redfish/v1/Managers/1/LogServices/Log1/Entries"},
    })
    _coll(root, "/redfish/v1/Managers/1/LogServices/Log1/Entries", [])
    return root


class _Handler(BaseHTTPRequestHandler):
    root: Path = Path(".")
    require_auth: tuple[str, str] | None = None
    faults: dict = {}
    sessions: dict = {}
    counters: dict = {}

    def _json(self, code, body, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        if self.path.rstrip("/") == "/redfish/v1/SessionService/Sessions":
            length = int(self.headers.get("Content-Length") or 0)
            try:
                creds = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                creds = {}
            if (creds.get("UserName"), creds.get("Password")) != (
                    "admin", "s3cret"):
                self._json(401, {"error": "unauthorized"})
                return
            uri = "/redfish/v1/SessionService/Sessions/1"
            self.sessions[uri] = "test-token-123"
            self._json(201, {"@odata.id": uri, "Id": "1"},
                       {"X-Auth-Token": "test-token-123",
                        "Location": uri})
            return
        self._json(404, {"error": "not found"})

    def do_DELETE(self):
        uri = self.path.rstrip("/")
        if uri in self.sessions and \
                self.headers.get("X-Auth-Token") == self.sessions[uri]:
            del self.sessions[uri]
            self._json(200, {})
            return
        self._json(404, {"error": "not found"})

    def log_message(self, *args):  # silence test server
        pass

    def do_GET(self):
        if self.faults.get("session_auth"):
            if self.headers.get("X-Auth-Token") != "test-token-123":
                self._json(401, {"error": "unauthorized"})
                return
            uri = self.path.rstrip("/")
            if uri.startswith("/redfish/v1/SessionService/Sessions/"):
                if uri in self.sessions:
                    self._json(200, {"@odata.id": uri, "Id": "1"})
                else:
                    self._json(404, {"error": "not found"})
                return
        if self.faults.get("flaky_503") and \
                self.path.rstrip("/") == "/redfish/v1/Systems":
            n = self.counters.get("systems", 0)
            self.counters["systems"] = n + 1
            if n < 2:
                self._json(503, {"error": "service unavailable"})
                return
        if self.require_auth:
            expected = "Basic " + base64.b64encode(
                f"{self.require_auth[0]}:{self.require_auth[1]}".encode()
            ).decode()
            if self.headers.get("Authorization") != expected:
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b'{"error": "unauthorized"}')
                return
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/redfish/v1"
        file = self.root / path.strip("/") / "index.json"
        if not file.exists():
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"error": "not found"}')
            return
        if "$expand" in parsed.query:
            if self.faults.get("expand_errors"):
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error": "expand unsupported"}')
                return
            if self.faults.get("expand_all"):
                coll = json.loads(file.read_text())
                members = []
                for m in coll.get("Members", []):
                    mid = m.get("@odata.id", "")
                    mfile = self.root / mid.strip("/") / "index.json"
                    if mfile.exists():
                        body = json.loads(mfile.read_text())
                        body.setdefault("@odata.type", "#Mock.v1_0_0.Member")
                        members.append(body)
                    else:
                        members.append(m)
                coll["Members"] = members
                body = json.dumps(coll).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def serve(tmp_path):
    """Factory: serve(faults={...}, auth=None) -> base_url."""
    servers = []

    def _serve(faults=None, auth=None):
        root = build_mockup(tmp_path / f"mockup{len(servers)}", faults)
        handler = type("H", (_Handler,), {"root": root, "require_auth": auth,
                                          "faults": faults or {},
                                          "sessions": {}, "counters": {}})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield _serve
    for s in servers:
        s.shutdown()
