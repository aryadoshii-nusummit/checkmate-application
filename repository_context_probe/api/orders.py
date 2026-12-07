from repository_context_probe.services.order_service import OrderService


def create_order(unit_price, quantity):
    service = OrderService()
    return service.calculate_total(unit_price, quantity)
