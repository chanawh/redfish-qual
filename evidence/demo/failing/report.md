# Redfish Qualification Report — FAIL

- **Target:** http://127.0.0.1:8322
- **Profile:** gpu-server-8x
- **Mode:** onboarding
- **Generated:** 2026-12-05T00:13:42Z (redfish-qual 1.1.0)
- **Result:** 11 pass, 1 warn, 4 fail, 0 skip — exit code 2
- **Redfish requests:** 68

| Check | Status | Evidence |
|---|---|---|
| CONN-01 Service root reachable | PASS | HTTP 200 from /redfish/v1/, RedfishVersion 1.16.0 |
| AUTH-01 Authentication | WARN | Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously |
| SYS-01 System health | PASS | Health=OK, State=Enabled |
| SYS-02 Power state | PASS | PowerState=On (expected On) |
| INV-01 CPU inventory | PASS | 2 populated CPU(s): Intel Xeon Platinum 8480+; Intel Xeon Platinum 8480+ |
| INV-02 Memory inventory | FAIL | 32 populated DIMMs, 2048 GiB total \| DIMM7 health=Critical, state=Enabled |
| INV-03 Storage inventory | PASS | 4 populated drives, 3576 GiB total |
| INV-04 NIC inventory | PASS | 2 interfaces, 1 LinkUp: NIC1=LinkUp, NIC2=LinkDown |
| FW-01 Firmware vs baseline | FAIL | bios bios 2.9.0 < minimum 2.10.0; bmc bmc 7.10.00 >= 7.00.00; nic nic1 22.31.1014 >= 22.31.1014 |
| THM-01 Temperatures | PASS | 4 sensors (legacy schema); hottest GPU0 Temp 71C (critical 95C) |
| THM-02 Fans | PASS | 8 fans, speeds 4500-4500 RPM |
| PWR-01 PSUs | FAIL | 4 populated PSUs (3 OK), redundancy=False \| PSU2 health=Critical, state=Enabled; redundancy group not OK |
| PWR-02 Power draw | PASS | 1450 W within expected 400-3000 W |
| SEL-01 Event log severity | FAIL | 1 Critical entr(ies) last 7 days; first: Memory.1.0.DIMMFailure 'DIMM7 uncorrectable ECC error' at 2026-12-03T10:00:00Z (window: 3 in, 0 before, 0 future, 0 unparseable) |
| SEL-02 Repeated events | PASS | No MessageId repeats more than 3x last 7 days (window: 3 in, 0 before, 0 future, 0 unparseable) |
| BMC-01 BMC health | PASS | Manager health=OK, firmware=7.10.00, clock skew 0s (tolerance 300s) |

## Findings and remediation

### AUTH-01 Authentication — WARN
- Evidence: Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously
- Resource: `/redfish/v1/`
- Next step: Use HTTPS and rotate default BMC credentials before onboarding.

### INV-02 Memory inventory — FAIL
- Evidence: 32 populated DIMMs, 2048 GiB total | DIMM7 health=Critical, state=Enabled
- Resource: `/redfish/v1/Systems/1/Memory/DIMM1`
- Next step: Reseat/replace the flagged DIMM, then re-run; a missing DIMM after repair means the slot or CPU channel needs vendor investigation.

### FW-01 Firmware vs baseline — FAIL
- Evidence: bios bios 2.9.0 < minimum 2.10.0; bmc bmc 7.10.00 >= 7.00.00; nic nic1 22.31.1014 >= 22.31.1014
- Resource: `/redfish/v1/UpdateService/FirmwareInventory/bios`
- Next step: Update every flagged component to the baseline (or newer) before onboarding; re-run to verify.

### PWR-01 PSUs — FAIL
- Evidence: 4 populated PSUs (3 OK), redundancy=False | PSU2 health=Critical, state=Enabled; redundancy group not OK
- Resource: `/redfish/v1/Chassis/1/Power`
- Next step: Replace the failed PSU and confirm redundancy is restored before onboarding; a single-PSU host has no power fault tolerance.

### SEL-01 Event log severity — FAIL
- Evidence: 1 Critical entr(ies) last 7 days; first: Memory.1.0.DIMMFailure 'DIMM7 uncorrectable ECC error' at 2026-12-03T10:00:00Z (window: 3 in, 0 before, 0 future, 0 unparseable)
- Resource: `/redfish/v1/Systems/1/LogServices/Log1/Entries/3`
- Next step: Root-cause the Critical event before onboarding; attach this report to the vendor ticket with the SEL extract.

## Host summary

- System: Contoso GPU Server 8x (serial SN-0001)
- CPUs: 2, DIMMs: 32, drives: 4, NICs: 2
- Thermal schema: legacy, power schema: legacy

Raw Redfish responses for every check are saved alongside this report in `raw/` as evidence.
