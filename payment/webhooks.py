import hashlib
import hmac
import json
import logging

from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from orders.models import Order
from .tasks import payment_confirmed, refund_late_payment_task


logger = logging.getLogger(__name__)

def _handle_refund_webhook(event, event_type):
    try:
        payload = event['payload']
        refund = payload['refund']['entity']
        payment = payload['payment']['entity']

        refund_id = refund['id']
        refund_payment_id = refund['payment_id']
        payment_id = payment['id']
        payment_order_id = payment['order_id']

    except (KeyError, TypeError):
        return HttpResponse(status=400)

    if (
        not isinstance(refund_id, str)
        or not refund_id
        or not isinstance(payment_id, str)
        or not payment_id
        or refund_payment_id != payment_id
    ):
        return HttpResponse(status=400)

    if event_type == 'refund.processed':
        new_status = Order.RefundStatus.PROCESSED

    elif event_type == 'refund.failed':
        new_status = Order.RefundStatus.FAILED

    else:
        refund_status = refund.get('status')

        if refund_status == 'processed':
            new_status = Order.RefundStatus.PROCESSED
        elif refund_status == 'failed':
            new_status = Order.RefundStatus.FAILED
        elif refund_status in ('pending', None):
            new_status = Order.RefundStatus.PENDING
        else:
            return HttpResponse(status=400)

    try:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(
                razorpay_payment_id=payment_id
            )

            expected_amount = int(
                order.get_total_cost() * Decimal('100')
            )

            # Validate that this refund belongs to our late-payment flow.
            if (
                order.stock_reservation_status
                != Order.StockReservationStatus.RELEASED
                or order.paid
                or order.razorpay_order_id != payment_order_id
                or order.razorpay_refund_status not in [
                    Order.RefundStatus.PENDING,
                    Order.RefundStatus.PROCESSED,
                    Order.RefundStatus.FAILED,
                ]
                or payment.get('status') not in ('captured', 'refunded')
                or payment.get('captured') is not True
                or payment.get('amount') != expected_amount
                or payment.get('currency') != 'INR'
                or refund.get('amount') != expected_amount
                or refund.get('currency') != 'INR'
            ):
                logger.warning(
                    'Ignoring unmatched refund webhook for payment %s',
                    payment_id,
                )
                return HttpResponse(status=200)

            # Do not associate a different refund with this order.
            if (
                order.razorpay_refund_id
                and order.razorpay_refund_id != refund_id
            ):
                logger.error(
                    'Refund ID mismatch for order %s',
                    order.id,
                )
                return HttpResponse(status=200)

            # Final statuses must never be overwritten by older events.
            if order.razorpay_refund_status in [
                Order.RefundStatus.PROCESSED,
                Order.RefundStatus.FAILED,
            ]:
                return HttpResponse(status=200)

            order.razorpay_refund_id = refund_id
            order.razorpay_refund_status = new_status

            order.save(
                update_fields=[
                    'razorpay_refund_id',
                    'razorpay_refund_status',
                    'updated',
                ]
            )

    except Order.DoesNotExist:
        # This refund does not belong to an order in Woody.
        return HttpResponse(status=200)

    return HttpResponse(status=200)

@csrf_exempt
def razorpay_webhook(request):
    if request.method != 'POST':
        return HttpResponse(status=405)

    # Get the webhook secret
    webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET

    if not webhook_secret:
        return HttpResponse(status=500)

    # Get the signature sent by Razorpay
    signature = request.headers.get('X-Razorpay-Signature', '')

    if not signature:
        return HttpResponse(status=400)

    # Verify the signature using the original request body
    expected_signature = hmac.new(
        webhook_secret.encode('utf-8'),
        request.body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, signature):
        return HttpResponse(status=400)

    # Parse the payload only after signature verification
    try:
        event = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return HttpResponse(status=400)

    event_type = event.get('event')

    if event_type in {
        'refund.created',
        'refund.processed',
        'refund.failed',
    }:
        return _handle_refund_webhook(event, event_type)

    # Continue processing successful payments as before.
    if event_type != 'order.paid':
        return HttpResponse(status=200)

    try:
        payload = event['payload']
        payment = payload['payment']['entity']
        razorpay_order = payload['order']['entity']
        receipt = razorpay_order['receipt']
        razorpay_order_id = razorpay_order['id']
        razorpay_payment_id = payment['id']

        if not isinstance(razorpay_payment_id, str) or not razorpay_payment_id:
            return HttpResponse(status=400)

    except (KeyError, TypeError):
        return HttpResponse(status=400)

    # Identify the Django order using its Razorpay receipt
    if not isinstance(receipt, str) or not receipt.startswith('order_'):
        return HttpResponse(status=400)

    local_order_id = receipt.removeprefix('order_')

    if not local_order_id.isdigit():
        return HttpResponse(status=400)

    try:
        send_confirmation = False
        refund_required = False

        with transaction.atomic():
            order = Order.objects.select_for_update().get(
                id=int(local_order_id)
            )

            expected_amount = int(
                order.get_total_cost() * Decimal('100')
            )

            # Validate the payment and Razorpay order.
            if (
                order.razorpay_order_id != razorpay_order_id
                or razorpay_order.get('status') != 'paid'
                or payment.get('status') != 'captured'
                or payment.get('captured') is not True
                or payment.get('order_id') != razorpay_order_id
                or razorpay_order.get('amount') != expected_amount
                or razorpay_order.get('amount_paid') != expected_amount
                or payment.get('amount') != expected_amount
                or razorpay_order.get('currency') != 'INR'
                or payment.get('currency') != 'INR'
                or receipt != f'order_{order.id}'
            ):
                logger.warning(
                    'Webhook 400 for local order %s: rzp_order_match=%s, '
                    'order_status=%s, payment_status=%s, amount_match=%s',
                    order.id,
                    order.razorpay_order_id == razorpay_order_id,
                    razorpay_order.get('status'),
                    payment.get('status'),
                    payment.get('amount') == expected_amount,
                )
                return HttpResponse(status=400)

            # Payment arrived after its stock reservation was released.
            if (
                not order.paid
                and order.stock_reservation_status
                == Order.StockReservationStatus.RELEASED
            ):
                if (
                    order.razorpay_payment_id
                    and order.razorpay_payment_id != razorpay_payment_id
                ):
                    logger.warning(
                        'Webhook 400 for order %s: different payment ID',
                        order.id,
                    )
                    return HttpResponse(status=400)

                transaction.on_commit(
                    lambda order_id=order.id, payment_id=razorpay_payment_id:
                    refund_late_payment_task.delay(order_id, payment_id)
                )

                refund_required = True

            elif not order.paid:
                order.paid = True
                order.razorpay_payment_id = razorpay_payment_id
                send_confirmation = True

            elif not order.razorpay_payment_id:
                order.razorpay_payment_id = razorpay_payment_id

            elif order.razorpay_payment_id != razorpay_payment_id:
                logger.warning(
                    'Webhook 400 for local order %s: different payment ID',
                    order.id,
                )
                return HttpResponse(status=400)

            # Commit only reservations that have not been released.
            if not refund_required:
                if (
                    order.stock_reservation_status
                    == Order.StockReservationStatus.RESERVED
                ):
                    order.stock_reservation_status = (
                        Order.StockReservationStatus.COMMITTED
                    )

                order.save(
                    update_fields=[
                        'paid',
                        'razorpay_payment_id',
                        'stock_reservation_status',
                    ]
                )
    except Order.DoesNotExist:
        return HttpResponse(status=404)

    if send_confirmation:
        payment_confirmed.delay(order.id)

    return HttpResponse(status=200)