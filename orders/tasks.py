from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.conf import settings
from .models import Order

@shared_task
def order_created(order_id):
    """
    Task to send an e-mail notification when an order is successfully created.
    """
    order = Order.objects.prefetch_related(
        'items__product'
    ).get(id=order_id)

    # Prepare email subject and plain-text message
    subject = f'Order Confirmation - Order #{order.id}'

    message = (
        f'Dear {order.first_name}, \n\n'
        f'Thank you for your order!\n'
        f'Your order ID is {order.id}.\n'
        f'Total amount: {order.get_total_cost()}\n\n'
        f'Thank you for shopping with us!'
    )

    # Render the HTML email template
    html_message = render_to_string(
        'orders/email/order_created.html',
        {
            'order': order,
            'site_url': settings.SITE_URL.rstrip('/'),
        }
    )

    # Create email with both plain-text and HTML versions
    email = EmailMultiAlternatives(
        subject=subject,
        body=message,
        from_email=None,
        to=[order.email],
    )

    email.attach_alternative(html_message, 'text/html')

    return email.send()