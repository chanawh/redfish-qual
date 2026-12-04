# Redfish Qualification Report — WARN

- **Target:** http://127.0.0.1:8322
- **Profile:** gpu-server-8x
- **Mode:** post-repair
- **Generated:** 2026-12-04T23:30:04Z (redfish-qual 1.0.0)
- **Result:** 15 pass, 1 warn, 0 fail, 0 skip — exit code 1

| Check | Status | Evidence |
|---|---|---|
| CONN-01 Service root reachable | PASS | HTTP 200 from /redfish/v1/, RedfishVersion 1.16.0 |
| AUTH-01 Authentication | WARN | Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously |
| SYS-01 System health | PASS | Health=OK, State=Enabled |
| SYS-02 Power state | PASS | PowerState=On (expected On) |
| INV-01 CPU inventory | PASS | 2 populated CPU(s): Intel Xeon Platinum 8480+; Intel Xeon Platinum 8480+ |
| INV-02 Memory inventory | PASS | 32 populated DIMMs, 2048 GiB total |
| INV-03 Storage inventory | PASS | 4 populated drives, 3576 GiB total |
| INV-04 NIC inventory | PASS | 2 interfaces, 1 LinkUp: NIC1=LinkUp, NIC2=LinkDown |
| FW-01 Firmware vs baseline | PASS | bios 2.12.0 >= 2.10.0; bmc 7.10.00 >= 7.00.00; nic 22.31.1014 >= 22.31.1014 |
| THM-01 Temperatures | PASS | 4 sensors (legacy schema); hottest GPU0 Temp 71C (critical 95C) |
| THM-02 Fans | PASS | 8 fans, speeds 4500-4500 RPM |
| PWR-01 PSUs | PASS | 4 populated PSUs (4 OK), redundancy=True |
| PWR-02 Power draw | PASS | 1450 W within expected 400-3000 W |
| SEL-01 Event log severity | PASS | No Critical entries since repair time 2026-12-04T00:00:00Z (0 entries in window) |
| SEL-02 Repeated events | PASS | No MessageId repeats more than 3x since repair time 2026-12-04T00:00:00Z |
| BMC-01 BMC health | PASS | Manager health=OK, firmware=7.10.00, clock skew 0s (tolerance 300s) |

## Findings and remediation

### AUTH-01 Authentication — WARN
- Evidence: Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously
- Resource: `/redfish/v1/`
- Next step: Use HTTPS and rotate default BMC credentials before onboarding.

## Post-repair comparison

Baseline: 2026-12-04T23:30:03Z (verdict FAIL)

### Fixed by the repair
- INV-02 Memory inventory: FAIL -> PASS — 32 populated DIMMs, 2048 GiB total
- FW-01 Firmware vs baseline: FAIL -> PASS — bios 2.12.0 >= 2.10.0; bmc 7.10.00 >= 7.00.00; nic 22.31.1014 >= 22.31.1014
- PWR-01 PSUs: FAIL -> PASS — 4 populated PSUs (4 OK), redundancy=True
- SEL-01 Event log severity: FAIL -> PASS — No Critical entries since repair time 2026-12-04T00:00:00Z (0 entries in window)

### Regressions
- none

### Still failing
- none

### Improved to warning
- none

### Carried warnings (unchanged, not repair scope)
- AUTH-01 Authentication: WARN -> WARN — Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously

### Inventory differences
- firmware bios: 2.9.0 -> 2.12.0

## Host summary

- System: Contoso GPU Server 8x (serial SN-0001)
- CPUs: 2, DIMMs: 32, drives: 4, NICs: 2
- Thermal schema: legacy, power schema: legacy

Raw Redfish responses for every check are saved alongside this report in `raw/` as evidence.
