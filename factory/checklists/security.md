# Security review checklist (.NET / Azure)

- No secrets, keys, connection strings or tokens in code, config, tests or logs. Secrets come from Key Vault / environment, via managed identity where possible.
- Every new endpoint has explicit authentication and authorisation (`[Authorize]`, policies); no accidental `[AllowAnonymous]`.
- Input is validated; no string-built SQL (use parameters / EF Core), no unsafe deserialisation, no path traversal, no SSRF through user-controlled URLs.
- Output encoding for anything rendered into HTML; CSRF protection where cookies are used; CORS not widened.
- No weakened TLS validation, certificate checks or token validation parameters.
- New NuGet packages: needed, maintained, reputable, pinned; no known vulnerabilities.
- Personal data: collected only if needed, not logged, retention and access considered.
- Changes to infrastructure, pipelines or identity configuration are escalated, never made by the factory.
