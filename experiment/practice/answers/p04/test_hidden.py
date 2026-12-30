from datetime import UTC, datetime, timedelta, timezone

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


def test_the_delivery_date_is_a_utc_date():
    shop, clock = new_shop()
    new_york = timezone(timedelta(hours=-5))
    shop.add_order("late", CustomerType.STANDARD, 1000_00,
                   datetime(2027, 3, 1, 22, 0, tzinfo=new_york))  # March 2 in UTC
    clock.now = datetime(2027, 3, 16, 12, 0, tzinfo=UTC)          # day 14
    assert shop.request_refund("r1", "late", 100_00).status is Status.PAID
