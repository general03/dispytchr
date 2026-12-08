## Why

Today a source can only be a web page: dispytchr checks the browser's `Origin` header and
limits submissions per visitor IP. Some requests come from an application's own backend
instead, for example when a signed-in user turns on the newsletter in their account
settings. A backend sends no `Origin`, cannot keep a secret in a page, and sends all
its users' requests from one IP. It needs another way to prove who it is: a secret key
that it alone holds.

## What Changes

- New source kind `server`, next to `public`. A `server` source declares the SHA-256
  hash of its key instead of allowed origins. The key itself stays with the caller.
- A request to a `server` source MUST carry `Authorization: Bearer <key>`. A missing or
  wrong key gets `401 Unauthorized` and nothing is stored. The `Origin` header is not
  checked.
- `server` sources add no CORS origin and do not get the extra origins of the
  environment (`DISPYTCHR_EXTRA_ALLOWED_ORIGINS`).
- The rate limit, the 4 KiB body limit, the honeypot, the body, the `201` answer and the
  actions are unchanged for both kinds. For a `server` source, the rate limit counts all
  its requests together (one caller IP); the operator sets a limit that fits.
- New status code `401` on `POST /sources/{source_id}/requests`. It is only returned for
  `server` sources, so existing `public` callers see no change (not breaking).

## Capabilities

### New Capabilities

- `source-authentication`: how a `server` source proves the caller is allowed: the
  declared key hash, the `Authorization` header, the `401` answer, and how the key is
  kept secret.

### Modified Capabilities

- `request-capture`: source declaration accepts the `server` kind (key hash, no
  origins); the extra origins of the environment and the CORS policy concern `public`
  sources only.

## Impact

- **Layers**: domain (`SourceKind.SERVER`, `Source` validation per kind, key check with
  stdlib `hashlib` and `hmac`), inbound HTTP adapter (`get_protected_source` checks the
  origin or the key according to the kind, `401` declared on the route, CORS origins from
  `public` sources only), source catalog (extra origins only for `public` sources). No
  change in the application layer, the outbound adapters or `bootstrap.py`.
- **Ports**: none new, none changed.
- **Storage**: none. No migration.
- **New dependencies**: none.
- **HTTP contract**: additive. `401` is new and only for `server` sources. To be noted in
  `CHANGELOG.md` (not **Breaking**).
- **GDPR**: no new personal data. The consent sent by a backend is stored with the same
  proof as from a page (purpose, timestamp, source, request, wording version); the
  backend MUST send `newsletter_consent: true` only when its user ticked the opt-in box,
  and the source's `consent_wording_version` names that box's wording. The key is a
  secret: dispytchr stores only its hash (in the sources module), and never logs the
  `Authorization` header. No IP is persisted.
- **Out of scope**: withdrawing a consent (a backend that turns the newsletter off cannot
  tell dispytchr; unsubscribing still happens in the newsletter platform), several keys or
  key rotation without restart, other authentication schemes (HMAC signatures, mTLS,
  OAuth), per-key rate limits, subscribing directly to a newsletter platform.
