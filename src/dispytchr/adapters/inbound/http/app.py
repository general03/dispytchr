from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import dispytchr
from dispytchr.adapters.inbound.http.dependencies import HttpContext
from dispytchr.adapters.inbound.http.errors import register_exception_handlers
from dispytchr.adapters.inbound.http.protection import (
    BodySizeLimitMiddleware,
    SlidingWindowRateLimiter,
)
from dispytchr.adapters.inbound.http.routers import health, requests
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.adapters.inbound.http.unhandled_error import UnhandledErrorMiddleware
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.use_cases import UseCases


def create_app(
    use_cases: UseCases,
    *,
    sources: SourceCatalog,
    ids: IdGenerator,
    settings: HttpSettings | None = None,
) -> FastAPI:
    settings = settings or HttpSettings()
    config_docs = {}
    if not settings.api_docs:
        config_docs = {
            "openapi_url": None,
            "docs_url": None,
            "redoc_url": None,
        }
    app = FastAPI(
        title="dispytchr",
        version=dispytchr.__version__,
        **config_docs
    )
    app.state.context = HttpContext(
        use_cases=use_cases,
        sources=sources,
        ids=ids,
        settings=settings,
        rate_limiter=SlidingWindowRateLimiter(),
    )

    register_exception_handlers(app)
    app.include_router(health.health_router)
    app.include_router(requests.requests_router)

    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.max_submission_bytes,
        path_prefix=f"{requests.PREFIX}/",
    )
    app.add_middleware(UnhandledErrorMiddleware)
    # Added last, so outermost: error responses (403, 413, 429...) carry CORS headers
    # and browser clients can read them.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(sources),
        allow_methods=["POST"],
        allow_headers=["Content-Type"],
        max_age=600,
    )

    return app


def _allowed_origins(sources: SourceCatalog) -> list[str]:
    return sorted({origin for source in sources.all() for origin in source.allowed_origins})
