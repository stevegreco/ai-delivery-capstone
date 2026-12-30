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


def test_the_limit_is_exactly_500_dollars():
    shop, _ = new_shop()
    assert shop.request_refund("r1", "standard", 500_00).status is Status.PAID
    assert shop.request_refund("r2", "premium", 500_01).status is Status.WAITING
    assert [p.request_id for p in shop.payments] == ["r1"]
