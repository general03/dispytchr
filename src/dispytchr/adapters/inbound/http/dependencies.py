from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request

from dispytchr.adapters.inbound.http.protection import SlidingWindowRateLimiter, client_ip
from dispytchr.adapters.inbound.http.settings import HttpSettings
from dispytchr.application.ports.outbound.id_generator import IdGenerator
from dispytchr.application.ports.outbound.source_catalog import SourceCatalog
from dispytchr.application.use_cases import UseCases
from dispytchr.domain.model.source import Source


@dataclass(frozen=True, slots=True)
class HttpContext:
    """Everything the HTTP dependencies need, stored once per app in `app.state`."""

    use_cases: UseCases
    sources: SourceCatalog
    ids: IdGenerator
    settings: HttpSettings
    rate_limiter: SlidingWindowRateLimiter


def get_context(request: Request) -> HttpContext:
    return cast(HttpContext, request.app.state.context)


ContextDep = Annotated[HttpContext, Depends(get_context)]


def get_use_cases(context: ContextDep) -> UseCases:
    return context.use_cases


def get_sources(context: ContextDep) -> SourceCatalog:
    return context.sources


def get_ids(context: ContextDep) -> IdGenerator:
    return context.ids


def get_settings(context: ContextDep) -> HttpSettings:
    return context.settings


def get_rate_limiter(context: ContextDep) -> SlidingWindowRateLimiter:
    return context.rate_limiter


UseCasesDep = Annotated[UseCases, Depends(get_use_cases)]
SourcesDep = Annotated[SourceCatalog, Depends(get_sources)]
IdsDep = Annotated[IdGenerator, Depends(get_ids)]
SettingsDep = Annotated[HttpSettings, Depends(get_settings)]
RateLimiterDep = Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)]


def get_protected_source(
    request: Request,
    source_id: str,
    sources: SourcesDep,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
) -> Source:
    """Resolve the source (404), check the origin (403) and the rate limit (429)."""
    source = sources.get(source_id)
    if not source.allows_origin(request.headers.get("origin")):
        raise HTTPException(HTTPStatus.FORBIDDEN, "origin not allowed")
    retry_after = rate_limiter.hit(
        (source.id.value, client_ip(request, settings.trusted_proxies)), source.rate_limit
    )
    if retry_after is not None:
        raise HTTPException(
            HTTPStatus.TOO_MANY_REQUESTS,
            "too many requests, retry later",
            headers={"Retry-After": str(retry_after)},
        )
    return source


ProtectedSourceDep = Annotated[Source, Depends(get_protected_source)]
