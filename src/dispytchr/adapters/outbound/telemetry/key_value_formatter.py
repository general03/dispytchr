import logging

from opentelemetry.trace import format_trace_id, get_current_span

_STANDARD_FIELDS = frozenset(
    {*vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None)), "message", "asctime"}
)


class KeyValueFormatter(logging.Formatter):
    """One line per record: `time=... level=... logger=... message="..." key=value...`.

    The fields passed with `extra=` are written; `exc_info` is not, as an exception
    message can quote personal data.
    """

    def format(self, record: logging.LogRecord) -> str:
        fields: dict[str, object] = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **{k: v for k, v in vars(record).items() if k not in _STANDARD_FIELDS},
        }
        span_context = get_current_span().get_span_context()
        if span_context.is_valid:
            fields["trace_id"] = format_trace_id(span_context.trace_id)
        return " ".join(f"{key}={self._value(value)}" for key, value in fields.items())

    @staticmethod
    def _value(value: object) -> str:
        text = str(value)
        if text and not any(c.isspace() or c in '"=' for c in text):
            return text
        escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
