# Contributing

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
.venv/bin/python -m pytest -q
```

## Ground rules

- **Read-only stays read-only.** No change may add a write verb
  (PATCH/POST/DELETE) to the Redfish client.
- **Every check ships with a fault-injection test.** Add the fault to
  `tests/conftest.py`'s mockup builder and a test in
  `tests/test_checks.py`. A check without a failing fixture is not done.
- **SKIP beats guessing.** When a BMC does not expose a resource, the
  check SKIPs with a reason — never a silent pass, never a false fail.
- **Thresholds live in YAML**, not in check code.
- **Evidence or it didn't happen.** Check results carry the resource URI
  and one-line evidence; reports must stay attachable to a vendor ticket.

## Demo

`scripts/run_demo.py` runs the demo scenarios against the DMTF Redfish
Mockup Server (set `DMTF_SERVER_DIR` to your checkout). Outputs land in
`evidence/demo/`.
