from django import forms
from django.utils.translation import gettext_lazy as _


PRODUCT_QUANTITY_CHOICE = [(i, str(i)) for i in range(1, 21)]

class CartAddProductForm(forms.Form):
    quantity = forms.IntegerField(
        min_value=1,
        max_value=20,
        label=_('Quantity'),
        widget=forms.NumberInput(attrs={
            'min': 1,
            'max': 20,
            'step': 1,
            'onchange': 'this.form.submit()',
        })
    )
    override = forms.BooleanField(
        required=False,
        initial=False,
        widget=forms.HiddenInput
    )