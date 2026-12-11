from django.urls import path
from django.utils.translation import gettext_lazy as _

from . import views


app_name = 'accounts'

urlpatterns = [
    path(_('register/'), views.register, name='register'),
]