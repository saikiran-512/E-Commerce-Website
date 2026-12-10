import logging
import razorpay
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from orders.models import Order
from shop.models import Product
from shop.recommender import Recommender
from .tasks import payment_confirmed


logger = logging.getLogger(__name__)

def payment_process(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)

    if order.paid:
        return redirect('payment:completed')

    if request.method == 'POST':
        amount = int(order.get_total_cost() * Decimal('100'))  # Convert to paise

        if amount <= 0:
            return redirect('payment:canceled')

        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET
            )
        )

        data = {
            'amount': amount,
            'currency': 'INR',
            'receipt': f'order_{order.id}',
        }

        try:
            razorpay_order = client.order.create(data=data)
        except razorpay.errors.BadRequestError:
            logger.exception('Razorpay rejected order creation for order %s',order.id)
            return redirect('payment:canceled')
        except Exception:
            logger.exception('Razorpay order creation failed for order %s', order.id)
            return redirect('payment:canceled')

        order.razorpay_order_id = razorpay_order['id']
        order.save(update_fields=['razorpay_order_id'])

        context = {
            'order': order,
            'razorpay_order_id': razorpay_order['id'],
            'razorpay_key_id': settings.RAZORPAY_KEY_ID,
            'amount': amount,
        }

        return render(request, 'payment/process.html', context)

    return render(request, 'payment/process.html', {'order': order})

def verify_payment(request):
    if request.method == 'POST':
        order_id = request.session.get('order_id')
        order = get_object_or_404(Order, id=order_id)

        razorpay_order_id = request.POST.get('razorpay_order_id')
        razorpay_payment_id = request.POST.get('razorpay_payment_id')
        razorpay_signature = request.POST.get('razorpay_signature')

        # Verify against the order ID stored in PostgreSQL
        expected_order_id = order.razorpay_order_id

        # Check that all payment details are present
        if not all([
            razorpay_order_id,
            razorpay_payment_id,
            razorpay_signature,
            expected_order_id
        ]):
            return redirect('payment:canceled')

        # Ensure the returned order ID matches our server-side order ID
        if razorpay_order_id != expected_order_id:
            return redirect('payment:canceled')

        client = razorpay.Client(
            auth=(
                settings.RAZORPAY_KEY_ID,
                settings.RAZORPAY_KEY_SECRET
            )
        )

        try:
            client.utility.verify_payment_signature({
                'razorpay_order_id': razorpay_order_id,
                'razorpay_payment_id': razorpay_payment_id,
                'razorpay_signature': razorpay_signature
            })
        except razorpay.errors.SignatureVerificationError:
            return redirect('payment:canceled')

        # Fetch the payment details from Razorpay
        payment = client.payment.fetch(razorpay_payment_id)

        expected_amount = int(
            order.get_total_cost() * Decimal('100')
        )

        # Validate the payment details
        if (
            payment['order_id'] != expected_order_id
            or payment['amount'] != expected_amount
            or payment['currency'] != 'INR'
            or payment['status'] != 'captured'
        ):
            return redirect('payment:canceled')

        just_marked_paid = False

        # Update payment details safely
        with transaction.atomic():
            order = Order.objects.select_for_update().get(id=order_id)

            if not order.paid:
                order.paid = True
                order.razorpay_payment_id = razorpay_payment_id
                order.save(
                    update_fields=['paid', 'razorpay_payment_id']
                )
                just_marked_paid = True

                # Send confirmation email after the transaction commits
                transaction.on_commit(
                    lambda: payment_confirmed.delay(order.id)
                )

            elif not order.razorpay_payment_id:
                # Store the ID if the webhook marked the order paid first
                order.razorpay_payment_id = razorpay_payment_id
                order.save(update_fields=['razorpay_payment_id'])

            elif order.razorpay_payment_id != razorpay_payment_id:
                return redirect('payment:canceled')

        if just_marked_paid:
            try:
                product_ids = order.items.values_list('product_id', flat=True)
                products = Product.objects.filter(id__in=product_ids)
                Recommender().products_bought(products)
            except Exception:
                import logging
                logging.getLogger(__name__).exception(
                    'Fail to record recommendation purchase for order %s',
                    order.id,
                )

        return redirect('payment:completed')

    return redirect('payment:canceled')

def payment_completed(request):
    order_id = request.session.get('order_id')
    order = get_object_or_404(Order, id=order_id)
    if not order.paid:
        return redirect('payment:canceled')
    return render(request, 'payment/completed.html', {'order': order})

def payment_canceled(request):
    return render(request, 'payment/canceled.html')