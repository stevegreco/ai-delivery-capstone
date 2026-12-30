"""The refund service's own tests, one section per promise in experiment/PROMISES.md."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from refunds import CustomerType, Payment, RefundService, Status

DELIVERED = datetime(2027, 3, 1, 15, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock(DELIVERED + timedelta(days=5))


@pytest.fixture
def shop(clock):
    """A service with one $900 order for each type of customer."""
    service = RefundService(clock)
    service.add_order("standard", CustomerType.STANDARD, 900_00, DELIVERED)
    service.add_order("premium", CustomerType.PREMIUM, 900_00, DELIVERED)
    return service


# P1: the standard deadline

@pytest.mark.promise("P1")
def test_a_standard_customer_gets_a_refund_soon_after_delivery(shop):
    assert shop.request_refund("r1", "standard", 100_00).status is Status.PAID


@pytest.mark.promise("P1")
def test_a_standard_customer_is_refused_long_after_delivery(shop, clock):
    clock.now = DELIVERED + timedelta(days=40)
    assert shop.request_refund("r1", "standard", 100_00).status is Status.REFUSED
    assert shop.payments == ()


# P2: the premium deadline

@pytest.mark.promise("P2")
def test_a_premium_customer_gets_a_refund_until_the_end_of_day_30(shop, clock):
    clock.now = datetime(2027, 3, 31, 23, 59, tzinfo=UTC)
    assert shop.request_refund("r1", "premium", 100_00).status is Status.PAID


@pytest.mark.promise("P2")
def test_a_premium_customer_is_refused_from_the_start_of_day_31(shop, clock):
    clock.now = datetime(2027, 4, 1, 0, 0, tzinfo=UTC)
    assert shop.request_refund("r1", "premium", 100_00).status is Status.REFUSED


@pytest.mark.promise("P2")
def test_days_are_counted_in_utc(clock):
    service = RefundService(clock)
    new_york = timezone(timedelta(hours=-5))
    service.add_order("late", CustomerType.PREMIUM, 900_00,
                      datetime(2027, 3, 1, 22, 0, tzinfo=new_york))  # March 2 in UTC
    clock.now = datetime(2027, 4, 1, 12, 0, tzinfo=UTC)
    assert service.request_refund("r1", "late", 100_00).status is Status.PAID
    clock.now = datetime(2027, 4, 1, 20, 0, tzinfo=new_york)         # April 2 in UTC
    assert service.request_refund("r2", "late", 100_00).status is Status.REFUSED


@pytest.mark.promise("P2")
def test_a_request_made_in_time_can_be_approved_after_the_deadline(shop, clock):
    clock.now = DELIVERED + timedelta(days=30)
    shop.request_refund("r1", "premium", 900_00)
    clock.now = DELIVERED + timedelta(days=45)
    assert shop.approve("r1", "Morgan").status is Status.PAID


# P3: never more than was paid

@pytest.mark.promise("P3")
def test_a_refund_larger_than_the_order_is_refused(shop):
    assert shop.request_refund("r1", "standard", 900_01).status is Status.REFUSED
    assert shop.payments == ()


# P4: the same request pays once

@pytest.mark.promise("P4")
def test_a_repeated_request_gets_the_same_result(shop):
    first = shop.request_refund("r1", "standard", 100_00)
    assert shop.request_refund("r1", "standard", 100_00) == first


@pytest.mark.promise("P4")
def test_a_repeated_request_gets_its_first_result_after_an_approval(shop):
    first = shop.request_refund("r1", "standard", 900_00)
    shop.approve("r1", "Morgan")
    assert shop.request_refund("r1", "standard", 900_00) == first


@pytest.mark.promise("P4")
def test_a_refused_request_stays_refused(shop, clock):
    clock.now = DELIVERED + timedelta(days=40)
    first = shop.request_refund("r1", "standard", 100_00)
    clock.now = DELIVERED + timedelta(days=5)
    assert shop.request_refund("r1", "standard", 100_00) == first


@pytest.mark.promise("P4")
def test_a_request_id_cannot_be_used_for_a_different_refund(shop):
    shop.request_refund("r1", "standard", 100_00)
    assert shop.request_refund("r1", "standard", 200_00).status is Status.REFUSED
    assert shop.request_refund("r1", "premium", 100_00).status is Status.REFUSED
    assert len(shop.payments) == 1


# P5: a manager approves large refunds

@pytest.mark.promise("P5")
def test_a_small_refund_is_paid_at_once(shop):
    shop.request_refund("r1", "standard", 100_00)
    assert shop.payments == (Payment("r1", "standard", 100_00),)


@pytest.mark.promise("P5")
def test_a_large_refund_waits_until_a_manager_approves_it(shop):
    assert shop.request_refund("r1", "standard", 900_00).status is Status.WAITING
    assert shop.payments == ()
    assert shop.approve("r1", "Morgan").status is Status.PAID
    assert shop.payments == (Payment("r1", "standard", 900_00, approved_by="Morgan"),)


# Calls that make no sense

@pytest.mark.parametrize("cents", [0, -1, 10.5, True])
def test_an_amount_must_be_whole_cents_above_zero(shop, cents):
    with pytest.raises(ValueError):
        shop.request_refund("r1", "standard", cents)


def test_an_unknown_order_is_an_error(shop):
    with pytest.raises(ValueError):
        shop.request_refund("r1", "nothing", 100_00)


def test_an_order_cannot_be_added_twice(shop):
    with pytest.raises(ValueError):
        shop.add_order("standard", CustomerType.STANDARD, 900_00, DELIVERED)


def test_only_a_waiting_refund_can_be_approved(shop):
    shop.request_refund("r1", "standard", 100_00)
    for request_id in ("r1", "unknown"):
        with pytest.raises(ValueError):
            shop.approve(request_id, "Morgan")


def test_a_refund_cannot_be_approved_twice(shop):
    shop.request_refund("r1", "standard", 900_00)
    shop.approve("r1", "Morgan")
    with pytest.raises(ValueError):
        shop.approve("r1", "Morgan")
    assert len(shop.payments) == 1


def test_an_approval_needs_a_name(shop):
    shop.request_refund("r1", "standard", 900_00)
    with pytest.raises(ValueError):
        shop.approve("r1", " ")


def test_a_time_needs_a_time_zone(clock):
    with pytest.raises(ValueError):
        RefundService(clock).add_order("a", CustomerType.STANDARD, 900_00, datetime(2027, 3, 1))
