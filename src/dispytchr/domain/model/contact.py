from dataclasses import dataclass, field
from enum import StrEnum
from typing import Self

from dispytchr.domain.errors import InvalidConsent
from dispytchr.domain.model.email import Email
from dispytchr.domain.model.identifiers import ConsentId, ContactId, RequestId, SourceId
from dispytchr.domain.model.timestamp import Timestamp


class ConsentPurpose(StrEnum):
    NEWSLETTER = "newsletter"


@dataclass(frozen=True, slots=True)
class ConsentProof:
    """One recorded act of consent: when, from where, through which request and wording."""

    id: ConsentId
    granted_at: Timestamp
    source_id: SourceId
    request_id: RequestId
    wording_version: str

    def __post_init__(self) -> None:
        if not self.wording_version:
            raise InvalidConsent("consent wording version must not be empty")


@dataclass(slots=True)
class Consent:
    """The active consent of a contact for one purpose, with every proof recorded for it."""

    purpose: ConsentPurpose
    proofs: list[ConsentProof]

    def __post_init__(self) -> None:
        if not self.proofs:
            raise InvalidConsent("a consent needs at least one proof")

    @property
    def granted_at(self) -> Timestamp:
        return self.proofs[0].granted_at

    @property
    def granted_from(self) -> SourceId:
        return self.proofs[0].source_id


@dataclass(slots=True)
class Contact:
    """A person known by their normalized email address. Owns their consents."""

    id: ContactId
    email: Email
    first_seen_at: Timestamp
    consents: dict[ConsentPurpose, Consent] = field(default_factory=dict)

    @classmethod
    def new(cls, id: ContactId, email: Email, first_seen_at: Timestamp) -> Self:
        return cls(id=id, email=email, first_seen_at=first_seen_at)

    def record_newsletter_consent(self, proof: ConsentProof) -> None:
        self._record_consent(ConsentPurpose.NEWSLETTER, proof)

    def active_consent(self, purpose: ConsentPurpose) -> Consent | None:
        return self.consents.get(purpose)

    def consented_through(self, purpose: ConsentPurpose, request_id: RequestId) -> bool:
        """Whether this request granted or renewed the consent for `purpose`."""
        consent = self.consents.get(purpose)
        return consent is not None and any(p.request_id == request_id for p in consent.proofs)

    def _record_consent(self, purpose: ConsentPurpose, proof: ConsentProof) -> None:
        consent = self.consents.get(purpose)
        if consent is None:
            self.consents[purpose] = Consent(purpose=purpose, proofs=[proof])
        elif all(existing.id != proof.id for existing in consent.proofs):
            consent.proofs.append(proof)
