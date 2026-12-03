"""Каталог, кошик, замовлення та імітація оплати."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from threading import RLock


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    price: Decimal
    quantity: int


class ProductRepository:
    def __init__(self) -> None:
        self._products: dict[int, Product] = {}
        self.lock = RLock()

    def add(self, product: Product) -> None:
        try:
            price = Decimal(str(product.price))
        except InvalidOperation as error:
            raise ValueError("Invalid price") from error
        if not price.is_finite() or price <= 0:
            raise ValueError("Invalid price")
        if type(product.quantity) is not int or product.quantity < 0:
            raise ValueError("Invalid stock quantity")
        with self.lock:
            if product.id in self._products:
                raise ValueError("Duplicate product ID")
            self._products[product.id] = replace(product, price=price)

    def get(self, product_id: int) -> Product:
        with self.lock:
            return self._products[product_id]

    def get_all(self) -> list[Product]:
        with self.lock:
            return list(self._products.values())

    def remove(self, product_id: int) -> None:
        with self.lock:
            del self._products[product_id]

    def set_stock(self, product_id: int, quantity: int) -> None:
        if type(quantity) is not int or quantity < 0:
            raise ValueError("Invalid stock quantity")
        with self.lock:
            self._products[product_id] = replace(self.get(product_id), quantity=quantity)


class CartService:
    def __init__(self, repository: ProductRepository) -> None:
        self._repository = repository
        self._items: dict[int, int] = {}
        self.revision = 0

    def add(self, product_id: int, quantity: int = 1) -> None:
        self._validate_quantity(quantity)
        with self._repository.lock:
            self.update_quantity(product_id, self._items.get(product_id, 0) + quantity)

    def remove(self, product_id: int) -> None:
        with self._repository.lock:
            del self._items[product_id]
            self.revision += 1

    def update_quantity(self, product_id: int, quantity: int) -> None:
        self._validate_quantity(quantity)
        with self._repository.lock:
            product = self._repository.get(product_id)
            if quantity > product.quantity:
                raise ValueError("Insufficient stock")
            if self._items.get(product_id) != quantity:
                self._items[product_id] = quantity
                self.revision += 1

    @staticmethod
    def _validate_quantity(quantity: int) -> None:
        if type(quantity) is not int or quantity <= 0:
            raise ValueError("Quantity must be a positive integer")

    def snapshot(self) -> tuple[tuple[int, int], ...]:
        with self._repository.lock:
            return tuple(self._items.items())

    def total(self) -> Decimal:
        with self._repository.lock:
            return sum(
                (self._repository.get(product_id).price * count for product_id, count in self.snapshot()),
                start=Decimal("0"),
            )

    def clear(self) -> None:
        with self._repository.lock:
            self._items.clear()
            self.revision += 1


class PaymentStatus(StrEnum):
    PAID = "paid"
    DECLINED = "declined"
    ERROR = "error"


class PaymentService:
    def __init__(self, charge: Callable[[Decimal], bool] | None = None) -> None:
        self._charge = charge

    def pay(self, amount: Decimal) -> PaymentStatus:
        if not amount.is_finite() or amount <= 0:
            raise ValueError("Invalid payment amount")
        if self._charge is None:
            return PaymentStatus.PAID
        try:
            paid = self._charge(amount)
        except Exception:
            return PaymentStatus.ERROR
        return PaymentStatus.PAID if paid else PaymentStatus.DECLINED


class OrderStatus(StrEnum):
    PENDING = "pending"
    PAID = "paid"
    PAYMENT_FAILED = "payment_failed"
    PAYMENT_ERROR = "payment_error"


@dataclass(frozen=True)
class Order:
    id: int
    items: tuple[tuple[int, int], ...]
    total: Decimal
    cart_revision: int
    status: OrderStatus = OrderStatus.PENDING


class OrderService:
    def __init__(
        self, repository: ProductRepository, cart: CartService, payment: PaymentService
    ) -> None:
        self._repository = repository
        self._cart = cart
        self._payment = payment
        self._orders: dict[int, Order] = {}
        self._latest: Order | None = None

    def _stock_after_sale(self, items: tuple[tuple[int, int], ...]) -> dict[int, int]:
        stock = {}
        for product_id, count in items:
            remaining = self._repository.get(product_id).quantity - count
            if remaining < 0:
                raise ValueError("Insufficient stock")
            stock[product_id] = remaining
        return stock

    def create_order(self) -> Order:
        with self._repository.lock:
            items = self._cart.snapshot()
            if not items:
                raise ValueError("Cart is empty")
            self._stock_after_sale(items)
            revision = self._cart.revision
            if self._latest is not None and self._latest.cart_revision == revision:
                return self._latest
            order = Order(len(self._orders) + 1, items, self._cart.total(), revision)
            self._orders[order.id] = order
            self._latest = order
            return order

    def pay_order(self, order_id: int) -> Order:
        with self._repository.lock:
            order = self._orders[order_id]
            if order.status in (OrderStatus.PAID, OrderStatus.PAYMENT_ERROR):
                return order
            if order.cart_revision != self._cart.revision:
                raise ValueError("Cart has changed since order creation")
            stock = self._stock_after_sale(order.items)
            try:
                result = self._payment.pay(order.total)
            except Exception:
                result = PaymentStatus.ERROR
            status = OrderStatus.PAYMENT_ERROR
            if result is PaymentStatus.PAID:
                for product_id, remaining in stock.items():
                    self._repository.set_stock(product_id, remaining)
                self._cart.clear()
                status = OrderStatus.PAID
            elif result is PaymentStatus.DECLINED:
                status = OrderStatus.PAYMENT_FAILED
            order = replace(order, status=status)
            self._orders[order.id] = order
            self._latest = order
            return order


class OnlineStore:
    def __init__(self, payment: PaymentService | None = None) -> None:
        self.repository = ProductRepository()
        self.cart = CartService(self.repository)
        self.payment = payment if payment is not None else PaymentService()
        self.orders = OrderService(self.repository, self.cart, self.payment)
