from decimal import Decimal

import pytest

from ..app.store import OnlineStore, Product


@pytest.fixture
def store() -> OnlineStore:
    store = OnlineStore()
    store.repository.add(Product(1, "Laptop", Decimal("999.90"), 3))
    store.repository.add(Product(2, "Mouse", Decimal("25.05"), 5))
    return store
