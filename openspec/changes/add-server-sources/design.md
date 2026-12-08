## Context

A source is a `Source` value object (`domain/model/source.py`) with one kind,
`SourceKind.PUBLIC`, and a required, non-empty `allowed_origins`.
`InMemorySourceCatalog` adds the environment's extra origins to every source with
`Source.with_extra_origins`. In the HTTP adapter, `get_protected_source`
(`dependencies.py`) resolves the source (404), checks `Origin` (403), then hits the
rate limiter keyed by `(source id, client IP)` (429). `create_app` builds the CORS
allow-list from the origins of every source. The route `submit_request` handles the
honeypot and calls the `CaptureRequest` use case. Nothing past the HTTP adapter knows
how a request was let in.

## Goals / Non-Goals

**Goals:**

- Keep the check of the caller an HTTP concern: the use case, the ports and the stored
  data do not change.
- Store nothing secret in dispytchr: the sources module holds a hash that is safe to
  commit.

**Non-Goals:**

- Several keys per source, or rotating a key without a restart: rotation is a new hash
  in the sources module and a restart, with a short window where the old key fails.
- Telling which user of the backend sent a request: the backend's users are already
  identified by their email.

## Decisions

### D1. A `server` kind with a key hash on `Source`

`SourceKind.SERVER` and a new field `key_sha256: str = ""` on `Source`.
`allowed_origins` gets the default `()`, so a `server` source does not have to pass an
empty tuple; as a defaulted field cannot come before the required
`consent_wording_version`, `Source` becomes keyword-only (`kw_only=True`). The shipped
example and the documentation already pass every field by name; the CHANGELOG notes it
under Changed.
`__post_init__` checks per kind: `public` needs origins and no hash; `server` needs a
64 lowercase hex hash and no origins. The error names the source, never the hash.
`with_extra_origins` returns the source unchanged for a `server` source, so the catalog
and the CORS allow-list need no change: a `server` source has no origin to give.

`Source.accepts_key(key: str | None) -> bool` hashes the presented key with
`hashlib.sha256` and compares with `hmac.compare_digest`. Both are stdlib and I/O-free,
so the rule stays in the domain next to `allows_origin`.

Alternatives:

- **The key itself in a setting** (`DISPYTCHR_SOURCE_KEYS=sscraping:...`): rejected. The
  link between a source and its key would live in two places, and the setting would hold
  a secret that dispytchr does not need to know.
- **The key in the sources module**: rejected. The sources module is committed in the
  operator's repository; a hash can be, a key cannot.
- **A slow hash (bcrypt, argon2)**: rejected. It protects low-entropy passwords; the key
  is a random value of at least 32 bytes that the operator generates, so SHA-256 cannot
  be brute-forced, and a slow hash would add a dependency and cost on every request.

### D2. `Authorization: Bearer <key>`

The standard header, already understood by every HTTP client and kept out of access logs
by proxies more often than a custom one. `get_protected_source` reads it only for a
`server` source: the scheme must be `Bearer` (case-insensitive), then
`source.accepts_key(token)`. On failure it raises `HTTPException(401, "invalid or
missing key", headers={"WWW-Authenticate": "Bearer"})`. The route declares `401` with
`ErrorResponse`, like its other error codes.

The order stays: source (404), caller (403 or 401), rate limit (429). A refused caller
does not count towards the rate limit, as a `403` already does not.

Alternative: an HMAC signature of the body with a timestamp. Rejected for now: it
protects against a replay by someone who can read the traffic, which TLS already
prevents, and it is harder to call from a backend.

### D3. Same route, same body

A `server` source uses `POST /sources/{source_id}/requests` with the same
`SubmissionRequest`, honeypot included (a backend leaves `website` empty). One contract
to document, test and keep stable.

Alternative: a separate route such as `/server/sources/...`. Rejected: two routes for
one behaviour, and the kind is already known from the source id.

### D4. No ADR

The change adds a source kind within the inbound adapter described in ADR 0002; it
introduces no new pattern or dependency.

## Risks / Trade-offs

- [Leaked key] Anyone with it can create contacts and newsletter consents for that
  source → the key is kept by the backend as a secret setting, only its hash is
  committed, and rotating it is a new hash and a restart. The rate limit of the source
  bounds the damage.
- [Weak key chosen by the operator] A short key could be guessed from its hash → the
  README says how to generate one (`python -c "import secrets;
  print(secrets.token_urlsafe(32))"`) and how to hash it. dispytchr cannot check the
  entropy of a key it never sees.
- [One IP for all users] The rate limit of a `server` source is shared by all its users
  → the operator declares a limit that fits the backend's traffic.
- [False consent from the backend] dispytchr trusts the backend's
  `newsletter_consent` → that is the point of the key; the backend's own opt-in box and
  the source's `consent_wording_version` make the consent provable.

## Migration Plan

Additive: existing sources are `public` and keep working without any change. To add a
backend: generate a key, put its SHA-256 in a new `server` source in the sources module,
deploy dispytchr, then give the key to the backend. Rollback: remove the source; the
backend then gets `404`.
