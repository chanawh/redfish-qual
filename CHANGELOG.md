# Changelog

## v1.1.0 — 2026-12-04

- Fix 1: post-repair verdict no longer masks current FAILs. Checks that
  were SKIP or absent in the baseline and now FAIL/WARN are reported as
  new failures/new warnings and move the verdict; PASS→SKIP is reported
  as lost coverage (WARN); FAIL→SKIP counts as still failing.
- Fix 2: exit-code contract enforced. Profiles and firmware baselines
  are validated with named-key errors; one top-level handler maps bad
  input and click usage errors to exit 3 (TOOL ERROR, no tracebacks);
  baseline reports are validated before use; each check is
  crash-isolated (SKIP + tool-error record, exit 3 unless a real FAIL
  wins with exit 2).
- Fix 3: FW-01 matching is token-based (no more substring false hits
  like nic→Electronics), numeric suffixes fold into component
  families (NIC1/NIC2), every match is evaluated and named in
  evidence, missing versions WARN instead of crashing, and the
  baseline YAML can override match aliases per component.
- Fix 4: SEL window classifies entries (in / before / future /
  unparseable) and reports the counts. Future-dated entries are
  counted, not dropped; when BMC clock skew exceeds the window
  length, before-window entries are counted too and the evidence
  flags timestamps as unreliable (post-repair mode notes when the
  repair-time comparison is unreliable). A BMC reset to 2015 can no
  longer hide Critical events from SEL-01.
- Fix 5: $expand implemented (the docstring previously claimed it).
  When the service root advertises ExpandAll, collections are fetched
  once with ?$expand=.($levels=1); errors or unexpanded links disable
  expansion for that host and fall back to per-member GETs. New
  --no-expand flag; reports print the Redfish request count so the
  saving is visible.
- Fix 6: INV-01 and INV-03 now surface Warning health (predictive
  failure) as WARN with remediation hints, matching INV-02. Drives
  below a profile-defined minimum media life
  (expected.storage.min_life_percent, off by default) also WARN where
  the BMC exposes PredictedMediaLifeLeftPercent.
- Fix 7: pre-release versions sort below their release. 2.10.0-rc1
  and 2.10.0a no longer satisfy a 2.10.0 minimum; 2.10.1-rc1 still
  does. Marker order: dev < alpha/bare letter < beta < pre < rc.
- Fix 8: client robustness. Transient failures (timeouts, connection
  errors, HTTP 502/503/504) retry with exponential backoff and
  jitter; 401/403/404 never retry. New opt-in --session-auth uses a
  Redfish session (X-Auth-Token, deleted on exit); Basic auth stays
  the default and the GET-only guarantee is documented in
  SECURITY.md.

## v1.0.0 — 2026-12-04

Initial release, built to the Redfish/BMC Qualification Tool spec.

- Read-only Redfish client (GET only, TLS verification on by default,
  retries, explicit timeout/auth/TLS/malformed-JSON errors, raw-response
  capture) and a link-following collector covering legacy Thermal/Power
  and newer ThermalSubsystem/PowerSubsystem + Sensors schemas.
- 16 checks (CONN-01, AUTH-01, SYS-01/02, INV-01..04, FW-01, THM-01/02,
  PWR-01/02, SEL-01/02, BMC-01), each PASS/WARN/FAIL/SKIP with evidence,
  remediation hint, and resource URI. YAML profiles and firmware
  baselines; numeric firmware version comparison.
- Onboarding and post-repair modes. Post-repair diffs against a baseline
  report (fixed / regressions / still failing / carried warnings /
  inventory diffs) and counts only SEL entries at/after the repair time.
- Console (rich), JSON, and markdown reports; raw Redfish responses
  saved as evidence. Exit codes 0/1/2/3.
- Provider scorecard: check-failure frequency, repeat failures, and
  repair-verification rate across report sets.
- 52 tests: a test per check ID, fault-injection mockup fixtures, unit
  tests (version comparison, profiles, SEL windows, compare, scorecard),
  and CLI end-to-end tests.
- Demo (`scripts/run_demo.py`) against the DMTF Redfish Mockup Server,
  including DMTF's public-rackmount1 mockup. Real-schema fixes from that
  data: SpeedPercent-object fans, PowerSupplyRedundancy naming,
  Absent-part exclusion, accelerator exclusion from CPU counts.
