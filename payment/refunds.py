import logging
import razorpay

from decimal import Decimal

from django.conf import settings
from django.db import transaction

from orders.models import Order


logger = logging.getLogger(__name__)


def refund_late_payment(order_id, payment_id):
    """
    Refund a captured payment when its stock reservation
    has already been released.
    """

    with transaction.atomic():
        order = Order.objects.select_for_update().get(
            id=order_id
        )

        if (
            order.stock_reservation_status
            != Order.StockReservationStatus.RELEASED
        ):
            return False

        if order.paid:
            return False

        if (
            order.razorpay_payment_id
            and order.razorpay_payment_id != payment_id
        ):
            logger.error(
                'Payment ID mismatch for late refund on order %s',
                order.id
            )
            return False

        if (
            order.razorpay_refund_status
            in [
                Order.RefundStatus.PROCESSED,
                Order.RefundStatus.FAILED,
            ]
        ):
            return False

        amount = int(
            order.get_total_cost() * Decimal('100')
        )

        if amount <= 0:
            raise ValueError(
                f'Invalid refund amount for order {order.id}'
            )

        order.razorpay_payment_id = payment_id
        order.razorpay_refund_status = (
            Order.RefundStatus.PENDING
        )

        order.save(
            update_fields=[
                'razorpay_payment_id',
                'razorpay_refund_status',
                'updated',
            ]
        )

    client = razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )

    refund = client.payment.refund(
        payment_id,
        {
            'amount': amount,
            'receipt': f'late-stock-order-{order_id}',
        },
        headers={
            'X-Refund-Idempotency': (
                f'woody-late-order-{order_id}-refund'
            )
        }
    )

    if (
        refund.get('payment_id') != payment_id
        or refund.get('amount') != amount
        or refund.get('currency') != 'INR'
        or not refund.get('id')
    ):
        raise ValueError(
            f'Unexpected refund response for order {order_id}'
        )


    refund_status = refund.get('status')

    if refund_status == 'processed':
        status = Order.RefundStatus.PROCESSED
    elif refund_status == 'failed':
        status = Order.RefundStatus.FAILED
    else:
        status = Order.RefundStatus.PENDING

    with transaction.atomic():
        order = Order.objects.select_for_update().get(
            id=order_id
        )

        if (
            order.razorpay_refund_id
            and order.razorpay_refund_id != refund['id']
        ):
            raise ValueError(
                f'Refund ID mismatch for order {order_id}'
            )

        # A webhook may already have recorded the final result.
        if order.razorpay_refund_status in [
            Order.RefundStatus.PROCESSED,
            Order.RefundStatus.FAILED,
        ]:
            return refund

        order.razorpay_refund_id = refund['id']
        order.razorpay_refund_status = status

        order.save(
            update_fields=[
                'razorpay_refund_id',
                'razorpay_refund_status',
                'updated',
            ]
        )

    return refund
