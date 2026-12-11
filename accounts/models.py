from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile'
    )
    phone_number = models.CharField(
        _('phone number'),
        max_length=15,
        blank=True
    )
    address = models.CharField(
        _('address'),
        max_length=250,
        blank=True
    )
    postal_code = models.CharField(
        _('postal code'),
        max_length=20,
        blank=True
    )
    city = models.CharField(
        _('city'),
        max_length=100,
        blank=True
    )

    def __str__(self):
        return f'{self.user.username} profile'