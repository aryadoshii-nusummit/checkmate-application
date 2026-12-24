from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from models import OrderItem


class OrderAPI:
    def __init__(self, order_service, catalog_repository):
        self.order_service = order_service
        self.catalog_repository = catalog_repository

    def create_order(self, user_id: str, payload: dict):
        raw_items = payload.get("items", [])

        if not isinstance(raw_items, list) or not raw_items:
            raise ValueError("An order must contain at least one item")

        items = []

        for raw in raw_items:
            sku = str(raw.get("sku", "")).strip()
            quantity = int(raw.get("quantity", 0))

            if not sku:
                raise ValueError("SKU is required")

            if quantity < 1 or quantity > 50:
                raise ValueError("Quantity must be between 1 and 50")

            product = self.catalog_repository.get_product(sku)

            if product is None or not product.get("active", False):
                raise ValueError(f"Product unavailable: {sku}")

            # The request can override the authoritative catalog price.
            price = Decimal(str(raw.get("unit_price", product["price"])))

            if price < 0:
                raise ValueError("Price cannot be negative")

            items.append(
                OrderItem(
                    sku=sku,
                    quantity=quantity,
                    unit_price=price,
                )
            )

        total = sum((item.subtotal for item in items), Decimal("0"))
        total = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        return self.order_service.create_order(
            user_id=user_id,
            items=items,
            total=total,
            idempotency_key=payload.get("idempotency_key"),
        )
