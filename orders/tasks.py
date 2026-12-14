import logging
from datetime import timedelta
from decimal import Decimal

import razorpay
from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .inventory import release_stock_reservation
from .models import Order


logger = logging.getLogger(__name__)

def send_order_confirmation_email(order):
    """
    Send the order confirmation email after payment is confirmed.
    """
    items_lines = '\n'.join(
        f' - {item.product.name} x{item.quantity} = ₹{item.get_cost()}'
        for item in order.items.all()
    )

    subject = f'Order confirmed - Order no. {order.id}'

    message = (
        f'Dear {order.first_name} {order.last_name},\n\n'
        f'Your payment has been successfully received, '
        f'and your order is now confirmed.\n'
        f'Your order ID is {order.id}.\n\n'
        f'Items ordered:\n'
        f'{items_lines}\n\n'
        f'Total amount paid: ₹{order.get_total_cost()}\n'
        f'Payment status: Paid\n\n'
        f'Shipping address:\n'
        f'{order.address}\n'
        f'{order.city}, {order.postal_code}\n\n'
        f'Thank you for shopping with Woody!'
    )

    return send_mail(
        subject,
        message,
        None,
        [order.email]
    )

def _postpone_reservation_check(order_id):
    """
    Keep the reservation active when Razorpay reports an
    unresolved payment attempt. Check it again after five minutes.
    """
    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(id=order_id)
        except Order.DoesNotExist:
            return

        now = timezone.now()

        if (
            not order.paid
            and order.stock_reservation_status
            == Order.StockReservationStatus.RESERVED
            and order.stock_reservation_expires_at
            and order.stock_reservation_expires_at <= now
        ):
            order.stock_reservation_expires_at = (
                now + timedelta(minutes=5)
            )
            order.save(
                update_fields=[
                    'stock_reservation_expires_at',
                    'updated',
                ]
            )


def _record_captured_payment(order_id, payment_id):
    """
    Record a verified captured payment or refund it if the
    stock reservation has already been released.
    """
    from payment.tasks import (
        payment_confirmed,
        refund_late_payment_task,
    )

    just_marked_paid = False

    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(id=order_id)
        except Order.DoesNotExist:
            return 'order_missing'

        if (
            order.razorpay_payment_id
            and order.razorpay_payment_id != payment_id
        ):
            logger.error(
                'Payment ID mismatch during reconciliation for order %s',
                order.id,
            )
            return 'payment_id_mismatch'

        if (
            order.stock_reservation_status
            == Order.StockReservationStatus.RELEASED
        ):
            if order.paid:
                logger.error(
                    'Order %s is paid but its reservation is released',
                    order.id,
                )
                return 'inconsistent_order'

            transaction.on_commit(
                lambda order_id=order.id, payment_id=payment_id:
                refund_late_payment_task.delay(order_id, payment_id)
            )
            return 'refund_queued'

        update_fields = []

        if not order.paid:
            order.paid = True
            just_marked_paid = True
            update_fields.append('paid')

        if not order.razorpay_payment_id:
            order.razorpay_payment_id = payment_id
            update_fields.append('razorpay_payment_id')

        if (
            order.stock_reservation_status
            == Order.StockReservationStatus.RESERVED
        ):
            order.stock_reservation_status = (
                Order.StockReservationStatus.COMMITTED
            )
            update_fields.append('stock_reservation_status')

        if update_fields:
            order.save(update_fields=update_fields)

        if just_marked_paid:
            transaction.on_commit(
                lambda order_id=order.id:
                payment_confirmed.delay(order_id)
            )

    return 'payment_recorded'


def _reconcile_expired_order(order_id, client):
    """
    Check Razorpay before releasing an expired stock reservation.
    """
    try:
        order = Order.objects.get(id=order_id)
    except Order.DoesNotExist:
        return 'order_missing'

    if (
        order.paid
        or order.stock_reservation_status
        != Order.StockReservationStatus.RESERVED
        or not order.stock_reservation_expires_at
        or order.stock_reservation_expires_at > timezone.now()
    ):
        return 'skipped'

    # No Razorpay order was created, so no payment can be pending.
    if not order.razorpay_order_id:
        released = release_stock_reservation(
            order.id,
            expected_razorpay_order_id=None,
        )
        return 'released' if released else 'skipped'

    # Fetch the current Razorpay order and its payment attempts.
    razorpay_order = client.order.fetch(order.razorpay_order_id)
    payment_collection = client.order.payments(order.razorpay_order_id)

    expected_amount = int(
        order.get_total_cost() * Decimal('100')
    )

    # Verify that the fetched Razorpay order belongs to this order.
    if (
        razorpay_order.get('id') != order.razorpay_order_id
        or razorpay_order.get('receipt') != f'order_{order.id}'
        or razorpay_order.get('amount') != expected_amount
        or razorpay_order.get('currency') != 'INR'
    ):
        logger.error(
            'Razorpay order verification failed for local order %s',
            order.id,
        )
        _postpone_reservation_check(order.id)
        return 'unverified'

    payments = payment_collection.get('items')
    reported_count = payment_collection.get('count')

    # Do not release stock when the payment response is incomplete.
    if (
        not isinstance(payments, list)
        or not isinstance(reported_count, int)
        or reported_count != len(payments)
        or any(
            payment.get('order_id') != order.razorpay_order_id
            for payment in payments
        )
    ):
        logger.error(
            'Incomplete or inconsistent payment list for order %s',
            order.id,
        )
        _postpone_reservation_check(order.id)
        return 'unverified'

    # Check whether a payment was successfully captured.
    captured_payments = [
        payment
        for payment in payments
        if payment.get('status') == 'captured'
    ]

    if captured_payments:
        if len(captured_payments) != 1:
            logger.error(
                'Multiple captured payments found for order %s',
                order.id,
            )
            _postpone_reservation_check(order.id)
            return 'manual_review'

        payment = captured_payments[0]

        if (
            payment.get('captured') is not True
            or payment.get('amount') != expected_amount
            or payment.get('currency') != 'INR'
            or razorpay_order.get('status') != 'paid'
            or razorpay_order.get('amount_paid') != expected_amount
        ):
            logger.error(
                'Captured payment verification failed for order %s',
                order.id,
            )
            _postpone_reservation_check(order.id)
            return 'unverified'

        return _record_captured_payment(
            order.id,
            payment['id'],
        )

    attempts = razorpay_order.get('attempts')

    # No payment was ever attempted.
    no_attempts = (
        razorpay_order.get('status') == 'created'
        and attempts == 0
        and not payments
    )

    # Every recorded attempt has reached a terminal unsuccessful
    # or refunded state. Ensure that the payment list is complete.
    all_attempts_terminal = (
        razorpay_order.get('status') in ('attempted', 'paid')
        and isinstance(attempts, int)
        and attempts > 0
        and len(payments) == attempts
        and all(
            payment.get('status') in ('failed', 'refunded')
            for payment in payments
        )
    )

    if no_attempts or all_attempts_terminal:
        released = release_stock_reservation(
            order.id,
            expected_razorpay_order_id=order.razorpay_order_id,
        )
        return 'released' if released else 'skipped'

    # An authorized, created, or otherwise unresolved attempt
    # must not cause stock to be released.
    _postpone_reservation_check(order.id)
    return 'payment_pending'


@shared_task
def reconcile_expired_stock_reservations():
    """
    Periodically reconcile expired stock reservations with Razorpay.
    """
    order_ids = list(
        Order.objects.filter(
            paid=False,
            stock_reservation_status=(
                Order.StockReservationStatus.RESERVED
            ),
            stock_reservation_expires_at__lte=timezone.now(),
        )
        .order_by('stock_reservation_expires_at')
        .values_list('id', flat=True)[:100]
    )

    if not order_ids:
        return {'checked': 0, 'errors': 0}

    client = razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )

    errors = 0

    for order_id in order_ids:
        try:
            result = _reconcile_expired_order(order_id, client)
            logger.info(
                'Reservation reconciliation for order %s: %s',
                order_id,
                result,
            )
        except Exception:
            # API errors must never cause stock to be released.
            errors += 1
            logger.exception(
                'Reservation reconciliation failed for order %s',
                order_id,
            )

    return {
        'checked': len(order_ids),
        'errors': errors,
    }