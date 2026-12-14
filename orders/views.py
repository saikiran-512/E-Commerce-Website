from cart.cart import Cart
from django.shortcuts import redirect, render
from django.db import transaction
from django.contrib import messages as django_messages
from shop.models import Product
from .forms import OrderCreateForm
from .models import OrderItem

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

                order = form.save(commit=False)

                if cart.coupon:
                    order.coupon = cart.coupon
                    order.discount = cart.coupon.discount

                order.save()

                for item in cart_items:
                    OrderItem.objects.create(
                        order=order,
                        product=locked_products[item['product'].id],
                        price=item['price'],
                        quantity=item['quantity']
                    )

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