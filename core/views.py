"""Core views: landing page, auth, store selection."""

from datetime import date, timedelta

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.models import Organization, Store, SubscriptionPlan, User
from analytics.models import FootfallDaily, ConversionDaily


def landing(request):
    """Public marketing landing page with pricing plans."""
    plans = SubscriptionPlan.objects.all().order_by('sort_order')
    # Light stats for hero section
    ctx = {
        'plans': plans,
    }
    return render(request, 'landing.html', ctx)


@require_http_methods(['GET', 'POST'])
def signup(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '').strip()
        org_name = request.POST.get('org_name', '').strip()
        plan_slug = request.POST.get('plan', '').strip()
        if not (email and password and org_name):
            return render(request, 'signup.html', {'error': 'All fields are required.', 'plans': SubscriptionPlan.objects.all()})
        plan = SubscriptionPlan.objects.filter(slug=plan_slug).first()
        if not plan:
            plan = SubscriptionPlan.objects.first()
        username = email.split('@')[0]
        suffix = 1
        while User.objects.filter(username=username).exists():
            username = f'{email.split("@")[0]}{suffix}'
            suffix += 1
        slug_base = org_name.lower().replace(' ', '-').replace('.', '')[:20]
        slug = slug_base
        suffix = 1
        while Organization.objects.filter(slug=slug).exists():
            slug = f'{slug_base}-{suffix}'
            suffix += 1
        org = Organization.objects.create(
            name=org_name, slug=slug,
            contact_email=email,
            subscription_plan=plan,
            subscription_status='trial',
            api_key=f'rv_trial_{slug}_{date.today().isoformat()}',
        )
        user = User.objects.create_user(
            username=username, email=email, password=password,
            organization=org, role='owner',
        )
        login(request, user)
        # Create a default store so dashboards have something to render
        Store.objects.create(
            organization=org, name=f'{org_name} — Store 1', code='STORE-01',
            city='Bengaluru', state='Karnataka',
        )
        return redirect('dashboard:home')
    return render(request, 'signup.html', {'plans': SubscriptionPlan.objects.all()})


@require_http_methods(['GET', 'POST'])
def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '').strip()
        user = authenticate(request, username=username, password=password)
        if user is None:
            # try email
            try:
                u = User.objects.get(email=username)
                user = authenticate(request, username=u.username, password=password)
            except User.DoesNotExist:
                user = None
        if user is None:
            return render(request, 'login.html', {'error': 'Invalid credentials. Try demo / demo1234'})
        login(request, user)
        return redirect('dashboard:home')
    return render(request, 'login.html')


def user_logout(request):
    logout(request)
    return redirect('landing')


@login_required
def store_list(request):
    if not request.user.organization:
        return redirect('dashboard:home')
    stores = Store.objects.filter(organization=request.user.organization)
    return render(request, 'core/store_list.html', {'stores': stores})


@login_required
def store_switch(request, store_id):
    store = Store.objects.filter(organization=request.user.organization, id=store_id).first()
    if store:
        request.session['current_store_id'] = store.id
    return redirect(request.META.get('HTTP_REFERER', reverse('dashboard:home')))
