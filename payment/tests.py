from django.test import TestCase
from django.urls import reverse
from orders.models import Order


class PaymentCompletedTests(TestCase):
    def test_unpaid_order_redirects_to_canceled(self):
        order = Order.objects.create(
            first_name='A',
            last_name='B',
            email='a@b.com',
            address='x',
            postal_code='1',
            city='y',
            paid=False,
        )

        session = self.client.session
        session['order_id'] = order.id
        session.save()

        response = self.client.get(reverse('payment:completed'))

        self.assertRedirects(
            response,
            reverse('payment:canceled')
        )