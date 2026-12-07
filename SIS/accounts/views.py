from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login
from django.contrib import messages
from django.db.models import Q
from django.utils.http import url_has_allowed_host_and_scheme
from .forms import UnifiedLoginForm
from .models import CustomUser

def unified_login(request):
    if request.user.is_authenticated:
        return redirect('dashboard:main_dashboard')

    next_url = request.POST.get('next') or request.GET.get('next')

    if request.method == 'POST':
        form = UnifiedLoginForm(request.POST)
        if form.is_valid():
            identifier = form.cleaned_data['identifier'].strip()
            password = form.cleaned_data['password']

            user = None
            user_obj = (
                CustomUser.objects.filter(email__iexact=identifier).first()
                or CustomUser.objects.filter(identity_card_number__iexact=identifier).first()
            )
            if user_obj is not None:
                # Authenticate always using email (username field)
                user = authenticate(request, username=user_obj.email, password=password)

            if user is not None and user.is_active:
                login(request, user)
                if not request.POST.get('remember_me'):
                    request.session.set_expiry(0)

                if next_url and url_has_allowed_host_and_scheme(
                    url=next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                ):
                    return redirect(next_url)

                # Unified dashboard redirect
                if user.role in [CustomUser.Role.STUDENT, CustomUser.Role.LECTURER, CustomUser.Role.ADMIN]:
                    return redirect('dashboard:main_dashboard')
                else:
                    messages.error(request, 'User role not recognized.')
                    return redirect('accounts:login')
            else:
                messages.error(request, 'Invalid email/IC or password.')
    else:
        form = UnifiedLoginForm()
    return render(request, 'accounts/login.html', {'form': form, 'next': next_url or ''})
