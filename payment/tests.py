
import hashlib
import hmac
import json

from unittest.mock import patch
from decimal import Decimal

from django.test import TestCase, override_settings
from django.urls import reverse

from orders.models import Order

from payment.refunds import refund_late_payment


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

@override_settings(
    RAZORPAY_KEY_ID='rzp_test_key',
    RAZORPAY_KEY_SECRET='test_secret',
)
class LatePaymentRefundTests(TestCase):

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

    def make_refund_response(self, status):
        return {
            'id': 'rfnd_test123',
            'payment_id': 'pay_test123',
            'amount': 2500,
            'currency': 'INR',
            'status': status,
        }

    def call_refund(self, response, side_effect=None):
        with (
            patch('payment.refunds.razorpay.Client') as client_class,
            patch.object(
                Order,
                'get_total_cost',
                return_value=Decimal('25.00'),
            ),
        ):
            refund_api = client_class.return_value.payment.refund
            refund_api.return_value = response

            if side_effect:
                refund_api.side_effect = side_effect

            result = refund_late_payment(
                self.order.id,
                'pay_test123',
            )

            return result, client_class, refund_api

    def test_processed_refund_is_saved(self):
        response = self.make_refund_response('processed')

        result, client_class, refund_api = self.call_refund(response)

        self.assertEqual(result, response)

        refund_api.assert_called_once_with(
            'pay_test123',
            {
                'amount': 2500,
                'receipt': f'late-stock-order-{self.order.id}',
            },
            headers={
                'X-Refund-Idempotency': (
                    f'woody-late-order-{self.order.id}-refund'
                )
            },
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.razorpay_refund_id,
            'rfnd_test123',
        )
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PROCESSED,
        )

    def test_pending_refund_is_saved(self):
        response = self.make_refund_response('pending')

        self.call_refund(response)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.razorpay_refund_id,
            'rfnd_test123',
        )
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PENDING,
        )

    def test_failed_refund_is_saved(self):
        response = self.make_refund_response('failed')

        self.call_refund(response)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.FAILED,
        )

    def test_refund_is_not_requested_for_reserved_order(self):
        self.order.stock_reservation_status = (
            Order.StockReservationStatus.RESERVED
        )
        self.order.save(update_fields=['stock_reservation_status'])

        with patch('payment.refunds.razorpay.Client') as client_class:
            result = refund_late_payment(
                self.order.id,
                'pay_test123',
            )

        self.assertFalse(result)
        client_class.assert_not_called()

    def test_invalid_razorpay_response_raises_error(self):
        response = self.make_refund_response('pending')
        response['amount'] = 100

        with self.assertRaises(ValueError):
            self.call_refund(response)

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PENDING,
        )
        self.assertEqual(self.order.razorpay_refund_id, '')

    def test_webhook_final_status_is_not_overwritten(self):
        response = self.make_refund_response('pending')

        def simulate_processed_webhook(*args, **kwargs):
            Order.objects.filter(id=self.order.id).update(
                razorpay_refund_id='rfnd_test123',
                razorpay_refund_status=(
                    Order.RefundStatus.PROCESSED
                ),
            )
            return response

        self.call_refund(
            response,
            side_effect=simulate_processed_webhook,
        )

        self.order.refresh_from_db()

        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PROCESSED,
        )
        self.assertEqual(
            self.order.razorpay_refund_id,
            'rfnd_test123',
        )


@override_settings(
    RAZORPAY_KEY_ID='rzp_test_key',
    RAZORPAY_KEY_SECRET='test_secret',
)
class LatePaymentVerificationTests(TestCase):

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
            razorpay_refund_id='rfnd_test123',
            razorpay_refund_status=Order.RefundStatus.PROCESSED,
        )

        session = self.client.session
        session['order_id'] = self.order.id
        session.save()

    @patch('payment.views.refund_late_payment_task.delay')
    @patch('payment.views.razorpay.Client')
    @patch.object(
        Order,
        'get_total_cost',
        return_value=Decimal('320.00'),
    )
    def test_already_refunded_payment_redirects_without_new_refund(
        self,
        get_total_cost,
        client_class,
        refund_task,
    ):
        client = client_class.return_value

        client.payment.fetch.return_value = {
            'id': 'pay_test123',
            'order_id': 'order_test123',
            'amount': 32000,
            'currency': 'INR',
            'status': 'refunded',
            'captured': True,
            'refund_status': 'full',
            'amount_refunded': 32000,
        }

        response = self.client.post(
            reverse('payment:verify'),
            {
                'razorpay_order_id': 'order_test123',
                'razorpay_payment_id': 'pay_test123',
                'razorpay_signature': 'test-signature',
            }
        )

        self.assertRedirects(
            response,
            reverse('payment:refund_pending'),
        )

        refund_task.assert_not_called()

        self.order.refresh_from_db()

        self.assertFalse(self.order.paid)
        self.assertEqual(
            self.order.stock_reservation_status,
            Order.StockReservationStatus.RELEASED,
        )
        self.assertEqual(
            self.order.razorpay_refund_status,
            Order.RefundStatus.PROCESSED,
        )