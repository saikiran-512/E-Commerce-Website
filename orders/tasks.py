from django.core.mail import send_mail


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