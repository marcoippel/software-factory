# Architecture review checklist (.NET)

- Dependency direction respected (for example Domain does not reference Infrastructure; controllers do not reach into the data layer).
- Database schema changes come with a migration, are backwards compatible during deployment, and were approved in the spec.
- Public API contracts (routes, DTOs, message schemas) are unchanged or versioned; breaking changes were approved in the spec.
- New cross-cutting patterns (caching, retries, messaging, background jobs) fit what the codebase already does.
- Configuration is injected through options, not read ad hoc; new settings are documented.
- Failure modes considered: timeouts, retries, idempotency, partial failure.
- Performance: no N+1 queries, no unbounded result sets, no blocking calls on hot paths.
