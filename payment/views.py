import logging
import razorpay
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from orders.models import Order
from .tasks import payment_confirmed, refund_late_payment_task


logger = logging.getLogger(__name__)


def payment_process(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)

    if order.paid:
        return redirect('payment:completed')

    if request.method == 'POST':
        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET,
            )
        )

        try:
            with transaction.atomic():
                order = Order.objects.select_for_update().get(
                    id=order_id
                )

                if order.paid:
                    return redirect('payment:completed')

                # A released or expired reservation cannot enter checkout.
                if (
                    order.stock_reservation_status
                    != Order.StockReservationStatus.RESERVED
                    or not order.stock_reservation_expires_at
                    or order.stock_reservation_expires_at <= timezone.now()
                ):
                    return redirect('payment:canceled')

                amount = int(
                    order.get_total_cost() * Decimal('100')
                )

                if amount <= 0:
                    return redirect('payment:canceled')

                # Reuse an existing Razorpay order when available.
                if order.razorpay_order_id:
                    razorpay_order_id = order.razorpay_order_id

                else:
                    data = {
                        'amount': amount,
                        'currency': 'INR',
                        'receipt': f'order_{order.id}',
                    }

                    razorpay_order = client.order.create(data=data)

                    # Verify the response before saving its ID.
                    if (
                        not razorpay_order.get('id')
                        or razorpay_order.get('amount') != amount
                        or razorpay_order.get('currency') != 'INR'
                        or razorpay_order.get('receipt') != f'order_{order.id}'
                    ):
                        raise ValueError(
                            'Invalid Razorpay order creation response.'
                        )

                    # Do not proceed if the reservation expired
                    # while the Razorpay API request was running.
                    if (
                        order.stock_reservation_expires_at
                        <= timezone.now()
                    ):
                        return redirect('payment:canceled')

                    razorpay_order_id = razorpay_order['id']
                    order.razorpay_order_id = razorpay_order_id
                    order.save(update_fields=['razorpay_order_id'])

            context = {
                'order': order,
                'razorpay_order_id': razorpay_order_id,
                'razorpay_key_id': settings.RAZORPAY_KEY_ID,
                'amount': amount,
            }

            return render(request, 'payment/process.html', context)

        except razorpay.errors.BadRequestError:
            logger.exception(
                'Razorpay rejected order creation for order %s',
                order_id,
            )
            return redirect('payment:canceled')

        except Exception:
            logger.exception(
                'Razorpay order creation failed for order %s',
                order_id,
            )
            return redirect('payment:canceled')

    # Do not display checkout for an expired or released reservation.
    if (
        order.stock_reservation_status
        != Order.StockReservationStatus.RESERVED
        or not order.stock_reservation_expires_at
        or order.stock_reservation_expires_at <= timezone.now()
    ):
        return redirect('payment:canceled')

    return render(
        request,
        'payment/process.html',
        {'order': order},
    )



def verify_payment(request):
    if request.method != 'POST':
        return redirect('payment:canceled')

    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)

    razorpay_order_id = request.POST.get('razorpay_order_id')
    razorpay_payment_id = request.POST.get('razorpay_payment_id')
    razorpay_signature = request.POST.get('razorpay_signature')

    expected_order_id = order.razorpay_order_id

    if not all([
        razorpay_order_id,
        razorpay_payment_id,
        razorpay_signature,
        expected_order_id,
    ]):
        return redirect('payment:canceled')

    if razorpay_order_id != expected_order_id:
        return redirect('payment:canceled')

    client = razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )

    try:
        client.utility.verify_payment_signature({
            'razorpay_order_id': razorpay_order_id,
            'razorpay_payment_id': razorpay_payment_id,
            'razorpay_signature': razorpay_signature,
        })
    except razorpay.errors.SignatureVerificationError:
        return redirect('payment:canceled')

    payment = client.payment.fetch(razorpay_payment_id)

    expected_amount = int(
        order.get_total_cost() * Decimal('100')
    )

    payment_status = payment.get('status')

    if (
        payment.get('order_id') != expected_order_id
        or payment.get('amount') != expected_amount
        or payment.get('currency') != 'INR'
        or payment.get('captured') is not True
        or payment_status not in ('captured', 'refunded')
    ):
        return redirect('payment:canceled')

    refund_required = False

    with transaction.atomic():
        order = Order.objects.select_for_update().get(id=order_id)

        if order.razorpay_order_id != razorpay_order_id:
            return redirect('payment:canceled')

        # Payment arrived after the stock reservation was released.
        if (
            not order.paid
            and order.stock_reservation_status
            == Order.StockReservationStatus.RELEASED
        ):
            if (
                order.razorpay_payment_id
                and order.razorpay_payment_id != razorpay_payment_id
            ):
                return redirect('payment:canceled')

            if not order.razorpay_payment_id:
                order.razorpay_payment_id = razorpay_payment_id
                order.save(update_fields=['razorpay_payment_id'])

            # Only request a refund when Razorpay still reports
            # the payment as captured and no refund is recorded.
            if (
                payment_status == 'captured'
                and order.razorpay_refund_status
                == Order.RefundStatus.NOT_REQUIRED
            ):
                transaction.on_commit(
                    lambda order_id=order.id, payment_id=razorpay_payment_id:
                    refund_late_payment_task.delay(order_id, payment_id)
                )

            # A fully refunded payment must not be refunded again.
            refund_required = True

        # Never mark an already-refunded payment as a new paid order.
        elif payment_status == 'refunded':
            return redirect('payment:canceled')

        elif not order.paid:
            order.paid = True
            order.razorpay_payment_id = razorpay_payment_id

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

            transaction.on_commit(
                lambda: payment_confirmed.delay(order.id)
            )

        elif not order.razorpay_payment_id:
            order.razorpay_payment_id = razorpay_payment_id
            order.save(update_fields=['razorpay_payment_id'])

        elif order.razorpay_payment_id != razorpay_payment_id:
            return redirect('payment:canceled')

    if refund_required:
        return redirect('payment:refund_pending')

    return redirect('payment:completed')


def payment_completed(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)
    if not order.paid:
        return redirect('payment:canceled')
    return render(request, 'payment/completed.html', {'order': order})

def payment_canceled(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)

    if order.paid:
        return redirect('payment:completed')

    can_retry_payment = (
        not order.paid
        and order.stock_reservation_status
        == Order.StockReservationStatus.RESERVED
        and order.stock_reservation_expires_at
        and order.stock_reservation_expires_at > timezone.now()
    )

    return render(
        request,
        'payment/canceled.html',
        {
            'order': order,
            'can_retry_payment': can_retry_payment,
        }
    )

def payment_refund_pending(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)

    if order.paid:
        return redirect('payment:completed')

    if (
        order.stock_reservation_status
        != Order.StockReservationStatus.RELEASED
    ):
        return redirect('payment:canceled')

    return render(
        request,
        'payment/refund_pending.html',
        {'order': order}
    )