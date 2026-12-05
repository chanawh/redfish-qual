# Security

## Design

- **Read-only by construction.** Qualification data is fetched with
  GET requests only; there is no code path that sends PATCH or PUT
  to a BMC, and nothing writes configuration. The single exception
  is the opt-in `--session-auth` mode: one POST to
  `/redfish/v1/SessionService/Sessions` to create a session and one
  DELETE of that session on exit. Basic auth (the default) keeps
  the strict GET-only guarantee. The session token is held in
  memory only and never written to reports or evidence.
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
