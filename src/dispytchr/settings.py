"""Settings read from `DISPYTCHR_*` environment variables. Imported only by `bootstrap.py`.

Standard library only, like `sources.py`: the adapters get plain values from `bootstrap.py`.
The one exception is telemetry: the OpenTelemetry SDK reads the standard `OTEL_*` variables
itself, and this module only reads whether export is on.
"""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from email import policy
from ipaddress import IPv4Network, IPv6Network, ip_network
from urllib.parse import urlsplit

ENV_PREFIX = "DISPYTCHR_"
SMTP_SECURITY_MODES = ("starttls", "ssl", "none")
"""The values of `SmtpSecurity` (a test keeps them equal). `none` is for a local Mailpit."""
DEFAULT_SMTP_PORT = 587
DEFAULT_SMTP_SSL_PORT = 465
MAX_PORT = 65535
DEFAULT_SMTP_TIMEOUT_SECONDS = 10.0
OTLP_ENDPOINT = "OTEL_EXPORTER_OTLP_ENDPOINT"
SDK_DISABLED = "OTEL_SDK_DISABLED"
SIGNAL_ENDPOINTS = tuple(f"OTEL_EXPORTER_OTLP_{s}_ENDPOINT" for s in ("TRACES", "METRICS", "LOGS"))


@dataclass(frozen=True, slots=True)
class SmtpSettings:
    host: str
    sender: str
    """The `From` address, e.g. `Example <hello@example.org>`."""
    port: int = DEFAULT_SMTP_PORT
    security: str = "starttls"
    username: str = ""
    password: str = field(default="", repr=False)
    timeout_seconds: float = DEFAULT_SMTP_TIMEOUT_SECONDS

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> SmtpSettings:
        host, sender = _env(environ, "SMTP_HOST"), _env(environ, "SMTP_FROM")
        if not (host and sender):
            raise RuntimeError(f"set {ENV_PREFIX}SMTP_HOST and {ENV_PREFIX}SMTP_FROM")
        if not cls._is_single_address(sender):
            raise RuntimeError(
                f"{ENV_PREFIX}SMTP_FROM must be one address with a domain, got {sender!r}"
            )
        security = _env(environ, "SMTP_SECURITY") or "starttls"
        if security not in SMTP_SECURITY_MODES:
            raise RuntimeError(
                f"{ENV_PREFIX}SMTP_SECURITY must be one of {', '.join(SMTP_SECURITY_MODES)}, "
                f"got {security!r}"
            )
        timeout_seconds = cls._number(environ, "SMTP_TIMEOUT", float, DEFAULT_SMTP_TIMEOUT_SECONDS)
        if not (math.isfinite(timeout_seconds) and timeout_seconds > 0):
            raise RuntimeError(f"{ENV_PREFIX}SMTP_TIMEOUT must be a positive number of seconds")
        default_port = DEFAULT_SMTP_SSL_PORT if security == "ssl" else DEFAULT_SMTP_PORT
        port = cls._number(environ, "SMTP_PORT", int, default_port)
        if not 1 <= port <= MAX_PORT:
            raise RuntimeError(f"{ENV_PREFIX}SMTP_PORT must be between 1 and {MAX_PORT}")
        username, password = _env(environ, "SMTP_USERNAME"), _env(environ, "SMTP_PASSWORD")
        if password and not username:
            raise RuntimeError(
                f"{ENV_PREFIX}SMTP_PASSWORD is set without {ENV_PREFIX}SMTP_USERNAME"
            )
        if username and security == "none":
            raise RuntimeError(
                f"{ENV_PREFIX}SMTP_USERNAME needs {ENV_PREFIX}SMTP_SECURITY starttls or ssl: "
                "the password would be sent in plain text"
            )
        return cls(
            host=host,
            sender=sender,
            port=port,
            security=security,
            username=username,
            password=password,
            timeout_seconds=timeout_seconds,
        )

    @staticmethod
    def _is_single_address(raw: str) -> bool:
        """Parsed as the `From` header will be when sending: one address, a domain, no defect."""
        header = policy.default.header_factory("From", raw)
        return (
            not header.defects and len(header.addresses) == 1 and bool(header.addresses[0].domain)
        )

    @staticmethod
    def _number[N: (int, float)](
        environ: Mapping[str, str], name: str, kind: type[N], default: N
    ) -> N:
        raw = _env(environ, name)
        if not raw:
            return default
        try:
            return kind(raw)
        except ValueError:
            raise RuntimeError(f"{ENV_PREFIX}{name} must be a number, got {raw!r}") from None


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    smtp: SmtpSettings
    sources_module: str
    """Importable module whose `SOURCES` tuple declares the served sources."""
    templates_dir: str
    """Directory of the email templates used by the actions of those sources."""
    extra_allowed_origins: tuple[str, ...] = ()
    trusted_proxies: tuple[IPv4Network | IPv6Network, ...] = ()
    telemetry_export: bool = False
    """Send traces, metrics and logs over OTLP (`OTEL_EXPORTER_OTLP_ENDPOINT` is set)."""
    api_docs: bool = False
    """Serve the OpenAPI schema, Swagger UI and ReDoc (`DISPYTCHR_API_DOCS=true`)."""
    slack_webhook_url: str = field(default="", repr=False)
    """Where notification actions post (a secret: anyone with it can post); empty if unset."""

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> Settings:
        database_url = _env(environ, "DATABASE_URL")
        if not database_url:
            raise RuntimeError(f"set {ENV_PREFIX}DATABASE_URL (postgresql+psycopg://...)")
        # Required, without default: a forgotten setting must not silently serve the
        # example shipped with dispytchr (`make dev` sets both to the example).
        sources_module, templates_dir = (
            _env(environ, "SOURCES_MODULE"),
            _env(environ, "TEMPLATES_DIR"),
        )
        if not (sources_module and templates_dir):
            raise RuntimeError(f"set {ENV_PREFIX}SOURCES_MODULE and {ENV_PREFIX}TEMPLATES_DIR")
        return cls(
            database_url=database_url,
            smtp=SmtpSettings.from_env(environ),
            sources_module=sources_module,
            templates_dir=templates_dir,
            extra_allowed_origins=cls._split(_env(environ, "EXTRA_ALLOWED_ORIGINS")),
            trusted_proxies=cls._networks(_env(environ, "TRUSTED_PROXIES")),
            telemetry_export=cls._telemetry_export(environ),
            api_docs=cls._bool(environ, "API_DOCS"),
            slack_webhook_url=cls._https_url(environ, "SLACK_WEBHOOK_URL"),
        )

    @staticmethod
    def _telemetry_export(environ: Mapping[str, str]) -> bool:
        if environ.get(SDK_DISABLED, "").strip().lower() == "true":
            return False
        if environ.get(OTLP_ENDPOINT, "").strip():
            return True
        # Fail loudly: a backend guide may give only per-signal endpoints, and export would
        # otherwise stay off without a word.
        signal_only = [name for name in SIGNAL_ENDPOINTS if environ.get(name, "").strip()]
        if signal_only:
            raise RuntimeError(
                f"{', '.join(signal_only)} set without {OTLP_ENDPOINT}: set {OTLP_ENDPOINT} "
                "to turn telemetry export on"
            )
        return False

    @staticmethod
    def _bool(environ: Mapping[str, str], name: str) -> bool:
        """`true` or `false` (any case); unset or empty means `false`."""
        raw = _env(environ, name).strip().lower()
        if raw in ("", "false"):
            return False
        if raw == "true":
            return True
        raise RuntimeError(f"{ENV_PREFIX}{name} must be true or false, got {raw!r}")

    @staticmethod
    def _https_url(environ: Mapping[str, str], name: str) -> str:
        """An `https` URL with a host, or empty if unset. Never repeated in the error: a secret."""
        raw = _env(environ, name).strip()
        if not raw:
            return ""
        try:
            parts = urlsplit(raw)
            # `port` raises ValueError for a port that is not a number or out of range.
            valid = parts.scheme == "https" and bool(parts.hostname) and parts.port != 0
        except ValueError:
            valid = False
        if not valid:
            raise RuntimeError(f"{ENV_PREFIX}{name} must be an https URL")
        return raw

    @staticmethod
    def _split(raw: str) -> tuple[str, ...]:
        return tuple(part.strip() for part in raw.split(",") if part.strip())

    @classmethod
    def _networks(cls, raw: str) -> tuple[IPv4Network | IPv6Network, ...]:
        """Parse a comma-separated list of IP addresses or CIDR networks."""
        return tuple(ip_network(part, strict=False) for part in cls._split(raw))


def _env(environ: Mapping[str, str], name: str) -> str:
    return environ.get(f"{ENV_PREFIX}{name}", "")
