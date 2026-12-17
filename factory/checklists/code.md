# Code review checklist (.NET)

- Behaviour matches the spec and every acceptance criterion; nothing extra was added.
- New or changed behaviour has tests that fail without the change. No tests were weakened, skipped or deleted.
- async/await used correctly: no `.Result` / `.Wait()`, no `async void` (except event handlers), `CancellationToken` passed along.
- `IDisposable` / `IAsyncDisposable` disposed; `HttpClient` via `IHttpClientFactory`; no static mutable state.
- Nullable reference types respected; no suppressions (`!`, `#pragma warning disable`) without a reason.
- Exceptions are not swallowed; logging uses structured templates and never logs secrets or personal data.
- Dependency injection lifetimes make sense (no scoped service captured by a singleton).
- Code follows the conventions of the surrounding code; no needless abstraction.
