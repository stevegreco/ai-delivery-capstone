"""How much of an order can still be refunded (P3)."""

from collections.abc import Iterable

from refunds.records import Order, Refund, Status

COUNTED = {Status.PAID, Status.WAITING}


def cents_left(order: Order, refunds: Iterable[Refund]) -> int:
    used = sum(r.amount_cents for r in refunds
               if r.order_id == order.order_id and r.status in COUNTED)
    return order.paid_cents - used
