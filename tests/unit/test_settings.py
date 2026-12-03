from ipaddress import ip_network

import pytest

from dispytchr.adapters.outbound.email.smtp_sender import SmtpSecurity
from dispytchr.settings import SMTP_SECURITY_MODES, Settings, SmtpSettings

DATABASE_URL = "postgresql+psycopg://u:p@db:5432/d"
REQUIRED = {
    "DISPYTCHR_DATABASE_URL": DATABASE_URL,
    "DISPYTCHR_SMTP_HOST": "smtp.example",
    "DISPYTCHR_SMTP_FROM": "hello@sender.example",
    "DISPYTCHR_SOURCES_MODULE": "my_config.sources",
    "DISPYTCHR_TEMPLATES_DIR": "/etc/dispytchr/templates",
}


def test_settings_defaults() -> None:
    assert Settings.from_env(REQUIRED) == Settings(
        database_url=DATABASE_URL,
        smtp=SmtpSettings(
            host="smtp.example",
            sender="hello@sender.example",
            port=587,
            security="starttls",
            timeout_seconds=10.0,
        ),
        sources_module="my_config.sources",
        templates_dir="/etc/dispytchr/templates",
    )


@pytest.mark.parametrize("missing", ["DISPYTCHR_SOURCES_MODULE", "DISPYTCHR_TEMPLATES_DIR"])
def test_settings_require_your_sources_and_templates(missing: str) -> None:
    environ = {k: v for k, v in REQUIRED.items() if k != missing}

    with pytest.raises(RuntimeError, match=missing):
        Settings.from_env(environ)


def test_settings_require_the_database_url() -> None:
    with pytest.raises(RuntimeError, match="DISPYTCHR_DATABASE_URL"):
        Settings.from_env({k: v for k, v in REQUIRED.items() if k != "DISPYTCHR_DATABASE_URL"})


def test_settings_from_environment() -> None:
    settings = Settings.from_env(
        {
            **REQUIRED,
            "DISPYTCHR_EXTRA_ALLOWED_ORIGINS": "http://localhost:8080, http://127.0.0.1:8080",
            "DISPYTCHR_TRUSTED_PROXIES": "127.0.0.1,10.0.0.0/8",
        }
    )

    assert settings.database_url == DATABASE_URL
    assert settings.extra_allowed_origins == ("http://localhost:8080", "http://127.0.0.1:8080")
    assert settings.trusted_proxies == (ip_network("127.0.0.1"), ip_network("10.0.0.0/8"))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ()),
        ("127.0.0.1", (ip_network("127.0.0.1/32"),)),
        (" 10.0.0.0/8 , ::1 ", (ip_network("10.0.0.0/8"), ip_network("::1/128"))),
    ],
)
def test_trusted_proxies_accept_addresses_and_networks(
    raw: str, expected: tuple[object, ...]
) -> None:
    settings = Settings.from_env({**REQUIRED, "DISPYTCHR_TRUSTED_PROXIES": raw})

    assert settings.trusted_proxies == expected


def test_smtp_settings_from_environment() -> None:
    smtp = Settings.from_env(
        {
            **REQUIRED,
            "DISPYTCHR_SMTP_PORT": "465",
            "DISPYTCHR_SMTP_SECURITY": "ssl",
            "DISPYTCHR_SMTP_USERNAME": "user",
            "DISPYTCHR_SMTP_PASSWORD": "s3cret",
            "DISPYTCHR_SMTP_TIMEOUT": "2.5",
        }
    ).smtp

    assert smtp == SmtpSettings(
        host="smtp.example",
        sender="hello@sender.example",
        port=465,
        security="ssl",
        username="user",
        password="s3cret",
        timeout_seconds=2.5,
    )
    assert "s3cret" not in repr(smtp)


@pytest.mark.parametrize("missing", ["DISPYTCHR_SMTP_HOST", "DISPYTCHR_SMTP_FROM"])
def test_settings_require_the_smtp_host_and_sender(missing: str) -> None:
    environ = {k: v for k, v in REQUIRED.items() if k != missing}

    with pytest.raises(RuntimeError, match=missing):
        Settings.from_env(environ)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DISPYTCHR_SMTP_SECURITY", "tls"),
        ("DISPYTCHR_SMTP_PORT", "smtp"),
        ("DISPYTCHR_SMTP_TIMEOUT", "ten"),
        ("DISPYTCHR_SMTP_TIMEOUT", "0"),
        ("DISPYTCHR_SMTP_TIMEOUT", "nan"),
        ("DISPYTCHR_SMTP_TIMEOUT", "inf"),
        ("DISPYTCHR_SMTP_PORT", "0"),
        ("DISPYTCHR_SMTP_PORT", "70000"),
        ("DISPYTCHR_SMTP_FROM", "hello"),
        ("DISPYTCHR_SMTP_FROM", "Example <hello@>"),
        ("DISPYTCHR_SMTP_FROM", "a@(b).c"),
        ("DISPYTCHR_SMTP_FROM", "a.@b.c"),
        ("DISPYTCHR_SMTP_FROM", "x <a@b.example>, y <c@d.example>"),
        ("DISPYTCHR_SMTP_PASSWORD", "s3cret"),
    ],
)
def test_invalid_smtp_setting_is_rejected_and_named(name: str, value: str) -> None:
    with pytest.raises(RuntimeError, match=name):
        Settings.from_env({**REQUIRED, name: value})


def test_sender_may_carry_a_display_name() -> None:
    environ = {**REQUIRED, "DISPYTCHR_SMTP_FROM": "Example <hello@sender.example>"}

    assert Settings.from_env(environ).smtp.sender == "Example <hello@sender.example>"


def test_security_modes_match_the_smtp_adapter() -> None:
    # settings.py may only import the standard library, so it repeats the enum values.
    assert tuple(mode.value for mode in SmtpSecurity) == SMTP_SECURITY_MODES


@pytest.mark.parametrize(("security", "port"), [("starttls", 587), ("ssl", 465), ("none", 587)])
def test_smtp_port_defaults_to_the_security_mode(security: str, port: int) -> None:
    environ = {**REQUIRED, "DISPYTCHR_SMTP_SECURITY": security}

    assert Settings.from_env(environ).smtp.port == port


def test_login_over_plain_smtp_is_rejected() -> None:
    environ = {
        **REQUIRED,
        "DISPYTCHR_SMTP_SECURITY": "none",
        "DISPYTCHR_SMTP_USERNAME": "user",
        "DISPYTCHR_SMTP_PASSWORD": "s3cret",
    }

    with pytest.raises(RuntimeError, match="DISPYTCHR_SMTP_USERNAME"):
        Settings.from_env(environ)


@pytest.mark.parametrize(
    ("otel", "export"),
    [
        ({}, False),
        ({"OTEL_EXPORTER_OTLP_ENDPOINT": ""}, False),
        ({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318"}, True),
        (
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318", "OTEL_SDK_DISABLED": "false"},
            True,
        ),
        (
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318", "OTEL_SDK_DISABLED": "true"},
            False,
        ),
        (
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318", "OTEL_SDK_DISABLED": "TRUE"},
            False,
        ),
        ({"OTEL_SDK_DISABLED": "false"}, False),
    ],
)
def test_telemetry_export_needs_an_endpoint_and_an_enabled_sdk(
    otel: dict[str, str], export: bool
) -> None:
    assert Settings.from_env({**REQUIRED, **otel}).telemetry_export is export


@pytest.mark.parametrize("signal", ["TRACES", "METRICS", "LOGS"])
def test_signal_endpoint_without_the_base_endpoint_stops_the_application(signal: str) -> None:
    name = f"OTEL_EXPORTER_OTLP_{signal}_ENDPOINT"

    with pytest.raises(RuntimeError, match=f"{name} set without OTEL_EXPORTER_OTLP_ENDPOINT"):
        Settings.from_env({**REQUIRED, name: "https://otlp.example/v1/x"})


def test_signal_endpoint_with_the_base_endpoint_exports() -> None:
    environ = {
        **REQUIRED,
        "OTEL_EXPORTER_OTLP_ENDPOINT": "http://localhost:4318",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "https://otlp.example/v1/traces",
    }

    assert Settings.from_env(environ).telemetry_export is True


def test_signal_endpoint_is_ignored_when_the_sdk_is_disabled() -> None:
    environ = {
        **REQUIRED,
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "https://otlp.example/v1/traces",
        "OTEL_SDK_DISABLED": "true",
    }

    assert Settings.from_env(environ).telemetry_export is False


def test_api_docs_are_off_when_unset() -> None:
    assert Settings.from_env(REQUIRED).api_docs is False


@pytest.mark.parametrize(
    ("raw", "expected"), [("", False), ("false", False), ("true", True), (" TRUE ", True)]
)
def test_api_docs_flag(raw: str, expected: bool) -> None:
    settings = Settings.from_env({**REQUIRED, "DISPYTCHR_API_DOCS": raw})

    assert settings.api_docs is expected


@pytest.mark.parametrize("raw", ["yes", "1", "on"])
def test_invalid_api_docs_flag_is_rejected_and_named(raw: str) -> None:
    with pytest.raises(RuntimeError, match="DISPYTCHR_API_DOCS"):
        Settings.from_env({**REQUIRED, "DISPYTCHR_API_DOCS": raw})


def test_slack_webhook_url_is_empty_when_unset() -> None:
    assert Settings.from_env(REQUIRED).slack_webhook_url == ""


def test_slack_webhook_url_from_environment_is_not_in_repr() -> None:
    url = "https://hooks.slack.com/services/T000/B000/secret-token"

    settings = Settings.from_env({**REQUIRED, "DISPYTCHR_SLACK_WEBHOOK_URL": url})

    assert settings.slack_webhook_url == url
    assert "secret-token" not in repr(settings)


@pytest.mark.parametrize(
    "raw",
    [
        "http://hooks.slack.com/services/secret-token",
        "https:///services/secret-token",
        "hooks.slack.com/services/secret-token",
        "https://[secret-token/x",
        "https://hooks.slack.com:abc/services/secret-token",
        "https://hooks.slack.com:0/services/secret-token",
    ],
)
def test_invalid_slack_webhook_url_is_rejected_without_its_value(raw: str) -> None:
    with pytest.raises(RuntimeError) as raised:
        Settings.from_env({**REQUIRED, "DISPYTCHR_SLACK_WEBHOOK_URL": raw})

    assert str(raised.value) == "DISPYTCHR_SLACK_WEBHOOK_URL must be an https URL"
    assert raised.value.__context__ is None
