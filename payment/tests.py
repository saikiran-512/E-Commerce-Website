
import hashlib
import hmac
import json

from unittest.mock import patch
from decimal import Decimal

from django.test import TestCase, override_settings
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


@override_settings(RAZORPAY_WEBHOOK_SECRET='test-webhook-secret')
class RefundWebhookTests(TestCase):

    def setUp(self):
        self.order = Order.objects.create(
            first_name='Test',
            last_name='Customer',
            email='test@example.com',
            address='Test address',
            postal_code='500001',
            city='Hyderabad',
            paid=False,
            razorpay_payment_id='pay_test123',
            razorpay_order_id='order_test123',
            stock_reservation_status=(
                Order.StockReservationStatus.RELEASED
            ),
            razorpay_refund_status=Order.RefundStatus.PENDING,
        )

    def send_refund_event(
        self,
        event_type,
        refund_status,
        payment_status='captured',
        signature_override=None,
    ):
        event = {
            'entity': 'event',
            'event': event_type,
            'contains': ['refund', 'payment'],
            'payload': {
                'refund': {
                    'entity': {
                        'id': 'rfnd_test123',
                        'payment_id': 'pay_test123',
                        'amount': 2500,
                        'currency': 'INR',
                        'status': refund_status,
                    }
                },
                'payment': {
                    'entity': {
                        'id': 'pay_test123',
                        'order_id': 'order_test123',
                        'status': payment_status,
                        'captured': True,
                        'amount': 2500,
                        'currency': 'INR',
                    }
                }
            }
        }

        body = json.dumps(event).encode('utf-8')

        signature = hmac.new(
            b'test-webhook-secret',
            body,
            hashlib.sha256,
        ).hexdigest()

        if signature_override is not None:
            signature = signature_override

        with patch.object(
            Order,
            'get_total_cost',
            return_value=Decimal('25.00'),
        ):
            return self.client.generic(
                'POST',
                reverse('razorpay_webhook'),
                body,
                content_type='application/json',
                HTTP_X_RAZORPAY_SIGNATURE=signature,
            )

    def test_refund_created_records_pending_status(self):
        response = self.send_refund_event(
            'refund.created',
            'pending',
        )

        self.assertEqual(response.status_code, 200)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.razorpay_refund_id,
            'rfnd_test123',
        )
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PENDING,
        )

    def test_refund_processed_updates_status(self):
        response = self.send_refund_event(
            'refund.processed',
            'processed',
            payment_status='refunded',
        )

        self.assertEqual(response.status_code, 200)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PROCESSED,
        )

    def test_refund_failed_updates_status(self):
        response = self.send_refund_event(
            'refund.failed',
            'failed',
        )

        self.assertEqual(response.status_code, 200)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.FAILED,
        )

    def test_final_status_is_not_overwritten(self):
        self.send_refund_event(
            'refund.processed',
            'processed',
        )

        response = self.send_refund_event(
            'refund.created',
            'pending',
        )

        self.assertEqual(response.status_code, 200)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PROCESSED,
        )

    def test_invalid_signature_does_not_update_refund(self):
        response = self.send_refund_event(
            'refund.processed',
            'processed',
            signature_override='invalid-signature',
        )

        self.assertEqual(response.status_code, 400)

        self.order.refresh_from_db()
        self.assertEqual(
            self.order.razorpay_refund_id,
            '',
        )
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PENDING,
        )
