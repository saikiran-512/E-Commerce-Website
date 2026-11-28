from celery import shared_task
from django.core.mail import send_mail
from .models import Order


@shared_task
def order_created(order_id):
    """
    Task to send an e-mail notification when an order is
    successfully created.
    """
    order = Order.objects.prefetch_related('items__product').get(id=order_id)
    subject = f'Order no. {order.id}'
    items_lines = '\n'.join(
        f' - {item.product.name} x{item.quantity} = ₹{item.get_cost()}'
        for item in order.items.all()
    )
    message = (
        f'Dear {order.first_name} {order.last_name},\n\n'
        f'You have successfully placed an order.\n'
        f'Your order ID is {order.id}.\n\n'
        f'Items ordered:\n'
        f'{items_lines}\n\n'
        f'Total amount: ₹{order.get_total_cost()}\n\n'
        f'Shipping address:\n'
        f'{order.address}\n'
        f'{order.city}, {order.postal_code}\n\n'
        f'Thank you for shopping with us!'
    )
    mail_sent = send_mail(
        subject,
        message,
        None,
        [order.email]
    )
    return mail_sent
