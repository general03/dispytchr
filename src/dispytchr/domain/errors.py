class DomainError(Exception):
    pass


class InvalidEmail(DomainError):
    pass


class InvalidIdentifier(DomainError):
    pass


class InvalidTimestamp(DomainError):
    pass


class InvalidConsent(DomainError):
    pass


class InvalidSource(DomainError):
    pass


class InvalidAction(DomainError):
    pass


class UnknownSource(DomainError):
    def __init__(self, source_id: str) -> None:
        super().__init__(f"unknown source: {source_id!r}")
        self.source_id = source_id
