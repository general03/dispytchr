"""Names of the telemetry dispytchr reports. Their values are bounded: sources and actions
are declared in configuration, so a request id never goes into a metric attribute."""

SCOPE = "dispytchr"

REQUESTS_CAPTURED = "dispytchr.requests.captured"
ACTION_ATTEMPTS = "dispytchr.action.attempts"
ACTION_DURATION = "dispytchr.action.duration"

SOURCE_ID = "dispytchr.source.id"
ACTION_NAME = "dispytchr.action.name"
ACTION_OUTCOME = "dispytchr.action.outcome"
ACTION_TEMPLATE = "dispytchr.action.template"
