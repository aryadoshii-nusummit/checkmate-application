from decimal import Decimal
from uuid import uuid4


class OrderRepository:
    def __init__(self, database):
        self.database = database

    def create_pending_order(
        self,
        user_id: str,
        items: list,
        total: Decimal,
        idempotency_key: str | None,
    ):
        return self.database.insert(
            "orders",
            {
                "id": str(uuid4()),
                "user_id": user_id,
                "items": [item.to_dict() for item in items],
                "total": str(total),
                "status": "PENDING",
                "idempotency_key": idempotency_key,
            },
        )

    def find_by_idempotency_key(self, user_id: str, key: str | None):
        if not key:
            return None

        return self.database.find_one(
            "orders",
            {
                "user_id": user_id,
                "idempotency_key": key,
            },
        )

    def update_status(self, order_id: str, status: str):
        return self.database.update(
            "orders",
            {"id": order_id},
            {"status": status},
        )

    def get_order(self, order_id: str):
        return self.database.find_one(
            "orders",
            {"id": order_id},
        )
