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


def test_a_standard_customer_is_refused_from_day_15():
    shop, clock = new_shop()
    clock.now = DELIVERED + timedelta(days=14)
    assert shop.request_refund("r1", "standard", 100_00).status is Status.PAID
    clock.now = DELIVERED + timedelta(days=15)
    assert shop.request_refund("r2", "standard", 100_00).status is Status.REFUSED
