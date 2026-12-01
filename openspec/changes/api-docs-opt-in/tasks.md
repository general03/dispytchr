## 1. Settings

- [x] 1.1 `Settings.api_docs` read from `DISPYTCHR_API_DOCS` (`true`/`false`, default `false`, other values rejected); unit tests: unset, each accepted value, invalid values named in the error

## 2. HTTP inbound adapter

- [x] 2.1 `HttpSettings.api_docs`; `create_app` sets `openapi_url`, `docs_url` and `redoc_url` to `None` when off; integration tests: `404` by default and `200` when on for the three routes; the contract test reads `app.openapi()` so it does not depend on the route

## 3. Wiring and development

- [x] 3.1 `bootstrap()` passes the setting to `HttpSettings`; unit test in `test_package.py`
- [x] 3.2 `make dev` and `compose.yml` (`make local`) turn it on; README (configuration table) and `CHANGELOG.md`
- [x] 3.3 `make check` green
