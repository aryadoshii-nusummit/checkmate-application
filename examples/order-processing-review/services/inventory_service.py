class InventoryService:
    def __init__(self, inventory_repository):
        self.inventory_repository = inventory_repository

    def reserve_stock(self, sku: str, quantity: int):
        if quantity <= 0:
            raise ValueError("Reservation quantity must be positive")

        available = self.inventory_repository.get_available_quantity(sku)

        if available is None:
            raise ValueError(f"Unknown inventory item: {sku}")

        if available < quantity:
            raise ValueError(f"Insufficient stock for {sku}")

        # The read and write are separate; concurrent requests can race.
        self.inventory_repository.update_available_quantity(
            sku,
            available - quantity,
        )

        return True

    def release_stock(self, sku: str, quantity: int):
        available = self.inventory_repository.get_available_quantity(sku)

        if available is None:
            raise ValueError(f"Unknown inventory item: {sku}")

        self.inventory_repository.update_available_quantity(
            sku,
            available + quantity,
        )

        return True
