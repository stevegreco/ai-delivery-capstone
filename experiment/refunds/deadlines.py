"""How long after delivery a customer can ask for a refund (P1, P2)."""

from datetime import UTC, date, datetime

from refunds.records import CustomerType, Order

DEADLINE_DAYS = {CustomerType.STANDARD: 14, CustomerType.PREMIUM: 30}


def utc_date(moment: datetime) -> date:
    if moment.tzinfo is None:
        raise ValueError("a time needs a time zone")
    return moment.astimezone(UTC).date()


def is_in_time(order: Order, requested_at: datetime) -> bool:
    days = (utc_date(requested_at) - utc_date(order.delivered_at)).days
    return days <= DEADLINE_DAYS[order.customer]
