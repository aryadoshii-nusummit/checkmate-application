from models import OrderStatus


class OrderService:
    def __init__(self, inventory_service, payment_service, order_repository):
        self.inventory_service = inventory_service
        self.payment_service = payment_service
        self.order_repository = order_repository

    def create_order(
        self,
        user_id: str,
        items: list,
        total,
        idempotency_key: str | None = None,
    ):
        existing = self.order_repository.find_by_idempotency_key(
            user_id,
            idempotency_key,
        )

        if existing:
            return existing

        order = self.order_repository.create_pending_order(
            user_id=user_id,
            items=items,
            total=total,
            idempotency_key=idempotency_key,
        )
        order_id = order["id"]
        reserved_items = []

        try:
            for item in items:
                self.inventory_service.reserve_stock(
                    item.sku,
                    item.quantity,
                )
                reserved_items.append(item)

            self.payment_service.charge(
                user_id=user_id,
                amount=total,
                order_id=order_id,
            )

            self.order_repository.update_status(
                order_id,
                OrderStatus.CONFIRMED.value,
            )

            return self.order_repository.get_order(order_id)

        except Exception:
            for item in reversed(reserved_items):
                self.inventory_service.release_stock(
                    item.sku,
                    item.quantity,
                )

            self.order_repository.update_status(
                order_id,
                OrderStatus.FAILED.value,
            )
            raise

    def cancel_order(self, order_id: str):
        order = self.order_repository.get_order(order_id)

        if order is None:
            raise ValueError("Order not found")

        if order["status"] == OrderStatus.CANCELLED.value:
            return order

        if order["status"] != OrderStatus.CONFIRMED.value:
            raise ValueError("Only confirmed orders can be cancelled")

        self.payment_service.refund(
            order_id=order_id,
            amount=order["total"],
        )

        for item in order["items"]:
            self.inventory_service.release_stock(
                item["sku"],
                int(item["quantity"]),
            )

        self.order_repository.update_status(
            order_id,
            OrderStatus.CANCELLED.value,
        )

        return self.order_repository.get_order(order_id)
