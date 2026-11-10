"""Settings read from `DISPYTCHR_*` environment variables. Imported only by `bootstrap.py`.

Standard library only, like `sources.py`: the adapters get plain values from `bootstrap.py`.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network, ip_network

ENV_PREFIX = "DISPYTCHR_"


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    extra_allowed_origins: tuple[str, ...] = ()
    trusted_proxies: tuple[IPv4Network | IPv6Network, ...] = ()

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> Settings:
        database_url = _env(environ, "DATABASE_URL")
        if not database_url:
            raise RuntimeError(f"set {ENV_PREFIX}DATABASE_URL (postgresql+psycopg://...)")
        return cls(
            database_url=database_url,
            extra_allowed_origins=_split(_env(environ, "EXTRA_ALLOWED_ORIGINS")),
            trusted_proxies=_networks(_env(environ, "TRUSTED_PROXIES")),
        )


def _env(environ: Mapping[str, str], name: str) -> str:
    return environ.get(f"{ENV_PREFIX}{name}", "")


def _split(raw: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in raw.split(",") if part.strip())


def _networks(raw: str) -> tuple[IPv4Network | IPv6Network, ...]:
    """Parse a comma-separated list of IP addresses or CIDR networks."""
    return tuple(ip_network(part, strict=False) for part in _split(raw))
