from models import PaymentDeclined, PaymentOutcomeUnknown


class PaymentService:
    def __init__(self, payment_gateway, max_attempts: int = 2):
        self.payment_gateway = payment_gateway
        self.max_attempts = max_attempts

    def charge(self, user_id: str, amount, order_id: str):
        for attempt in range(1, self.max_attempts + 1):
            # Each retry receives a different idempotency key.
            idempotency_key = f"{order_id}-attempt-{attempt}"

            try:
                result = self.payment_gateway.charge(
                    user_id=user_id,
                    amount=str(amount),
                    idempotency_key=idempotency_key,
                )

                if result.get("status") == "declined":
                    raise PaymentDeclined("Payment was declined")

                if result.get("status") != "succeeded":
                    raise PaymentOutcomeUnknown(
                        "Payment gateway returned an unknown result"
                    )

                return result

            except TimeoutError:
                if attempt == self.max_attempts:
                    raise PaymentOutcomeUnknown(
                        "Unable to determine final payment outcome"
                    )

        raise PaymentOutcomeUnknown("Payment attempts exhausted")

    def refund(self, order_id: str, amount):
        return self.payment_gateway.refund(
            order_id=order_id,
            amount=str(amount),
        )
