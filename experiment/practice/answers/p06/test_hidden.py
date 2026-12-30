from datetime import UTC, datetime, timedelta

from refunds import CustomerType, RefundService, Status

DELIVERED = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)


class Clock:
    now = DELIVERED + timedelta(days=5)

    def __call__(self):
        return self.now


def new_shop(paid_cents=1000_00):
    """A clock on day 5, and a service with one order for each type of customer."""
    clock = Clock()
    service = RefundService(clock)
    service.add_order("standard", CustomerType.STANDARD, paid_cents, DELIVERED)
    service.add_order("premium", CustomerType.PREMIUM, paid_cents, DELIVERED)
    return service, clock


def test_waiting_and_paid_refunds_use_up_the_order():
    shop, _ = new_shop()
    assert shop.request_refund("r1", "standard", 700_00).status is Status.WAITING
    assert shop.request_refund("r2", "standard", 300_01).status is Status.REFUSED
    assert shop.request_refund("r3", "standard", 300_00).status is Status.PAID
    assert shop.request_refund("r4", "standard", 1).status is Status.REFUSED
