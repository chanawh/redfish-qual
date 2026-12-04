# Troubleshooting notes

For every fault this tool detects: the symptom, how the tool detects it,
the likely real-world causes, and the next escalation step. Written from
the fault-injection suite (`tests/conftest.py`) and the run against the
DMTF public-rackmount1 mockup. Full check list and thresholds are in the
README; this file is the vendor-investigation thinking behind each check.

## DIMM health Critical (INV-02)

- **Symptom:** host runs, but one DIMM reports Critical health; often
  preceded by correctable ECC errors climbing in the SEL.
- **Detection:** Memory collection crawl; any populated DIMM with
  Health=Critical fails INV-02 and is named in the evidence.
- **Likely causes:** failing DRAM cell, marginal DIMM seating, dirty
  slot contacts, CPU memory-channel issue (same slot fails with a known
  good DIMM).
- **Escalation:** reseat once; if the fault follows the DIMM to another
  slot, replace the DIMM. If it stays with the slot, open a vendor case
  for board/CPU investigation with the SEL extract and this report.

## DIMM count or capacity below profile (INV-02)

- **Symptom:** host sees less memory than ordered; no Critical health.
- **Detection:** populated-DIMM count and summed CapacityMiB compared to
  the YAML profile. Empty slots (State Absent) are excluded, so a real
  shortfall means a populated slot is not training.
- **Likely causes:** DIMM not seated, DIMM in the wrong slot for the
  population rules, disabled memory channel, wrong DIMM shipped.
- **Escalation:** verify population order against the platform manual;
  swap in a known-good DIMM. Post-repair mode flags a DIMM that was
  present before and missing after — that pattern means the repair
  disturbed the slot.

## PSU failed, redundancy lost (PWR-01)

- **Symptom:** host still runs on the surviving PSU; one power fault
  away from an outage.
- **Detection:** populated PSUs checked for Critical health; redundancy
  group read from legacy `Redundancy` or subsystem
  `PowerSupplyRedundancy`.
- **Likely causes:** PSU failure, AC feed loss to one PSU, PSU not fully
  seated, firmware misreporting (check the PSU LED and input voltage
  before condemning the unit).
- **Escalation:** confirm AC input first (cheapest cause), then swap the
  PSU. Re-run in post-repair mode: the verdict requires redundancy
  restored, not just the new PSU present.

## Temperature at or over critical (THM-01)

- **Symptom:** sensor at/above its critical threshold, often with fan
  speeds pinned at maximum.
- **Detection:** every sensor compared to its own UpperThresholdCritical
  minus the profile margin; at critical fails, inside the margin warns,
  a null reading warns (sensor or BMC firmware fault).
- **Likely causes:** failed fan, blocked airflow, heatsink not torqued,
  failed thermal interface material, inlet air hotter than spec. A
  sensor at critical on an idle host points to cooling hardware, not
  workload.
- **Escalation:** correlate with THM-02 (fan state) and PWR-02 (draw).
  Do not onboard; fix cooling first, then re-qualify under load.

## Fan at 0 RPM (THM-02)

- **Symptom:** one fan stopped; remaining fans compensate until they
  cannot.
- **Detection:** populated fans checked for zero speed in either unit
  (RPM or percent; newer schemas report SpeedPercent as an object with
  an embedded SpeedRPM, which the collector normalizes).
- **Likely causes:** fan motor failure, fan not seated in its connector,
  fan controller fault.
- **Escalation:** reseat, then replace. Verify spin-up and temperature
  recovery in the post-repair run.

## Firmware below baseline (FW-01)

- **Symptom:** BIOS/BMC/NIC older than the fleet minimum.
- **Detection:** FirmwareInventory versions compared numerically
  (2.9.0 < 2.10.0 — string comparison would miss this) against the YAML
  baseline.
- **Likely causes:** new hardware shipped with older firmware, a repair
  board swapped in with old firmware, an update that silently failed.
- **Escalation:** update to baseline or newer, then re-run. Post-repair
  inventory diffs catch firmware that changed unexpectedly during a
  repair.

## Critical SEL entries in window (SEL-01)

- **Symptom:** the BMC logged a Critical event recently.
- **Detection:** System and Manager log entries inside the lookback
  window (default 7 days; post-repair mode counts only entries at/after
  the repair time, so the original fault's entry does not fail the
  repaired host).
- **Likely causes:** the underlying hardware fault the entry names;
  stale entries from before a repair are excluded by the window.
- **Escalation:** root-cause the named event; attach the markdown report
  and `raw/` evidence to the vendor ticket.

## Repeated SEL MessageId (SEL-02)

- **Symptom:** the same event fires again and again — a flapping link, a
  marginal DIMM, thermal cycling.
- **Detection:** MessageId frequency in the window over the profile
  limit (known-benign IDs can be allow-listed in the profile).
- **Likely causes:** intermittent faults that single snapshots miss.
- **Escalation:** correlate entry timestamps with workload and with the
  other checks; intermittent faults need trend data, not one snapshot —
  the scorecard aggregates repeats across runs.

## NIC link down (INV-04)

- **Symptom:** fewer links up than the profile requires.
- **Detection:** EthernetInterfaces LinkStatus against the profile's
  minimum link-up count.
- **Likely causes:** cabling, switch port down or misconfigured, NIC not
  seated, transceiver failure.
- **Escalation:** check the switch side first (port state, optics),
  then swap cable/transceiver, then the NIC. Verify link before imaging
  the host.

## Drive failed or missing (INV-03)

- **Symptom:** drive Critical, or populated count below profile.
- **Detection:** Storage → Drives crawl; health and count vs profile.
- **Likely causes:** drive failure, backplane slot fault, drive not
  seated.
- **Escalation:** replace the drive, verify rebuild completes, re-run.

## Power draw outside expected range (PWR-02)

- **Symptom:** watts far from the profile band for this host class.
- **Detection:** PowerControl/PowerMetrics consumption vs profile range;
  warns rather than fails because load varies.
- **Likely causes:** stuck fan at full speed, mis-seated component,
  wrong PSU rating, unexpected workload.
- **Escalation:** correlate with THM-01/THM-02 before treating it as a
  power fault.

## BMC clock skew (BMC-01)

- **Symptom:** BMC time far from host time (the DMTF mockup's clock is
  set in 2015 — skew 370,187,127s in the demo run).
- **Detection:** Manager DateTime vs collector time, profile tolerance.
- **Likely causes:** no NTP configured, BMC reset to defaults, dead RTC
  battery.
- **Escalation:** configure NTP. Skewed BMC time silently breaks SEL
  correlation during every later vendor investigation, so fix it at
  onboarding.

## Missing thermal or power resource (THM/PWR SKIP)

- **Symptom:** chassis exposes no Thermal/ThermalSubsystem or
  Power/PowerSubsystem.
- **Detection:** collector records the missing resource; checks SKIP
  with a reason instead of passing silently or crashing.
- **Likely causes:** BMC firmware with Redfish thermal/power disabled,
  older BMC with partial Redfish coverage, wrong chassis selected in a
  multi-chassis system.
- **Escalation:** check BMC firmware level and Redfish service
  configuration; qualify thermals via vendor tooling until the resource
  exists, and record the gap in the ticket.

## Schema quirks found against real DMTF data

- Empty CPU sockets, DIMM slots, drive bays and PSU bays report
  State Absent and are excluded from populated counts (noted in
  evidence). Accelerators (ProcessorType GPU/FPGA) share the Processors
  collection and are not counted as CPUs.
- Newer Fan resources report SpeedPercent as an object
  {DataSourceUri, Reading, SpeedRPM}; the collector prefers SpeedRPM
  and falls back to percent.
- PowerSubsystem names its redundancy group PowerSupplyRedundancy;
  legacy Power uses Redundancy. Both are read.
- Some BMCs expose no Storage link on the System resource; INV-03 then
  SKIPs with the reason recorded.
