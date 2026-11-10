from dataclasses import dataclass
from typing import Self

from dispytchr.domain.errors import InvalidEmail

MAX_LENGTH = 254


@dataclass(frozen=True, slots=True)
class Email:
    """A normalized email address. Build it from user input with `Email.parse`."""

    value: str

    def __post_init__(self) -> None:
        reason = self._rejection_reason(self.value)
        if reason:
            raise InvalidEmail(f"invalid email address: {reason}")

    @classmethod
    def parse(cls, raw: str) -> Self:
        return cls(cls._normalize(raw))

    def __str__(self) -> str:
        return self.value

    @staticmethod
    def _normalize(raw: str) -> str:
        return raw.strip().lower()

    @staticmethod
    def _rejection_reason(value: str) -> str | None:
        if value != Email._normalize(value):
            return "not normalized"
        if len(value) > MAX_LENGTH:
            return f"longer than {MAX_LENGTH} characters"
        if any(char.isspace() for char in value):
            return "contains whitespace"
        if value.count("@") != 1:
            return "must contain exactly one '@'"
        local, domain = value.split("@")
        if not local:
            return "empty local part"
        if "." not in domain or not all(domain.split(".")):
            return "domain must contain a dot between non-empty labels"
        return None
