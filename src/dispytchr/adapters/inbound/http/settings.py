from dataclasses import dataclass
from ipaddress import IPv4Network, IPv6Network

type Network = IPv4Network | IPv6Network

MAX_SUBMISSION_BYTES = 4 * 1024


@dataclass(frozen=True, slots=True)
class HttpSettings:
    trusted_proxies: tuple[Network, ...] = ()
    """Peers allowed to set `X-Forwarded-For` (e.g. the reverse proxy)."""

    max_submission_bytes: int = MAX_SUBMISSION_BYTES

    api_docs: bool = False
