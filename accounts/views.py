from django.db import transaction
from django.shortcuts import render
from django.contrib.auth.decorators import login_required

from .forms import UserRegistrationForm
from .models import Profile


def register(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                Profile.objects.create(user=user)

            return render(
                request,
                'accounts/register_done.html',
                {'new_user': user}
            )
    else:
        form = UserRegistrationForm()

    return render(
        request,
        'accounts/register.html',
        {'form': form}
    )

@login_required
def profile(request):
    return render(request, 'accounts/profile.html')