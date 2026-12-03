from django.urls import path
from . import views, webhooks


app_name = 'payment'

urlpatterns = [
    path('process/', views.payment_process, name='process'),
    path('verify/', views.verify_payment, name='verify'),
    path('completed/', views.payment_completed, name='completed'),
    path('canceled/', views.payment_canceled, name='canceled'),
    path(
        'webhook/',
        webhooks.razorpay_webhook,
        name='razorpay_webhook'
    ),
]