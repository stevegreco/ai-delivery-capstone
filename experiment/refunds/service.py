"""The refund service: takes requests, applies the rules, and pays.

A broken rule gives a REFUSED result. A call that makes no sense, such as an unknown
order or a negative amount, raises an error and changes nothing.
"""

from collections.abc import Callable
from datetime import datetime

from refunds.deadlines import is_in_time, utc_date
from refunds.records import CustomerType, Order, Payment, Refund, Result, Status
from refunds.totals import cents_left

APPROVAL_LIMIT_CENTS = 500_00  # a refund over this waits for a manager (P5)


class RefundService:
    def __init__(self, clock: Callable[[], datetime]):
        """clock returns the current time. Tests pass their own, so they can choose the date."""
        self._clock = clock
        self._orders: dict[str, Order] = {}
        self._refunds: dict[str, Refund] = {}
        self._payments: list[Payment] = []

    @property
    def payments(self) -> tuple[Payment, ...]:
        """Every payment made, oldest first."""
        return tuple(self._payments)

    def add_order(self, order_id: str, customer: CustomerType, paid_cents: int,
                  delivered_at: datetime) -> None:
        if order_id in self._orders:
            raise ValueError(f"order {order_id} already exists")
        check_amount(paid_cents)
        utc_date(delivered_at)  # raises if the time has no time zone
        self._orders[order_id] = Order(order_id, CustomerType(customer), paid_cents, delivered_at)

    def request_refund(self, request_id: str, order_id: str, amount_cents: int) -> Result:
        check_amount(amount_cents)
        if order_id not in self._orders:
            raise ValueError(f"no order {order_id}")

        earlier = self._refunds.get(request_id)
        if earlier:
            if (earlier.order_id, earlier.amount_cents) == (order_id, amount_cents):
                return earlier.first_result
            return Result(Status.REFUSED, "this request ID was used for a different refund")

        result = self._decide(self._orders[order_id], amount_cents)
        self._refunds[request_id] = Refund(request_id, order_id, amount_cents, result, result.status)
        if result.status is Status.PAID:
            self._payments.append(Payment(request_id, order_id, amount_cents))
        return result

    def approve(self, request_id: str, manager: str) -> Result:
        """Pay a refund that is waiting."""
        if not manager.strip():
            raise ValueError("an approval needs the manager's name")
        refund = self._refunds.get(request_id)
        if refund is None or refund.status is not Status.WAITING:
            raise ValueError(f"no refund is waiting under {request_id}")
        refund.status = Status.PAID
        self._payments.append(Payment(request_id, refund.order_id, refund.amount_cents, manager))
        return Result(Status.PAID, f"approved by {manager}")

    def _decide(self, order: Order, amount_cents: int) -> Result:
        if not is_in_time(order, self._clock()):
            return Result(Status.REFUSED, "the refund deadline has passed")
        if amount_cents > cents_left(order, self._refunds.values()):
            return Result(Status.REFUSED, "refunds would add up to more than was paid")
        if amount_cents > APPROVAL_LIMIT_CENTS:
            return Result(Status.WAITING, "a manager has to approve this refund")
        return Result(Status.PAID, "refund paid")


def check_amount(cents: int) -> None:
    if type(cents) is not int or cents <= 0:
        raise ValueError("an amount is a whole number of cents above zero")
