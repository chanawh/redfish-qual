# Security

## Design

- **Read-only by construction.** The client issues GET requests only;
  there is no code path that sends PATCH, POST, or DELETE to a BMC.
- **TLS verification on by default.** `--insecure` is an explicit opt-in
  for lab BMCs with self-signed certificates.
- **Credentials are never persisted.** They come from
  `REDFISH_USERNAME`/`REDFISH_PASSWORD` or an interactive prompt, and
  are never written to reports, evidence files, or logs. Raw evidence
  contains response bodies only, no request headers.
- **No telemetry.** The tool talks only to the `--target` BMC.

## Reporting

This is a portfolio project, not a supported product. If you find a
security issue, open a GitHub issue on the repository. Do not include
real BMC credentials or production hostnames in issues or reports.
