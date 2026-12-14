from cart.cart import Cart
from shop.models import Product
from datetime import timedelta
from django.utils import timezone
from django.shortcuts import redirect, render
from django.db import transaction
from django.contrib import messages as django_messages
from .forms import OrderCreateForm
from .models import Order, OrderItem

def order_create(request):
    cart = Cart(request)

    if not cart:
        return redirect('cart:cart_detail')

    if request.method == 'POST':
        form = OrderCreateForm(request.POST)

        if form.is_valid():
            cart_items = list(cart)
            product_ids = [
                item['product'].id for item in cart_items
            ]

            with transaction.atomic():
                locked_products = {
                    product.id: product
                    for product in Product.objects.select_for_update().filter(
                        id__in=product_ids
                    ).order_by('id')
                }

                # Validate stock for every cart item first.
                for item in cart_items:
                    product = locked_products.get(item['product'].id)

                    if (
                        product is None
                        or not product.available
                        or item['quantity'] > product.stock
                    ):
                        if (
                            product is None
                            or not product.available
                            or product.stock == 0
                        ):
                            warning = (
                                f'{item["product"].name} is currently '
                                f'out of stock.'
                            )
                        else:
                            warning = (
                                f'Only {product.stock} item(s) of '
                                f'{product.name} are currently available. '
                                f'Please adjust your cart.'
                            )

                        django_messages.warning(
                            request,
                            warning,
                            extra_tags=f'stock-{item["product"].id}'
                        )
                        return redirect('cart:cart_detail')

                # Create one order after all stock checks pass.
                order = form.save(commit=False)

                if cart.coupon:
                    order.coupon = cart.coupon
                    order.discount = cart.coupon.discount

                order.stock_reservation_status = (
                    Order.StockReservationStatus.RESERVED
                )
                order.stock_reservation_expires_at = (
                    timezone.now() + timedelta(minutes=15)
                )

                order.save()

                # Create order items and reserve their stock.
                for item in cart_items:
                    product = locked_products[item['product'].id]

                    OrderItem.objects.create(
                        order=order,
                        product=product,
                        price=item['price'],
                        quantity=item['quantity']
                    )

                    product.stock -= item['quantity']
                    product.save(update_fields=['stock'])

            cart.clear()
            request.session['order_id'] = order.id

            return redirect('payment:process')

    else:
        form = OrderCreateForm()

    return render(
        request,
        'orders/order/create.html',
        {'cart': cart, 'form': form}
    )