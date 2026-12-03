"""Перевірки взаємодії каталогу, кошика, замовлення та оплати."""

from decimal import Decimal
from unittest.mock import patch

import pytest

from ..app.store import OnlineStore, OrderStatus, PaymentStatus


def test_laptop_and_mouse_checkout(store: OnlineStore) -> None:
    store.cart.add(1)
    store.cart.add(2, 2)
    assert store.cart.total() == Decimal("1050.00")
    order = store.orders.create_order()
    assert order.status is OrderStatus.PENDING
    assert order.total == Decimal("1050.00")
    assert store.repository.get(1).quantity == 3

    paid = store.orders.pay_order(order.id)
    assert paid.status is OrderStatus.PAID
    assert [item.quantity for item in store.repository.get_all()] == [2, 3]
    assert store.cart.snapshot() == ()


def test_catalog_product_is_missing(store: OnlineStore) -> None:
    with pytest.raises(KeyError):
        store.cart.add(999)
    assert store.cart.snapshot() == ()


def test_product_removed_after_adding_to_cart(store: OnlineStore) -> None:
    store.cart.add(1)
    store.repository.remove(1)
    with pytest.raises(KeyError):
        store.orders.create_order()


def test_insufficient_stock_before_creating_order(store: OnlineStore) -> None:
    store.cart.add(1, 3)
    store.repository.set_stock(1, 2)
    with pytest.raises(ValueError, match="Insufficient stock"):
        store.orders.create_order()


def test_stock_is_rechecked_before_payment(store: OnlineStore) -> None:
    store.cart.add(1, 3)
    order = store.orders.create_order()
    store.repository.set_stock(1, 2)
    with patch.object(store.payment, "pay") as pay:
        with pytest.raises(ValueError, match="Insufficient stock"):
            store.orders.pay_order(order.id)
    pay.assert_not_called()
    assert store.repository.get(1).quantity == 2


@pytest.mark.parametrize(
    "payment_result,expected",
    [
        (PaymentStatus.DECLINED, OrderStatus.PAYMENT_FAILED),
        (PaymentStatus.ERROR, OrderStatus.PAYMENT_ERROR),
        (TimeoutError(), OrderStatus.PAYMENT_ERROR),
    ],
)
def test_failed_payment_keeps_both_stock_counts(
    store: OnlineStore, payment_result: PaymentStatus | Exception, expected: OrderStatus
) -> None:
    store.cart.add(1)
    store.cart.add(2, 2)
    order = store.orders.create_order()
    before = store.repository.get_all()
    with patch.object(store.payment, "pay", side_effect=[payment_result]) as pay:
        updated = store.orders.pay_order(order.id)
    pay.assert_called_once_with(Decimal("1050.00"))
    assert updated.status is expected
    assert store.repository.get_all() == before
    assert store.cart.snapshot() == ((1, 1), (2, 2))


def test_repeat_checkout_does_not_create_or_charge_twice(store: OnlineStore) -> None:
    store.cart.add(1)
    order = store.orders.create_order()
    assert store.orders.create_order() is order
    with patch.object(store.payment, "pay", return_value=PaymentStatus.PAID) as pay:
        paid = store.orders.pay_order(order.id)
        assert store.orders.pay_order(order.id) is paid
    pay.assert_called_once_with(Decimal("999.90"))
    assert store.repository.get(1).quantity == 2
    with pytest.raises(ValueError, match="empty"):
        store.orders.create_order()


def test_retry_declined_order(store: OnlineStore) -> None:
    store.cart.add(1)
    order = store.orders.create_order()
    with patch.object(store.payment, "pay", side_effect=[PaymentStatus.DECLINED, PaymentStatus.PAID]):
        assert store.orders.pay_order(order.id).status is OrderStatus.PAYMENT_FAILED
        assert store.orders.create_order().id == order.id
        assert store.orders.pay_order(order.id).status is OrderStatus.PAID
    assert store.repository.get(1).quantity == 2


def test_unknown_payment_result_blocks_repeat_charge(store: OnlineStore) -> None:
    store.cart.add(1)
    order = store.orders.create_order()
    with patch.object(store.payment, "pay", return_value=PaymentStatus.ERROR) as pay:
        failed = store.orders.pay_order(order.id)
        assert store.orders.pay_order(order.id) is failed
    pay.assert_called_once_with(Decimal("999.90"))
    assert store.repository.get(1).quantity == 3


def test_cart_change_invalidates_old_unpaid_order(store: OnlineStore) -> None:
    store.cart.add(1)
    old = store.orders.create_order()
    store.cart.add(2)
    with pytest.raises(ValueError, match="changed"):
        store.orders.pay_order(old.id)
    assert store.orders.create_order().id != old.id
