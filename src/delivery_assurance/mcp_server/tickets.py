"""Where tickets are kept: table decision_ticket. What a ticket is for is in core.py.

In the database, because an assistant's app may run several copies of this server. Claude Desktop
does: the model's call can open a draft in one copy and the person's click can reach the other. A
ticket in one copy's memory was unknown to the other, and every click was refused.

Only a hash is stored, so nobody can read a usable ticket out of the table.
"""

import hashlib
from datetime import datetime, timedelta

from sqlalchemy import Connection, DateTime, MetaData, Text, delete, func, insert, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from delivery_assurance.models import NAMING

LASTS = timedelta(hours=24)         # as long as a test run waits for its approval


class TicketBase(DeclarativeBase):
    """Not UsageBase: show_draft creates missing UsageBase tables in a transaction that is still open
    when it issues a ticket on a second connection, which would wait for the first one forever."""
    metadata = MetaData(naming_convention=NAMING)


class DecisionTicket(TicketBase):
    __tablename__ = "decision_ticket"
    hash: Mapped[str] = mapped_column(Text, primary_key=True)
    action: Mapped[str] = mapped_column(Text)           # the kind of decision it is good for
    subject: Mapped[dict] = mapped_column(JSONB)        # the item, as it was on screen
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def ensure_table(conn: Connection) -> None:
    if not inspect(conn).has_table(DecisionTicket.__tablename__):
        # Two copies start together, and only one may create it.
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('create decision_ticket'))"))
        TicketBase.metadata.create_all(conn, checkfirst=True)


def hashed(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


def save(conn: Connection, ticket: str, action: str, subject: dict, expires_at: datetime | None = None) -> None:
    """Keeps a ticket, and clears out the expired ones. expires_at: for one that is given back."""
    ensure_table(conn)
    conn.execute(delete(DecisionTicket).where(DecisionTicket.expires_at <= func.now()))
    conn.execute(insert(DecisionTicket).values(hash=hashed(ticket), action=action, subject=subject,
                                               expires_at=expires_at or func.now() + LASTS))


def take(conn: Connection, ticket: str, action: str) -> tuple[dict, datetime] | None:
    """Removes the ticket and returns its subject and expiry. None: unknown, used, expired, or for another
    kind of decision, and then it stays. Of two clicks at once, the database lets one delete it."""
    ensure_table(conn)
    row = conn.execute(delete(DecisionTicket).where(
        DecisionTicket.hash == hashed(ticket), DecisionTicket.action == action,
        DecisionTicket.expires_at > func.now()).returning(DecisionTicket.subject, DecisionTicket.expires_at)).first()
    return (row.subject, row.expires_at) if row else None
