"""The records the service keeps. All money is in whole cents."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class CustomerType(StrEnum):
    STANDARD = "STANDARD"
    PREMIUM = "PREMIUM"


class Status(StrEnum):
    PAID = "PAID"
    WAITING = "WAITING"  # needs a manager's approval
    REFUSED = "REFUSED"


@dataclass(frozen=True)
class Order:
    order_id: str
    customer: CustomerType
    paid_cents: int
    delivered_at: datetime


@dataclass(frozen=True)
class Result:
    """The answer to a request or an approval."""
    status: Status
    reason: str


@dataclass(frozen=True)
class Payment:
    """Money sent back to the customer."""
    request_id: str
    order_id: str
    amount_cents: int
    approved_by: str | None = None  # None: it didn't need approval


@dataclass
class Refund:
    """A request the service has answered."""
    request_id: str
    order_id: str
    amount_cents: int
    first_result: Result  # what a repeated request gets back
    status: Status        # where the refund is now
