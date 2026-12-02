from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

contacts = Table(
    "contacts",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
)

customer_requests = Table(
    "customer_requests",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("contact_id", Uuid, ForeignKey("contacts.id"), nullable=False, index=True),
    Column("source_id", Text, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False),
    Column("payload", JSONB, nullable=False),
)

consents = Table(
    "consents",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("contact_id", Uuid, ForeignKey("contacts.id"), nullable=False, index=True),
    Column("purpose", Text, nullable=False),
    Column("granted_at", DateTime(timezone=True), nullable=False),
    Column("source_id", Text, nullable=False),
    Column("request_id", Uuid, nullable=False),
    Column("wording_version", Text, nullable=False),
    # The contact (and its consents) is saved before the request that carries the
    # consent, within the same transaction: check the reference at commit time.
    ForeignKeyConstraint(
        ["request_id"], ["customer_requests.id"], deferrable=True, initially="DEFERRED"
    ),
)

action_attempts = Table(
    "action_attempts",
    metadata,
    Column("request_id", Uuid, ForeignKey("customer_requests.id"), nullable=False),
    Column("action_name", Text, nullable=False),
    Column("attempted_at", DateTime(timezone=True), nullable=False),
    Column("outcome", Text, nullable=False),
    Column("error_summary", Text, nullable=True),
    # A request runs each action of its source once.
    PrimaryKeyConstraint("request_id", "action_name"),
)

pending_actions = Table(
    "pending_actions",
    metadata,
    Column("request_id", Uuid, ForeignKey("customer_requests.id"), nullable=False),
    Column("action_name", Text, nullable=False),
    Column("position", Integer, nullable=False),
    Column("tries", Integer, nullable=False),
    Column("due_at", DateTime(timezone=True), nullable=False, index=True),
    Column("locked_until", DateTime(timezone=True), nullable=True),
    Column("last_error", Text, nullable=True),
    PrimaryKeyConstraint("request_id", "action_name"),
)
