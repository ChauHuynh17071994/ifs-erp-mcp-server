# OData cassettes

JSON request/response pairs replayed by `ReplayTransport` in `tests/test_odata_recorded.py`.

These cassettes were produced with `RecordingTransport` against a local mock that returns
IFS Cloud-shaped payloads (`@odata.context`, `value`, `@odata.nextLink`, PascalCase fields).
They are **not** captured from a live IFS system. To record against a real instance, wrap
the real transport in `RecordingTransport`; the token request and `Authorization` header
are never written. Review a new cassette for business data before committing it.
