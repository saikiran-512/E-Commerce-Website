from django.urls import path
from django.utils.translation import gettext_lazy as _
from . import views


app_name = 'payment'

urlpatterns = [
    path(_('process/'), views.payment_process, name='process'),
    path('verify/', views.verify_payment, name='verify'),
    path(_('completed/'), views.payment_completed, name='completed'),
    path(_('canceled/'), views.payment_canceled, name='canceled'),
    path(_('refund-pending/'), views.payment_refund_pending, name='refund_pending'),
]