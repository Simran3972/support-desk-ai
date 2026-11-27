"""Simulated payment/refund service. No real money moves here."""
import uuid

from ..config import settings


class PaymentError(Exception):
    pass


def simulate_payout(amount: float, order_id: int) -> str:
    if settings.simulate_payment_failure:  # test switch; refused in production by config validation
        raise PaymentError("simulated payment gateway failure")
    return "SIM-" + uuid.uuid4().hex[:12].upper()
