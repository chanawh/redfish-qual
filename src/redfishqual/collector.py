"""Collector: crawl a Redfish service by following links into one snapshot.

The snapshot is a plain dict so it can be serialized into the JSON report
and diffed later by post-repair mode. Missing resources are recorded in
snapshot["missing"] so checks can SKIP with a reason instead of guessing.
"""

from __future__ import annotations

from .client import RedfishClient, ToolError


def _link(obj: dict | None, key: str) -> str | None:
    if not obj:
        return None
    v = obj.get(key)
    if isinstance(v, dict):
        return v.get("@odata.id")
    return None


def _status(obj: dict) -> tuple[str, str]:
    st = obj.get("Status") or {}
    return st.get("Health", ""), st.get("State", "")


class Collector:
    def __init__(self, client: RedfishClient):
        self.client = client
        self.missing: list[str] = []

    def collect(self) -> dict:
        root = self.client.get("/redfish/v1/")
        if root is None:
            raise ToolError("connection", "Service root /redfish/v1/ returned 404")
        self.client.set_expand_support(root)
        snap: dict = {
            "redfish_version": root.get("RedfishVersion", ""),
            "service_root_uri": "/redfish/v1/",
            "missing": self.missing,
        }
        snap["system"] = self._system(root)
        snap["processors"] = self._processors(snap["system"])
        snap["memory"] = self._memory(snap["system"])
        snap["drives"] = self._drives(snap["system"])
        snap["nics"] = self._nics(snap["system"])
        chassis = self._chassis(root)
        snap["thermal"] = self._thermal(chassis)
        snap["power"] = self._power(chassis)
        snap["firmware"] = self._firmware(root)
        snap["manager"] = self._manager(root)
        snap["sel_entries"] = self._sel(snap["system"], snap["manager"])
        snap["raw"] = self.client.raw
        return snap

    # -- areas ---------------------------------------------------------

    def _first_member(self, root: dict, key: str) -> dict | None:
        uri = _link(root, key)
        if not uri:
            self.missing.append(f"{key} link on service root")
            return None
        members = self.client.get_collection_members(uri)
        if not members:
            self.missing.append(f"{key} collection empty or absent ({uri})")
            return None
        return members[0]

    def _system(self, root: dict) -> dict:
        sysres = self._first_member(root, "Systems")
        if sysres is None:
            return {}
        health, state = _status(sysres)
        return {
            "uri": sysres.get("@odata.id", ""),
            "health": health,
            "state": state,
            "power_state": sysres.get("PowerState", ""),
            "manufacturer": sysres.get("Manufacturer", ""),
            "model": sysres.get("Model", ""),
            "serial": sysres.get("SerialNumber", ""),
            "processor_summary": sysres.get("ProcessorSummary") or {},
            "memory_summary": sysres.get("MemorySummary") or {},
            "_resource": sysres,
        }

    def _processors(self, system: dict) -> list[dict]:
        uri = _link(system.get("_resource"), "Processors")
        if not uri:
            self.missing.append("Processors link on System")
            return []
        out = []
        for p in self.client.get_collection_members(uri):
            health, state = _status(p)
            out.append({
                "id": p.get("Id", ""), "model": p.get("Model", ""),
                "processor_type": p.get("ProcessorType", ""),
                "health": health, "state": state,
                "uri": p.get("@odata.id", ""),
            })
        return out

    def _memory(self, system: dict) -> list[dict]:
        uri = _link(system.get("_resource"), "Memory")
        if not uri:
            self.missing.append("Memory link on System")
            return []
        out = []
        for m in self.client.get_collection_members(uri):
            health, state = _status(m)
            out.append({
                "id": m.get("Id", ""),
                "capacity_mib": m.get("CapacityMiB", 0),
                "health": health, "state": state,
                "uri": m.get("@odata.id", ""),
            })
        return out

    def _drives(self, system: dict) -> list[dict]:
        uri = _link(system.get("_resource"), "Storage")
        if not uri:
            self.missing.append("Storage link on System")
            return []
        out = []
        for storage in self.client.get_collection_members(uri):
            drives_uri = _link(storage, "Drives")
            if not drives_uri:
                # Drives may be an inline array of links in some schemas.
                for dref in storage.get("Drives", []) or []:
                    duri = dref.get("@odata.id") if isinstance(dref, dict) else None
                    if duri:
                        d = self.client.get(duri)
                        if d:
                            out.append(self._drive(d))
                continue
            for d in self.client.get_collection_members(drives_uri):
                out.append(self._drive(d))
        return out

    @staticmethod
    def _drive(d: dict) -> dict:
        health, state = _status(d)
        return {
            "id": d.get("Id", ""),
            "capacity_bytes": d.get("CapacityBytes", 0),
            "life_percent": d.get("PredictedMediaLifeLeftPercent"),
            "health": health, "state": state,
            "uri": d.get("@odata.id", ""),
        }

    def _nics(self, system: dict) -> list[dict]:
        uri = _link(system.get("_resource"), "EthernetInterfaces")
        if not uri:
            self.missing.append("EthernetInterfaces link on System")
            return []
        out = []
        for n in self.client.get_collection_members(uri):
            health, state = _status(n)
            out.append({
                "id": n.get("Id", ""),
                "link_status": n.get("LinkStatus", ""),
                "mac": n.get("MACAddress", ""),
                "health": health, "state": state,
                "uri": n.get("@odata.id", ""),
            })
        return out

    def _chassis(self, root: dict) -> dict | None:
        return self._first_member(root, "Chassis")

    def _thermal(self, chassis: dict | None) -> dict:
        empty = {"schema": "missing", "temperatures": [], "fans": []}
        if chassis is None:
            return empty
        sub_uri = _link(chassis, "ThermalSubsystem")
        if sub_uri:
            sub = self.client.get(sub_uri)
            if sub is not None:
                return self._thermal_subsystem(chassis, sub, sub_uri)
        legacy_uri = _link(chassis, "Thermal")
        if legacy_uri:
            th = self.client.get(legacy_uri)
            if th is not None:
                temps = []
                for t in th.get("Temperatures", []) or []:
                    health, _ = _status(t)
                    temps.append({
                        "name": t.get("Name", ""),
                        "reading_c": t.get("ReadingCelsius"),
                        "upper_critical_c": t.get("UpperThresholdCritical"),
                        "health": health, "uri": legacy_uri,
                    })
                fans = []
                for f in th.get("Fans", []) or []:
                    health, state = _status(f)
                    fans.append({
                        "name": f.get("Name", ""),
                        "speed": f.get("Reading"),
                        "unit": "RPM", "health": health, "state": state,
                        "uri": legacy_uri,
                    })
                return {"schema": "legacy", "temperatures": temps, "fans": fans}
        self.missing.append("Thermal/ThermalSubsystem on Chassis")
        return empty

    def _thermal_subsystem(self, chassis: dict, sub: dict, sub_uri: str) -> dict:
        temps: list[dict] = []
        sensors_uri = _link(chassis, "Sensors")
        if sensors_uri:
            for s in self.client.get_collection_members(sensors_uri):
                if s.get("ReadingType") != "Temperature":
                    continue
                health, _ = _status(s)
                upper = ((s.get("Thresholds") or {}).get("UpperCritical") or {})
                temps.append({
                    "name": s.get("Name", ""),
                    "reading_c": s.get("Reading"),
                    "upper_critical_c": upper.get("Reading"),
                    "health": health, "uri": s.get("@odata.id", ""),
                })
        if not temps:
            metrics = sub.get("ThermalMetrics") or {}
            summary = metrics.get("TemperatureSummaryCelsius") or {}
            if summary.get("Reading") is not None:
                temps.append({
                    "name": "TemperatureSummaryCelsius",
                    "reading_c": summary.get("Reading"),
                    "upper_critical_c": summary.get("UpperThresholdCritical"),
                    "health": "", "uri": sub_uri,
                })
        fans: list[dict] = []
        fans_uri = _link(sub, "Fans")
        if fans_uri:
            for f in self.client.get_collection_members(fans_uri):
                health, state = _status(f)
                speed, unit = _fan_speed(f)
                fans.append({
                    "name": f.get("Name", ""), "speed": speed, "unit": unit,
                    "health": health, "state": state,
                    "uri": f.get("@odata.id", ""),
                })
        return {"schema": "subsystem", "temperatures": temps, "fans": fans}

    def _power(self, chassis: dict | None) -> dict:
        empty = {"schema": "missing", "psus": [], "power_watts": None,
                 "redundancy": None}
        if chassis is None:
            return empty
        sub_uri = _link(chassis, "PowerSubsystem")
        if sub_uri:
            sub = self.client.get(sub_uri)
            if sub is not None:
                psus = []
                psus_uri = _link(sub, "PowerSupplies")
                if psus_uri:
                    for p in self.client.get_collection_members(psus_uri):
                        health, state = _status(p)
                        psus.append({
                            "name": p.get("Name", ""), "health": health,
                            "state": state, "uri": p.get("@odata.id", ""),
                        })
                metrics = sub.get("PowerMetrics") or {}
                metrics_uri = _link(sub, "PowerMetrics")
                if metrics_uri:
                    metrics = self.client.get(metrics_uri) or {}
                watts = None
                for key in ("PowerConsumedWatts", "PowerWatts",
                            "ReadingWatts", "PowerReadingWatts"):
                    if isinstance(metrics, dict) and metrics.get(key) is not None:
                        watts = metrics[key]
                        break
                return {"schema": "subsystem", "psus": psus,
                        "power_watts": watts,
                        "redundancy": _redundancy(sub)}
        legacy_uri = _link(chassis, "Power")
        if legacy_uri:
            pw = self.client.get(legacy_uri)
            if pw is not None:
                psus = []
                for p in pw.get("PowerSupplies", []) or []:
                    health, state = _status(p)
                    psus.append({
                        "name": p.get("Name", ""), "health": health,
                        "state": state, "uri": legacy_uri,
                    })
                watts = None
                for pc in pw.get("PowerControl", []) or []:
                    if pc.get("PowerConsumedWatts") is not None:
                        watts = pc["PowerConsumedWatts"]
                        break
                return {"schema": "legacy", "psus": psus,
                        "power_watts": watts, "redundancy": _redundancy(pw)}
        self.missing.append("Power/PowerSubsystem on Chassis")
        return empty

    def _firmware(self, root: dict) -> list[dict]:
        us_uri = _link(root, "UpdateService")
        if not us_uri:
            self.missing.append("UpdateService link on service root")
            return []
        us = self.client.get(us_uri)
        inv_uri = _link(us, "FirmwareInventory")
        if not inv_uri:
            self.missing.append("FirmwareInventory link on UpdateService")
            return []
        out = []
        for fw in self.client.get_collection_members(inv_uri):
            out.append({
                "id": fw.get("Id", ""), "name": fw.get("Name", ""),
                "version": fw.get("Version", ""),
                "uri": fw.get("@odata.id", ""),
            })
        return out

    def _manager(self, root: dict) -> dict:
        mgr = self._first_member(root, "Managers")
        if mgr is None:
            return {}
        health, state = _status(mgr)
        return {
            "uri": mgr.get("@odata.id", ""), "health": health, "state": state,
            "firmware_version": mgr.get("FirmwareVersion", ""),
            "datetime": mgr.get("DateTime", ""),
            "_resource": mgr,
        }

    def _sel(self, system: dict, manager: dict) -> list[dict]:
        entries: list[dict] = []
        for owner in (system.get("_resource"), manager.get("_resource")):
            ls_uri = _link(owner, "LogServices")
            if not ls_uri:
                continue
            for ls in self.client.get_collection_members(ls_uri):
                entries_uri = _link(ls, "Entries")
                if not entries_uri:
                    continue
                for e in self.client.get_collection_members(entries_uri):
                    entries.append({
                        "created": e.get("Created", ""),
                        "severity": e.get("Severity", ""),
                        "message_id": e.get("MessageId", ""),
                        "message": e.get("Message", ""),
                        "uri": e.get("@odata.id", ""),
                    })
        if not entries:
            self.missing.append("LogServices entries (System/Manager)")
        return entries


def _redundancy(power_obj: dict) -> bool | None:
    """True when a redundancy group reports OK; None when not reported.

    Legacy Power uses "Redundancy"; PowerSubsystem uses
    "PowerSupplyRedundancy" (seen in DMTF public-rackmount1).
    """
    for key in ("Redundancy", "PowerSupplyRedundancy"):
        for r in power_obj.get(key, []) or []:
            health, _ = _status(r)
            if health:
                return health == "OK"
    return None


def _fan_speed(fan: dict) -> tuple[object, str]:
    """Normalize fan speed across schemas.

    Newer Fan resources carry SpeedPercent as an object
    {DataSourceUri, Reading, SpeedRPM} (DMTF public-rackmount1);
    prefer SpeedRPM, fall back to Reading (percent).
    """
    rpm = fan.get("SpeedRPM")
    if isinstance(rpm, (int, float)):
        return rpm, "RPM"
    sp = fan.get("SpeedPercent")
    if isinstance(sp, dict):
        if isinstance(sp.get("SpeedRPM"), (int, float)):
            return sp["SpeedRPM"], "RPM"
        return sp.get("Reading"), "percent"
    if isinstance(sp, (int, float)):
        return sp, "percent"
    return None, "RPM"


def public_snapshot(snap: dict) -> dict:
    """Snapshot without private _resource keys, safe to serialize/diff."""
    out = {}
    for k, v in snap.items():
        if k == "raw":
            continue
        if isinstance(v, dict):
            out[k] = {kk: vv for kk, vv in v.items() if not kk.startswith("_")}
        else:
            out[k] = v
    return out
