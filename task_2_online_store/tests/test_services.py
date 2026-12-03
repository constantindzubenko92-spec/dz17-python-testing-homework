"""Модульні перевірки каталогу, кошика, оплати та замовлень."""

from decimal import Decimal
from unittest.mock import Mock, create_autospec

import pytest

from ..app.store import (
    CartService,
    OnlineStore,
    OrderService,
    OrderStatus,
    PaymentService,
    PaymentStatus,
    Product,
    ProductRepository,
)


def test_repository_add_get_and_list() -> None:
    repository = ProductRepository()
    product = Product(1, "Laptop", Decimal("20"), 1)
    repository.add(product)
    assert repository.get(1) == product
    assert repository.get_all() == [product]


def test_repository_remove(store: OnlineStore) -> None:
    store.repository.remove(1)
    assert [product.id for product in store.repository.get_all()] == [2]
    with pytest.raises(KeyError):
        store.repository.get(1)


def test_repository_rejects_duplicate(store: OnlineStore) -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        store.repository.add(Product(1, "Duplicate", Decimal("1"), 1))
    assert store.repository.get(1).name == "Laptop"


@pytest.mark.parametrize("price", ["0", "-0.01", "NaN", "Infinity"])
def test_repository_rejects_invalid_price(price: str) -> None:
    repository = ProductRepository()
    with pytest.raises(ValueError, match="price"):
        repository.add(Product(1, "Laptop", Decimal(price), 1))
    assert repository.get_all() == []


def test_repository_rejects_non_numeric_price() -> None:
    from typing import cast

    repository = ProductRepository()
    with pytest.raises(ValueError, match="price"):
        repository.add(Product(1, "Laptop", cast(Decimal, "invalid"), 1))
    assert repository.get_all() == []


@pytest.mark.parametrize("quantity", [-1, True])
def test_repository_rejects_invalid_stock(quantity: int) -> None:
    repository = ProductRepository()
    with pytest.raises(ValueError, match="stock"):
        repository.add(Product(1, "Laptop", Decimal("1"), quantity))


def test_set_stock_rejects_negative_value(store: OnlineStore) -> None:
    with pytest.raises(ValueError, match="stock"):
        store.repository.set_stock(1, -1)
    assert store.repository.get(1).quantity == 3


@pytest.fixture
def cart() -> CartService:
    repository = create_autospec(ProductRepository(), spec_set=True)
    repository.get.return_value = Product(1, "Laptop", Decimal("10.50"), 3)
    return CartService(repository)


def test_cart_adds_quantities(cart: CartService) -> None:
    cart.add(1)
    cart.add(1, 2)
    assert cart.snapshot() == ((1, 3),)
    assert cart.total() == Decimal("31.50")


def test_cart_updates_quantity(cart: CartService) -> None:
    cart.add(1)
    cart.update_quantity(1, 2)
    revision = cart.revision
    cart.update_quantity(1, 2)
    assert cart.total() == Decimal("21.00")
    assert cart.revision == revision


def test_cart_removes_product(cart: CartService) -> None:
    cart.add(1)
    cart.remove(1)
    assert cart.snapshot() == ()
    assert cart.total() == 0


@pytest.mark.parametrize("quantity", [0, -1, True, 4])
def test_cart_rejects_bad_quantity(cart: CartService, quantity: int) -> None:
    with pytest.raises(ValueError):
        cart.add(1, quantity)
    assert cart.snapshot() == ()


@pytest.mark.parametrize("result,expected", [(True, PaymentStatus.PAID), (False, PaymentStatus.DECLINED)])
def test_payment_status(result: bool, expected: PaymentStatus) -> None:
    charge = Mock(return_value=result)
    assert PaymentService(charge).pay(Decimal("42")) is expected
    charge.assert_called_once_with(Decimal("42"))


def test_payment_handles_gateway_exception() -> None:
    charge = Mock(side_effect=TimeoutError)
    assert PaymentService(charge).pay(Decimal("42")) is PaymentStatus.ERROR


@pytest.mark.parametrize("amount", ["0", "-1", "NaN"])
def test_payment_rejects_invalid_amount(amount: str) -> None:
    charge = Mock()
    with pytest.raises(ValueError):
        PaymentService(charge).pay(Decimal(amount))
    charge.assert_not_called()


def test_order_checks_empty_cart_without_payment() -> None:
    repository = create_autospec(ProductRepository(), spec_set=True)
    cart = create_autospec(CartService(ProductRepository()), spec_set=True)
    cart.snapshot.return_value = ()
    payment = create_autospec(PaymentService, instance=True, spec_set=True)
    service = OrderService(repository, cart, payment)
    with pytest.raises(ValueError, match="empty"):
        service.create_order()
    repository.get.assert_not_called()
    payment.pay.assert_not_called()


def test_creating_order_does_not_charge() -> None:
    repository = create_autospec(ProductRepository(), spec_set=True)
    repository.get.return_value = Product(1, "Laptop", Decimal("10.50"), 3)
    cart = create_autospec(CartService(ProductRepository()), spec_set=True)
    cart.snapshot.return_value = ((1, 2),)
    cart.total.return_value = Decimal("21.00")
    cart.revision = 1
    payment = create_autospec(PaymentService, instance=True, spec_set=True)
    order = OrderService(repository, cart, payment).create_order()
    assert order.status is OrderStatus.PENDING
    assert order.total == Decimal("21.00")
    payment.pay.assert_not_called()
    repository.set_stock.assert_not_called()
