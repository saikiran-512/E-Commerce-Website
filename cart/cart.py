from decimal import Decimal
from django.utils import timezone
from django.conf import settings
from shop.models import Product
from coupons.models import Coupon


class Cart:
    def __init__(self, request):
        """
        Initialize the cart.
        """
        self.session = request.session
        cart = self.session.get(settings.CART_SESSION_ID)
        if not cart:
            # save an empty cart in the session
            cart = self.session[settings.CART_SESSION_ID] = {}
        self.cart = cart
        # store current applied coupon
        self.coupon_id = self.session.get('coupon_id')

    def add(self, product, quantity=1, override_quantity=False):
        """
        Add a product to the cart or update its quantity.
        """
        product_id = str(product.id)
        if product_id not in self.cart:
            self.cart[product_id] = {
                'quantity': 0,
                'price': str(product.price)
            }
        if override_quantity:
            self.cart[product_id]['quantity'] = quantity
        else:
            self.cart[product_id]['quantity'] += quantity
        self.save()

    def save(self):
        # mark the session as "modified" to make sure it gets saved
        self.session.modified = True

    def remove(self, product):
        """
        Remove a product from the cart.
        """
        product_id = str(product.id)
        if product_id in self.cart:
            del self.cart[product_id]
            if not self.cart:
                self.session.pop('coupon_id', None)
                self.coupon_id = None
            self.save()

    def __iter__(self):
        """
        Iterate over the items in the cart and get the products from the database.

        If a product that's in the cart no longer exists in the database
        (e.g. it was deleted), its stale entry is dropped from the session
        cart instead of being yielded without a 'product' key.
        """
        product_ids = self.cart.keys()
        # get the product objects and index them by id
        products = {
            str(product.id): product
            for product in Product.objects.filter(id__in=product_ids)
        }

        # remove any cart entries whose product no longer exists
        stale_ids = [
            product_id for product_id in self.cart
            if product_id not in products
        ]
        if stale_ids:
            for product_id in stale_ids:
                del self.cart[product_id]
            self.save()

        cart = self.cart.copy()
        for product_id, item in cart.items():
            item['product'] = products[product_id]
            item['price'] = Decimal(item['price'])
            item['total_price'] = item['price'] * item['quantity']
            yield item

    def __len__(self):
        """
        Count all items in the cart.
        """
        return sum(item['quantity'] for item in self.cart.values())

    def get_total_price(self):
        return sum(
            Decimal(item['price']) * item['quantity']
            for item in self.cart.values()
        )

    def clear(self):
        # Remove cart and applied coupon from the session
        self.session.pop(settings.CART_SESSION_ID, None)
        self.session.pop('coupon_id', None)
        self.cart = {}
        self.coupon_id = None
        self.save()

    @property
    def coupon(self):
        if self.coupon_id:
            now = timezone.now()
            try:
                return Coupon.objects.get(
                    id=self.coupon_id,
                    active=True,
                    valid_from__lte=now,
                    valid_to__gte=now,
                )
            except Coupon.DoesNotExist:
                # it was valid when applied, but no longer is now
                self.session.pop('coupon_id', None)
                self.coupon_id = None
        return None

    def get_discount(self):
        if self.coupon:
            return (
                self.coupon.discount / Decimal(100)
            ) * self.get_total_price()
        return Decimal(0)

    def get_total_price_after_discount(self):
        return self.get_total_price() - self.get_discount()