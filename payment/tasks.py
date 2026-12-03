from celery import shared_task
from django.core.mail import send_mail
from orders.models import Order

@shared_task
def payment_confirmed(order_id):
    order = Order.objects.prefetch_related('items__product').get(id=order_id)
    subject = f'Payment received for Order no. {order.id}'
    items_lines = '\n'.join(
        f' - {item.product.name} x{item.quantity} = ₹{item.get_cost()}'
        for item in order.items.all()
    )
    message = (
        f'Dear {order.first_name} {order.last_name},\n\n'
        f'We have received your payment and your order is confirmed.\n'
        f'Your order ID is {order.id}.\n\n'
        f'Items ordered: \n{items_lines}\n\n'
        f'Total amount paid: ₹{order.get_total_cost()}\n\n'
        f'Shipping address:\n{order.address}\n{order.city}, {order.postal_code}\n\n'
        f'Thank you for shopping with us!'
    )
    return send_mail(
        subject,
        message,
        None, # Use default from email
        [order.email]
    )