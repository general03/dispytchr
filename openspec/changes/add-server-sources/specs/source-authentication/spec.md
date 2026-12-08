# Spec Delta

## Purpose

Lets an application's backend submit requests to dispytchr. A backend has no browser
origin and sends every user's request from one address, so it proves who it is with a
secret key that only it holds.

## ADDED Requirements

### Requirement: Server source key

A `server` source SHALL declare the SHA-256 hash of its key, written as 64 lowercase
hexadecimal characters, and MUST NOT declare allowed origins. The key itself MUST NOT be
declared in the sources. The application MUST NOT start when a `server` source has no
hash, a hash that is not 64 lowercase hexadecimal characters, or allowed origins.

#### Scenario: Declared server source

- **WHEN** the catalog declares the source `example-backend` of kind `server` with the
  SHA-256 hash of the key `s3cret-example-key`
- **THEN** the endpoint `POST /sources/example-backend/requests` accepts requests that
  carry that key

#### Scenario: Server source without key hash

- **WHEN** a `server` source declares no key hash
- **THEN** building the catalog MUST fail and name the source

#### Scenario: Malformed key hash

- **WHEN** a `server` source declares the key hash `not-a-hash`
- **THEN** building the catalog MUST fail and name the source, without repeating the value

#### Scenario: Server source with origins

- **WHEN** a `server` source declares the allowed origin `https://www.example.org`
- **THEN** building the catalog MUST fail and name the source

#### Scenario: Public source with a key hash

- **WHEN** a `public` source declares a key hash
- **THEN** building the catalog MUST fail and name the source

### Requirement: Key check on submission

A submission to a `server` source SHALL be accepted only when its `Authorization` header
is `Bearer <key>` and the SHA-256 hash of `<key>` equals the declared hash. Otherwise the
system MUST answer `401 Unauthorized` with a `WWW-Authenticate: Bearer` header and MUST
NOT store anything. The comparison MUST take the same time whatever the key. The
`Origin` header of a request to a `server` source is not checked.

#### Scenario: Right key

- **WHEN** a client posts `{"email": "alice@example.com", "newsletter_consent": true}`
  to `/sources/example-backend/requests` with `Authorization: Bearer s3cret-example-key`
  and no `Origin` header
- **THEN** the system responds `201 Created` with a `request_id`
- **AND** the contact, the request and the newsletter consent are stored as for a
  `public` source

#### Scenario: Missing key

- **WHEN** a client posts to `/sources/example-backend/requests` without an
  `Authorization` header
- **THEN** the system responds `401 Unauthorized` with `WWW-Authenticate: Bearer`
- **AND** stores nothing

#### Scenario: Wrong key

- **WHEN** a client posts with `Authorization: Bearer wrong-key`
- **THEN** the system responds `401 Unauthorized` and stores nothing

#### Scenario: Other scheme

- **WHEN** a client posts with `Authorization: Basic czNjcmV0`
- **THEN** the system responds `401 Unauthorized` and stores nothing

#### Scenario: Key of a server source on a public source

- **WHEN** a client posts to the `public` source `example-signup` with a valid
  `Authorization` header and no `Origin`
- **THEN** the system responds `403 Forbidden`, as for any request without an allowed
  origin

#### Scenario: Unknown source

- **WHEN** a client posts to `/sources/unknown/requests` with any key
- **THEN** the system responds `404 Not Found`

### Requirement: Key secrecy

The system MUST NOT write the key, the `Authorization` header or the declared hash in
its logs, its traces, its error answers or its stored data.

#### Scenario: Refused key

- **WHEN** a submission is refused with `401`
- **THEN** neither the answer body nor the logs nor the traces contain the presented key

### Requirement: Rate limit of server sources

A `server` source SHALL keep its declared rate limit, counted per source and per client
IP address as for `public` sources. A request refused with `401` MUST NOT count towards
the limit.

#### Scenario: Backend over its limit

- **WHEN** a `server` source declares 100 submissions per 10 minutes and its backend
  sends a 101st valid submission within 10 minutes
- **THEN** the system responds `429 Too Many Requests` with a `Retry-After` header
- **AND** stores nothing

#### Scenario: Wrong keys do not use the limit

- **WHEN** a client sends 10 submissions with a wrong key to a `server` source limited to
  5 per 10 minutes, then one with the right key
- **THEN** the last submission is answered `201 Created`
