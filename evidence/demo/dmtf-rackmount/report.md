# Redfish Qualification Report — FAIL

- **Target:** http://127.0.0.1:8322
- **Profile:** dmtf-public-rackmount1
- **Mode:** onboarding
- **Generated:** 2026-12-05T00:13:40Z (redfish-qual 1.1.0)
- **Result:** 10 pass, 3 warn, 1 fail, 2 skip — exit code 2
- **Redfish requests:** 18

| Check | Status | Evidence |
|---|---|---|
| CONN-01 Service root reachable | PASS | HTTP 200 from /redfish/v1/, RedfishVersion 1.15.0 |
| AUTH-01 Authentication | WARN | Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously |
| SYS-01 System health | PASS | Health=OK, State=Enabled |
| SYS-02 Power state | PASS | PowerState=On (expected On) |
| INV-01 CPU inventory | PASS | 1 populated CPU(s): Multi-Core Intel(R) Xeon(R) processor 7xxx Series; 1 absent socket(s) ignored; accelerators present: FPGA1 |
| INV-02 Memory inventory | PASS | 3 populated DIMMs, 96 GiB total; 1 empty slot(s) ignored |
| INV-03 Storage inventory | SKIP | Skipped: no Drive resources collected |
| INV-04 NIC inventory | PASS | 4 interfaces, 3 LinkUp: 12446A3B0411=LinkUp, 12446A3B8890=LinkUp, VLAN1=LinkUp, ToManager=? |
| FW-01 Firmware vs baseline | PASS | bios BIOS P79 v1.45 >= P79 v1.40; bmc BMC 1.45.455b66-rev4 >= 1.40 |
| THM-01 Temperatures | PASS | 1 sensors (subsystem schema); hottest Battery #1 Temperature 33C (critical 60C) |
| THM-02 Fans | PASS | 4 fans, speeds 1490-2400 RPM, 45-45 percent |
| PWR-01 PSUs | WARN | 1 populated PSUs (0 OK), redundancy=True; 1 empty bay(s) ignored \| Power Supply Bay 1 Warning |
| PWR-02 Power draw | SKIP | Skipped: no power consumption reported |
| SEL-01 Event log severity | FAIL | 3 Critical entr(ies) last 7 days; first: 0x592A28 'Temperature threshold exceeded' at 2012-03-07T14:44:00Z (window: 0 in, 3 before, 0 future, 0 unparseable; BMC clock is off by 370187127s; timestamps may be unreliable, entries before the window counted) |
| SEL-02 Repeated events | PASS | No MessageId repeats more than 3x last 7 days (window: 0 in, 3 before, 0 future, 0 unparseable; BMC clock is off by 370187127s; timestamps may be unreliable, entries before the window counted) |
| BMC-01 BMC health | WARN | Manager health=OK, firmware=1.45.455b66-rev4, clock skew 370187127s (tolerance 300s) \| clock skew 370187127s exceeds tolerance |

## Findings and remediation

### AUTH-01 Authentication — WARN
- Evidence: Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously
- Resource: `/redfish/v1/`
- Next step: Use HTTPS and rotate default BMC credentials before onboarding.

### INV-03 Storage inventory — SKIP
- Evidence: Skipped: no Drive resources collected
- Next step: Confirm the BMC exposes this resource; re-run after enabling it.

### PWR-01 PSUs — WARN
- Evidence: 1 populated PSUs (0 OK), redundancy=True; 1 empty bay(s) ignored | Power Supply Bay 1 Warning
- Resource: `/redfish/v1/Chassis/1U/PowerSubsystem/PowerSupplies/Bay1`
- Next step: Confirm redundancy state in the vendor tool.

### PWR-02 Power draw — SKIP
- Evidence: Skipped: no power consumption reported
- Next step: Confirm the BMC exposes this resource; re-run after enabling it.

### SEL-01 Event log severity — FAIL
- Evidence: 3 Critical entr(ies) last 7 days; first: 0x592A28 'Temperature threshold exceeded' at 2012-03-07T14:44:00Z (window: 0 in, 3 before, 0 future, 0 unparseable; BMC clock is off by 370187127s; timestamps may be unreliable, entries before the window counted)
- Resource: `/redfish/v1/Systems/437XR1138R2/LogServices/Log1/Entries/1`
- Next step: Root-cause the Critical event before onboarding; attach this report to the vendor ticket with the SEL extract.

### BMC-01 BMC health — WARN
- Evidence: Manager health=OK, firmware=1.45.455b66-rev4, clock skew 370187127s (tolerance 300s) | clock skew 370187127s exceeds tolerance
- Resource: `/redfish/v1/Managers/BMC`
- Next step: Sync the BMC clock (NTP): skewed BMC time breaks SEL correlation during vendor investigations.

## Host summary

- System: Contoso 3500 (serial 437XR1138R2)
- CPUs: 3, DIMMs: 4, drives: 0, NICs: 4
- Thermal schema: subsystem, power schema: subsystem

Raw Redfish responses for every check are saved alongside this report in `raw/` as evidence.
