import logging
from celery import shared_task
from django.core.mail import send_mail
from orders.models import Order
from orders.tasks import send_order_confirmation_email
from shop.recommender import Recommender
from .refunds import refund_late_payment as perform_late_payment_refund


logger = logging.getLogger(__name__)

@shared_task
def payment_confirmed(order_id):
    """
    Send the payment confirmation email first,
    followed by the order confirmation email.
    """
    order = Order.objects.prefetch_related(
        'items__product'
    ).get(id=order_id)

        # Record purchased products for recommendations.
    try:
        products = [
            item.product for item in order.items.all()
        ]
        Recommender().products_bought(products)
    except Exception:
        logger.exception(
            'Failed to record recommendation purchase for order %s',
            order.id,
        )

    items_lines = '\n'.join(
        f' - {item.product.name} x{item.quantity} = ₹{item.get_cost()}'
        for item in order.items.all()
    )

    payment_subject = f'Payment received for Order no. {order.id}'

    payment_message = (
        f'Dear {order.first_name} {order.last_name},\n\n'
        f'We have successfully received your payment.\n'
        f'Your payment for Order ID {order.id} has been confirmed.\n\n'
        f'Items ordered:\n'
        f'{items_lines}\n\n'
        f'Total amount paid: ₹{order.get_total_cost()}\n'
        f'Payment ID: {order.razorpay_payment_id}\n\n'
        f'This email confirms your payment transaction.\n'
        f'Your order confirmation will follow in a separate email.\n\n'
        f'Thank you for shopping with Woody!'
    )

    # First: send the payment confirmation email.
    payment_mail_sent = send_mail(
        payment_subject,
        payment_message,
        None,
        [order.email]
    )

    # Stop if the payment email was not accepted by the email backend.
    if payment_mail_sent != 1:
        return {
            'payment_confirmation_sent': False,
            'order_confirmation_sent': False,
        }

    # Second: send the order confirmation email.
    order_mail_sent = send_order_confirmation_email(order)

    return {
        'payment_confirmation_sent': True,
        'order_confirmation_sent': order_mail_sent == 1,
    }

@shared_task(bind=True, max_retries=5, default_retry_delay=60)
def refund_late_payment_task(self, order_id, payment_id):
    """
    Process a refund for a payment received after stock was released.
    """

    try:
        return perform_late_payment_refund(
            order_id,
            payment_id
        )

    except Exception as exc:
        logger.exception(
            'Late payment refund failed for order %s',
            order_id
        )

        raise self.retry(
            exc=exc,
            countdown=60
        )