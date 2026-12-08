## 1. Domain

- [x] 1.1 `SourceKind.SERVER` and `Source.key_sha256` (default `""`); `__post_init__` checks per kind: `public` needs origins and no hash, `server` needs a 64 lowercase hex hash and no origins; errors name the source and never the hash (unit tests in `tests/unit/domain/test_source.py`: valid server source, missing hash, malformed hash not repeated in the message, server with origins, public with hash, public without origins unchanged)
- [x] 1.2 `Source.accepts_key(key: str | None) -> bool` with `hashlib.sha256` and `hmac.compare_digest`; `with_extra_origins` returns a `server` source unchanged (unit tests: right key, wrong key, `None`, empty string, a public source never accepts a key, extra origins ignored by a server source)

## 2. Source catalog

- [x] 2.1 `InMemorySourceCatalog` keeps a `server` source without origins when extra origins are set (unit test in `tests/unit/adapters/test_in_memory_source_catalog.py`); `tests/unit/adapters/test_sources_module.py` loads a module that declares a `server` source

## 3. HTTP adapter

- [x] 3.1 `get_protected_source` checks the `Authorization: Bearer` key for a `server` source and the `Origin` for a `public` one; `401` with `WWW-Authenticate: Bearer` before the rate limit hit; the route declares `401` with `ErrorResponse` (integration tests in `tests/integration/adapters/http/test_requests.py`: right key without `Origin` gives `201` and stores contact, request and consent; missing key, wrong key and `Basic` scheme give `401` and store nothing; a key on a `public` source without `Origin` gives `403`; unknown source with a key gives `404`; wrong keys do not use the rate limit; a server source over its limit gives `429`; the `401` body does not contain the key)
- [x] 3.2 CORS allow-list: a `server` source adds no origin (integration test: preflight from an origin that only an environment extra would give is refused when the only other source is `server`; the `public` origins still pass)
- [x] 3.3 Telemetry: no key or `Authorization` value in logs or spans for a refused or accepted request (test in `tests/integration/adapters/http/test_telemetry.py` with the in-memory exporter and captured logs)

## 4. Documentation and check

- [x] 4.1 README: the `server` kind, generating a key and its SHA-256, `Authorization: Bearer`, `401` in the status table, the shared rate limit, the GDPR note on the backend's opt-in; `docs/architecture.md`: source kinds and the caller check in the HTTP adapter; `src/dispytchr/sources.py` docstring mentions the `server` kind (the example source stays `public`); CHANGELOG `[Unreleased]` Added (not **Breaking**)
- [ ] 4.2 `make check` passes (ruff check, ruff format, mypy strict, pytest with coverage); pre-existing failures named and compared with `HEAD`
