# redfish-qual

A Python CLI that audits a server's BMC over Redfish and produces a
pass/warn/fail onboarding and post-repair report with evidence. Built as
a portfolio project for fleet-infrastructure systems engineering work:
cluster bring-up qualification and post-repair validation.

**Onboarding mode** answers: is this new machine what we ordered, and is
it healthy? **Post-repair mode** answers: did the repair fix the
original fault, and did anything else change?

## Quick start

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
export REDFISH_USERNAME=qual REDFISH_PASSWORD=...   # or --prompt-password
.venv/bin/redfish-qual run --target https://10.0.0.5 \
    --profile profiles/example-server.yaml \
    --firmware-baseline profiles/firmware-baseline.yaml
```

Outputs land in `redfish-qual-out/`: `report.json` (machine-readable),
`report.md` (attachable to a vendor ticket), and `raw/` (every raw
Redfish response, saved as evidence).

Post-repair verification against the pre-repair report:

```bash
.venv/bin/redfish-qual run --target https://10.0.0.5 \
    --profile profiles/example-server.yaml --mode post-repair \
    --baseline redfish-qual-out/report.json \
    --repair-time 2026-12-04T00:00:00Z
```

Aggregate reports into a provider scorecard (failure frequency,
repeat failures, repair-verification rate):

```bash
.venv/bin/redfish-qual scorecard --reports redfish-qual-out/
```

Exit codes: `0` all pass, `1` warnings only, `2` any fail, `3` tool or
connection error.

## Sample output

A failing onboarding run (fault-injected: DIMM7 Critical, PSU2 failed,
BIOS below baseline, Critical SEL entry):

```
VERDICT: FAIL  (11 pass, 1 warn, 4 fail, 0 skip)  exit code 2
INV-02  FAIL  32 populated DIMMs, 2048 GiB total | DIMM7 health=Critical
PWR-01  FAIL  4 populated PSUs (3 OK), redundancy=False | PSU2 health=Critical
FW-01   FAIL  bios 2.9.0 < minimum 2.10.0
SEL-01  FAIL  1 Critical entr(ies) last 7 days; Memory.1.0.DIMMFailure
```

The same host after repair, in post-repair mode: `4 fixed, 0
regressions, 0 still failing`, with the BIOS change shown as an
inventory diff. Full reports: [docs/sample-report.md](docs/sample-report.md)
and `evidence/demo/`.

## How it works

```
BMC (Redfish) ──GET only──> client ──> collector ──> snapshot ──> checks ──> report
                             │            (follows links,     (16 checks,   (console /
                             │             saves raw JSON)     YAML-driven)  JSON / MD)
                             └─ evidence: raw/ per-resource JSON
post-repair: baseline report.json + current snapshot ──> compare ──> fixed /
             regressions / still failing / inventory diffs ──> verdict
```

- **Client** (`client.py`): GET-only, TLS verification on by default
  (`--insecure` for lab self-signed certs), retries, explicit
  timeout/auth/TLS/malformed-JSON errors, raw-response capture.
- **Collector** (`collector.py`): starts at `/redfish/v1/` and follows
  links instead of hardcoding vendor paths. Detects legacy
  (Thermal/Power) and newer (ThermalSubsystem/PowerSubsystem + Sensors)
  schemas. Missing resources are recorded so checks SKIP with a reason.
- **Checks** (`checks/`): 16 checks, each returning PASS/WARN/FAIL/SKIP
  with one-line evidence, a remediation hint, and the resource URI the
  evidence came from. Thresholds and expected counts live in YAML
  profiles, not code.
- **Compare** (`compare.py`): post-repair diff — fixed, regressions,
  still failing, carried warnings, inventory/firmware diffs. Only SEL
  entries at/after `--repair-time` count toward the verdict.

## Checks

| ID | Check | Pass criteria |
|---|---|---|
| CONN-01 | Service root reachable | HTTP 200, Redfish version reported |
| AUTH-01 | Authentication | Login succeeds; warns on default credentials or plain HTTP |
| SYS-01 | System health | Health OK, State Enabled |
| SYS-02 | Power state | Matches profile |
| INV-01 | CPU | Populated CPU count and model match profile |
| INV-02 | Memory | Populated DIMM count and capacity match; all OK |
| INV-03 | Storage | Populated drive count/capacity match; all OK |
| INV-04 | NICs | Expected interfaces present; required links up |
| FW-01 | Firmware vs baseline | BIOS/BMC/NIC at or above minimum (numeric compare) |
| THM-01 | Temperatures | Every sensor below critical minus margin; no null readings |
| THM-02 | Fans | Expected count, all healthy, none at 0 speed |
| PWR-01 | PSUs | Expected populated count, all OK, redundancy intact |
| PWR-02 | Power draw | Within profile range |
| SEL-01 | Event log severity | No Critical entries in window |
| SEL-02 | Repeated events | Warns when one MessageId repeats over the limit |
| BMC-01 | BMC health | Manager healthy; clock within tolerance |

Empty sockets/slots/bays (State Absent) and accelerators in the
Processors collection are excluded from populated counts and noted in
the evidence — real BMCs list them, and counting them produces false
failures. Per-fault reasoning: [docs/troubleshooting-notes.md](docs/troubleshooting-notes.md).

Collection follows links from the service root. When the root
advertises `ExpandAll`, collections are fetched once with
`?$expand=.($levels=1)` and fully expanded members are used as-is; an
error or link-only response disables expansion for that host and falls
back to per-member GETs (`--no-expand` skips it entirely). Reports
print the Redfish request count so the saving is visible.

## Testing and demo

```bash
.venv/bin/python -m pytest -q        # 85 tests: a test per check ID,
                                     # fault-injection fixtures, units, CLI
.venv/bin/python scripts/run_demo.py # demo vs the DMTF mockup server
```

The test suite builds DMTF-mockup-style JSON trees with injected faults
(DIMM Critical, DIMM missing, PSU failed, temperature over critical,
fan at 0 RPM, old firmware, Critical/flood SEL entries, missing thermal
resource, newer subsystem schema, absent parts, SpeedPercent-object
fans) and serves them locally. `scripts/run_demo.py` runs five
scenarios against the real DMTF Redfish Mockup Server, including DMTF's
own public-rackmount1 mockup. Committed demo evidence (reports, console
captures, scorecard) is in `evidence/demo/`, with a terminal recording
at `evidence/demo/demo.cast` (`asciinema play evidence/demo/demo.cast`);
raw response dumps and mockup trees regenerate on each demo run. CI
runs the full suite on Python 3.11 and 3.12 from a clean checkout.

## Honesty section

All results in this repo come from the DMTF Redfish Mockup Server
(public-rackmount1) and from locally built mockup fixtures with faults
injected by editing JSON. No real BMC hardware was used, and nothing
here implies production use. The mockup server speaks plain HTTP, so
AUTH-01 correctly warns on every demo run; against a real BMC the tool
defaults to HTTPS with TLS verification. What the mockups do prove:
link-following collection against two schema generations, absent-part
handling, numeric firmware comparison, SEL window logic, and the
post-repair verify loop — including quirks found only in DMTF's real
mockup data (SpeedPercent as an object, PowerSupplyRedundancy naming,
a 2015 BMC clock caught by BMC-01).

## Known limitations

- **BMC clock dependence.** SEL windows and the post-repair
  repair-time split trust BMC timestamps. The tool distrusts them
  when measured clock skew exceeds the window (future-dated entries
  are counted, and before-window entries count too with an explicit
  "timestamps may be unreliable" note), but a BMC clock that is wrong
  by less than the window can still misplace events. Fix the BMC
  clock (NTP) and re-run for a clean read.
- **Mockup-only validation.** Every result here is from the DMTF
  Mockup Server and injected-fault fixtures; no real BMC hardware
  was used. Vendor schema quirks beyond the two generations handled
  (legacy Thermal/Power, ThermalSubsystem/PowerSubsystem+Sensors)
  are untested, as are real session-auth endpoints and $expand
  behavior on production firmware.
- **One host per run.** Fleet fan-out is out of scope; the scorecard
  aggregates report files after the fact.

## Security

Read-only by construction (GET-only by default; opt-in
`--session-auth` adds one session POST/DELETE), TLS verification on
by default, credentials never persisted. Details:
[SECURITY.md](SECURITY.md).

## Repo layout

```
src/redfishqual/   cli.py client.py collector.py models.py profiles.py
                   checks/ (system, inventory, firmware, thermal, power,
                   eventlog, bmc) report.py compare.py scorecard.py
profiles/          example-server.yaml, firmware-baseline.yaml,
                   dmtf-public-rackmount1.yaml, dmtf-rackmount-baseline.yaml
tests/             conftest.py (fault-injection mockup builder + server)
                   test_checks.py test_units.py test_cli.py
scripts/           run_demo.py
docs/              sample-report.md, troubleshooting-notes.md
evidence/demo/     demo reports, console captures, scorecard
```

## Mapping to fleet-infrastructure work

| Fleet requirement | What this project shows |
|---|---|
| BMC/Redfish experience | Link-following Redfish client, both schema generations |
| Qualification tests | Onboarding mode: inventory, firmware, thermal, power, SEL vs profile |
| Post-repair validation | Baseline diff: fixed/regressions/inventory, repair-time SEL window |
| Automate in Python | The entire tool, 52-test suite, CI-shaped exit codes |
| Drive vendor investigations | Evidence-backed markdown reports with raw JSON attached |
| Document troubleshooting methods | docs/troubleshooting-notes.md |
| Provider reliability reviews | scorecard: failure frequency, repeat failures, repair-verification rate |
