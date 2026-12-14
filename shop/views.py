import logging
from redis.exceptions import RedisError
from django.shortcuts import get_object_or_404, render
from .models import Category, Product
from .recommender import Recommender
from cart.forms import CartAddProductForm
from cart.cart import Cart


def product_list(request, category_slug=None):
    category = None
    language = request.LANGUAGE_CODE
    categories = Category.objects.all()
    products = Product.objects.filter(available=True)

    if category_slug:
        category = get_object_or_404(
            Category,
            translations__language_code=language,
            translations__slug=category_slug
        )
        products = products.filter(categories=category).distinct()

    return render(
        request,
        'shop/product/list.html',
        {
            'category': category,
            'categories': categories,
            'products': products
        }
    )

logger = logging.getLogger(__name__)

def product_detail(request, id, slug):
    language = request.LANGUAGE_CODE
    product = get_object_or_404(
        Product,
        id=id,
        translations__language_code=language,
        translations__slug=slug,
        available=True
    )

    cart = Cart(request)

    current_cart_quantity = cart.cart.get(
        str(product.id), {}
    ).get('quantity', 0)

    remaining_stock = max(
        product.stock - current_cart_quantity, 0
    )

    max_addable_quantity = min(remaining_stock, 20)

    cart_product_form = CartAddProductForm()
    r = Recommender()
    recommended_products = []

    try:
        recommended_products = r.suggest_products_for([product], 4)
    except RedisError:
        logger.warning('Recommender unavailable for product %s', product.id)

    return render(
        request,
        'shop/product/detail.html',
        {
            'product': product,
            'cart_product_form': cart_product_form,
            'recommended_products': recommended_products,
            'remaining_stock': remaining_stock,
            'max_addable_quantity': max_addable_quantity,
        }
    )