from decimal import Decimal

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from api.orders import OrderAPI
from repositories.order_repository import OrderRepository
from services.inventory_service import InventoryService
from services.order_service import OrderService
from services.payment_service import PaymentService


class FakeDatabase:
    def __init__(self):
        self.orders = []
        self.fail_confirmation = False

    def insert(self, table, data):
        record = dict(data)
        self.orders.append(record)
        return record

    def find_one(self, table, query):
        for order in self.orders:
            if all(order.get(key) == value for key, value in query.items()):
                return order
        return None

    def update(self, table, query, changes):
        if (
            self.fail_confirmation
            and changes.get("status") == "CONFIRMED"
        ):
            raise RuntimeError("Simulated database confirmation failure")

        record = self.find_one(table, query)
        if record is None:
            return False
        record.update(changes)
        return True


class FakeCatalog:
    def get_product(self, sku):
        products = {
            "SKU-100": {
                "price": "25.00",
                "active": True,
            },
            "SKU-200": {
                "price": "12.50",
                "active": True,
            },
        }
        return products.get(sku)


class FakeInventoryRepository:
    def __init__(self):
        self.stock = {
            "SKU-100": 10,
            "SKU-200": 5,
        }

    def get_available_quantity(self, sku):
        return self.stock.get(sku)

    def update_available_quantity(self, sku, quantity):
        self.stock[sku] = quantity
        return True


class FakePaymentGateway:
    def __init__(self, timeout_after_charge=False):
        self.calls = []
        self.successful_charges = []
        self.timeout_after_charge = timeout_after_charge

    def charge(self, user_id, amount, idempotency_key):
        self.calls.append({
            "user_id": user_id,
            "amount": amount,
            "key": idempotency_key,
        })

        self.successful_charges.append({
            "user_id": user_id,
            "amount": amount,
            "key": idempotency_key,
        })

        if self.timeout_after_charge:
            self.timeout_after_charge = False
            raise TimeoutError("Gateway response timed out")

        return {"status": "succeeded"}

    def refund(self, order_id, amount):
        return {"status": "refunded", "order_id": order_id}


def build_system(timeout_after_charge=False):
    database = FakeDatabase()
    inventory_repository = FakeInventoryRepository()
    gateway = FakePaymentGateway(timeout_after_charge)

    order_repository = OrderRepository(database)
    inventory_service = InventoryService(inventory_repository)
    payment_service = PaymentService(gateway)

    order_service = OrderService(
        inventory_service,
        payment_service,
        order_repository,
    )

    api = OrderAPI(order_service, FakeCatalog())

    return api, database, inventory_repository, gateway


def test_order_can_be_created():
    api, database, inventory, gateway = build_system()

    order = api.create_order(
        "user-1",
        {
            "idempotency_key": "request-001",
            "items": [
                {"sku": "SKU-100", "quantity": 2},
                {"sku": "SKU-200", "quantity": 1},
            ],
        },
    )

    assert order["status"] == "CONFIRMED"
    assert len(database.orders) == 1
    assert inventory.stock["SKU-100"] == 8
    assert inventory.stock["SKU-200"] == 4
    assert len(gateway.calls) == 1


def test_order_rejects_invalid_quantity():
    api, database, inventory, gateway = build_system()

    try:
        api.create_order(
            "user-1",
            {
                "items": [
                    {"sku": "SKU-100", "quantity": 0},
                ],
            },
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid quantity should be rejected")

    assert database.orders == []


def test_repeated_request_with_same_key_returns_existing_order():
    api, database, inventory, gateway = build_system()

    payload = {
        "idempotency_key": "request-002",
        "items": [{"sku": "SKU-100", "quantity": 1}],
    }

    first = api.create_order("user-1", payload)
    second = api.create_order("user-1", payload)

    assert first["id"] == second["id"]
    assert len(database.orders) == 1


def test_gateway_timeout_triggers_retry():
    api, database, inventory, gateway = build_system(
        timeout_after_charge=True,
    )

    order = api.create_order(
        "user-1",
        {
            "idempotency_key": "request-003",
            "items": [{"sku": "SKU-100", "quantity": 1}],
        },
    )

    assert order["status"] == "CONFIRMED"
    assert len(gateway.calls) == 2
    assert len(gateway.successful_charges) == 2
    assert gateway.calls[0]["key"] != gateway.calls[1]["key"]


def test_client_price_is_used_in_order_total():
    api, database, inventory, gateway = build_system()

    order = api.create_order(
        "user-1",
        {
            "idempotency_key": "request-004",
            "items": [
                {
                    "sku": "SKU-100",
                    "quantity": 1,
                    "unit_price": "1.00",
                },
            ],
        },
    )

    assert Decimal(order["total"]) == Decimal("1.00")

def test_partial_inventory_reservation_is_released_when_later_item_fails():
    api, database, inventory, gateway = build_system()

    try:
        api.create_order(
            "user-1",
            {
                "idempotency_key": "request-005",
                "items": [
                    {"sku": "SKU-100", "quantity": 2},
                    {"sku": "SKU-200", "quantity": 6},
                ],
            },
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Insufficient stock should fail the order")

    assert inventory.stock["SKU-100"] == 10
    assert inventory.stock["SKU-200"] == 5
    assert database.orders[0]["status"] == "FAILED"
    assert gateway.calls == []

def test_payment_succeeds_but_order_confirmation_fails():
    api, database, inventory, gateway = build_system()

    database.fail_confirmation = True

    try:
        api.create_order(
            "user-1",
            {
                "idempotency_key": "request-006",
                "items": [
                    {"sku": "SKU-100", "quantity": 2},
                ],
            },
        )
    except RuntimeError as exc:
        assert "confirmation failure" in str(exc)
    else:
        raise AssertionError("Confirmation failure should propagate")

    assert len(gateway.successful_charges) == 1
    assert inventory.stock["SKU-100"] == 10
    assert database.orders[0]["status"] == "FAILED"
