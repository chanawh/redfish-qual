# Redfish Qualification Report — WARN

- **Target:** http://127.0.0.1:8322
- **Profile:** gpu-server-8x
- **Mode:** onboarding
- **Generated:** 2026-12-05T00:13:41Z (redfish-qual 1.1.0)
- **Result:** 15 pass, 1 warn, 0 fail, 0 skip — exit code 1
- **Redfish requests:** 67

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
| FW-01 Firmware vs baseline | PASS | bios bios 2.12.0 >= 2.10.0; bmc bmc 7.10.00 >= 7.00.00; nic nic1 22.31.1014 >= 22.31.1014 |
| THM-01 Temperatures | PASS | 4 sensors (legacy schema); hottest GPU0 Temp 71C (critical 95C) |
| THM-02 Fans | PASS | 8 fans, speeds 4500-4500 RPM |
| PWR-01 PSUs | PASS | 4 populated PSUs (4 OK), redundancy=True |
| PWR-02 Power draw | PASS | 1450 W within expected 400-3000 W |
| SEL-01 Event log severity | PASS | No Critical entries last 7 days (2 entries counted; window: 2 in, 0 before, 0 future, 0 unparseable) |
| SEL-02 Repeated events | PASS | No MessageId repeats more than 3x last 7 days (window: 2 in, 0 before, 0 future, 0 unparseable) |
| BMC-01 BMC health | PASS | Manager health=OK, firmware=7.10.00, clock skew 0s (tolerance 300s) |

## Findings and remediation

### AUTH-01 Authentication — WARN
- Evidence: Authenticated session established; plain HTTP (credentials and data unencrypted); no credentials supplied; service answered anonymously
- Resource: `/redfish/v1/`
- Next step: Use HTTPS and rotate default BMC credentials before onboarding.

## Host summary

- System: Contoso GPU Server 8x (serial SN-0001)
- CPUs: 2, DIMMs: 32, drives: 4, NICs: 2
- Thermal schema: legacy, power schema: legacy

Raw Redfish responses for every check are saved alongside this report in `raw/` as evidence.
