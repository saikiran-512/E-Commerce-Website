from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from .models import Coupon


class CouponTests(TestCase):
    def setUp(self):
        self.coupon = Coupon.objects.create(
            code='TEST10',
            valid_from=timezone.now() - timedelta(days=1),
            valid_to=timezone.now() + timedelta(days=1),
            discount=10,
            active=True,
        )

    def test_expired_coupon_not_returned(self):
        self.coupon.valid_to = timezone.now() - timedelta(minutes=1)
        self.coupon.save()
        from cart.cart import Cart
        from django.test import RequestFactory
        request = RequestFactory().get('/')
        request.session = self.client.session
        cart = Cart(request)
        cart.coupon_id = self.coupon.id
        self.assertIsNone(cart.coupon)