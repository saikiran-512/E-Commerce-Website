import logging
from redis.exceptions import RedisError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.contrib import messages as django_messages
from shop.models import Product
from shop.recommender import Recommender
from coupons.forms import CouponApplyForm
from .cart import Cart
from .forms import CartAddProductForm


@require_POST
def cart_add(request, product_id):
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id, available=True)
    form = CartAddProductForm(request.POST)

    if form.is_valid():
        cd = form.cleaned_data
        product_key = str(product.id)

        current_quantity = cart.cart.get(
            product_key, {}
        ).get('quantity', 0)

        requested_quantity = (
            cd['quantity']
            if cd['override']
            else current_quantity + cd['quantity']
        )

        if product.stock <= 0:
            warning = (
                f'Sorry, {product.name} is currently out of stock.'
            )
            django_messages.warning(
                request,
                warning,
                extra_tags=f'stock-{product.id}'
            )
            return redirect('cart:cart_detail')

        if requested_quantity > product.stock:
            if cd['override']:
                warning = (
                    f'Only {product.stock} item(s) of {product.name} '
                    f'are currently available. Please adjust the quantity.'
                )
            else:
                remaining = max(
                    product.stock - current_quantity, 0
                )

                if remaining > 0:
                    warning = (
                        f'You can add only {remaining} more item(s) '
                        f'of {product.name}.'
                    )
                else:
                    warning = (
                        f'You already have the maximum available quantity '
                        f'of {product.name} in your cart.'
                    )

            django_messages.warning(
                request,
                warning,
                extra_tags=f'stock-{product.id}'
            )
            return redirect('cart:cart_detail')

        cart.add(
            product=product,
            quantity=cd['quantity'],
            override_quantity=cd['override']
        )
    return redirect('cart:cart_detail')


@require_POST
def cart_remove(request, product_id):
    cart = Cart(request)
    product = get_object_or_404(Product, id=product_id)
    cart.remove(product)
    return redirect('cart:cart_detail')

logger = logging.getLogger(__name__)

def cart_detail(request):
    cart = Cart(request)
    for item in cart:
        item['update_quantity_form'] = CartAddProductForm(
            initial={'quantity': item['quantity'], 'override': True}
        )
    coupon_apply_form = CouponApplyForm()
    cart_products = [item['product'] for item in cart]

    recommended_products = []
    if cart_products:
        r = Recommender()
        try:
            recommended_products = r.suggest_products_for(
                cart_products, max_results=4
            )
        except RedisError:
            logging.warning('Recommender unavailable for cart recommendations')

    return render(
        request,
        'cart/detail.html',
        {
            'cart': cart,
            'coupon_apply_form': coupon_apply_form,
            'recommended_products': recommended_products,
        }
    )