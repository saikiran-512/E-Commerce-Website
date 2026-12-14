from django.db import transaction
from django.utils import timezone

from .models import Order
from shop.models import Product


def release_stock_reservation(order_id, expected_razorpay_order_id):
    """
    Release an unpaid stock reservation and restore product quantities.
    """

    with transaction.atomic():
        try:
            order = Order.objects.select_for_update().get(
                id=order_id
            )
        except Order.DoesNotExist:
            return False

        # Prevent duplicate releases and releasing paid orders.
        if (
            order.paid
            or order.stock_reservation_status
            != Order.StockReservationStatus.RESERVED
            or order.stock_reservation_expires_at is None
            or order.stock_reservation_expires_at > timezone.now()
            or order.razorpay_order_id != expected_razorpay_order_id
        ):
            return False

        order_items = list(
            order.items.all().order_by('product_id')
        )

        product_ids = {
            item.product_id for item in order_items
        }

        locked_products = {
            product.id: product
            for product in Product.objects.select_for_update()
            .filter(id__in=product_ids)
            .order_by('id')
        }

        # Do not partially restore stock if a product is missing.
        if len(locked_products) != len(product_ids):
            raise ValueError(
                f'Products missing for order {order.id}. '
                'Stock reservation was not released.'
            )

        # Restore the reserved quantities.
        for item in order_items:
            product = locked_products[item.product_id]
            product.stock += item.quantity

        for product in locked_products.values():
            product.save(update_fields=['stock'])

        # Mark the reservation as released.
        order.stock_reservation_status = (
            Order.StockReservationStatus.RELEASED
        )
        order.save(
            update_fields=[
                'stock_reservation_status',
                'updated',
            ]
        )

        return True