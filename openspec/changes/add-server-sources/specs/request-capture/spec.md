# Spec Delta

## MODIFIED Requirements

### Requirement: Source declaration

The system SHALL serve a catalog of request sources declared in a configurable Python
module (`DISPYTCHR_SOURCES_MODULE`), kept outside the repository by whoever runs
dispytchr. Each source MUST declare an identifier, a kind, the version of the consent
wording it displays, its rate limit and its actions. The kind is `public` (called from a
browser page) or `server` (called from an application's backend). A `public` source MUST
declare the list of its allowed origins; a `server` source MUST declare the hash of its
key instead, as described in `source-authentication`. Additional allowed origins MAY be
provided per environment (e.g. a local origin in development); they apply to `public`
sources only. Email templates SHALL be read from a configurable directory
(`DISPYTCHR_TEMPLATES_DIR`). Both settings are required: the application MUST NOT fall
back to the example shipped with dispytchr.

#### Scenario: Declared source

- **WHEN** the catalog declares the source `example-signup` of kind `public` allowed from
  `https://www.example.org`
- **THEN** the endpoint `POST /sources/example-signup/requests` accepts requests

#### Scenario: Declared server source

- **WHEN** the catalog declares the source `example-backend` of kind `server` with a key
  hash
- **THEN** the endpoint `POST /sources/example-backend/requests` accepts requests that
  carry the matching key

#### Scenario: Own sources module

- **WHEN** `DISPYTCHR_SOURCES_MODULE` names an importable module whose `SOURCES` declares
  the source `my-form`, and `DISPYTCHR_TEMPLATES_DIR` holds the templates of its actions
- **THEN** the endpoint `POST /sources/my-form/requests` accepts requests and the example
  sources are not served

#### Scenario: Sources or templates not configured

- **WHEN** `DISPYTCHR_SOURCES_MODULE` or `DISPYTCHR_TEMPLATES_DIR` is not set
- **THEN** the application MUST NOT start, and the error names the missing setting

#### Scenario: Unusable sources module

- **WHEN** `DISPYTCHR_SOURCES_MODULE` names a module that cannot be imported, or whose
  `SOURCES` is missing, empty, or not a tuple of sources
- **THEN** the application MUST NOT start, and the error names the module

#### Scenario: Missing templates directory

- **WHEN** `DISPYTCHR_TEMPLATES_DIR` names a directory that does not exist
- **THEN** the application MUST NOT start, and the error names the directory

#### Scenario: Invalid source identifier

- **WHEN** a source is declared with an identifier that is not lowercase letters,
  digits and hyphens
- **THEN** building the catalog MUST fail and name the offending identifier, so the
  application cannot start

#### Scenario: Duplicate source identifier

- **WHEN** two sources share the same identifier
- **THEN** building the catalog MUST fail, so the application cannot start

#### Scenario: Public source without origins

- **WHEN** a `public` source declares no allowed origin
- **THEN** building the catalog MUST fail and name the source

#### Scenario: Extra origin per environment

- **WHEN** the environment adds `http://localhost:8080` as an allowed origin
- **THEN** requests from that origin are accepted by the `public` sources, in addition
  to their declared origins
- **AND** `server` sources still require their key and get no allowed origin

### Requirement: Origin restriction for public sources

For a `public` source, the system MUST only accept requests whose `Origin` header is
in the source's allowed origins, and SHALL answer CORS preflight requests only for
those origins. The CORS policy MUST NOT allow any origin because of a `server` source.

#### Scenario: Allowed origin

- **WHEN** a request to `/sources/example-signup/requests` carries
  `Origin: https://www.example.org`
- **THEN** the request is processed and the response carries
  `Access-Control-Allow-Origin: https://www.example.org`

#### Scenario: Foreign origin

- **WHEN** a request carries `Origin: https://evil.example`
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Missing origin

- **WHEN** a request to a `public` source carries no `Origin` header
- **THEN** the system responds `403 Forbidden` and stores nothing

#### Scenario: Preflight

- **WHEN** a browser sends `OPTIONS /sources/example-signup/requests` from an allowed origin
- **THEN** the system answers the preflight allowing method `POST` and header
  `Content-Type`

#### Scenario: No browser access to a server source

- **WHEN** only a `server` source and the `public` source `example-signup` are declared
- **THEN** the CORS policy allows `https://www.example.org` and no other origin
