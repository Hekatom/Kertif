# base/views.py
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.db.models import Count, Q, F
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.http import require_POST
from certificates.models import Certificate
from courses.models import Course
from profiles.decorators import issuer_active_required
from .models import ContactRequest, Country


def _get_landing_coupons(limit=3):
    """Return up to `limit` currently-valid public coupons for the landing page.
    Imported lazily to avoid circular imports at module load.
    """
    try:
        from payments.models import Coupon
        now = timezone.now()
        return list(Coupon.objects.filter(
            is_active=True,
            is_public=True,
            valid_from__lte=now,
        ).filter(
            Q(valid_until__isnull=True) | Q(valid_until__gte=now)
        ).exclude(
            max_uses__isnull=False,
            times_used__gte=F('max_uses'),
        ).order_by('valid_until', '-created_at')[:limit])
    except Exception:
        # If Coupon table doesn't exist yet (before migration), return empty list
        return []


def index(request):
    landing_coupons = _get_landing_coupons(limit=3)
    all_countries = Country.objects.all().order_by('name')

    user_phone_country_id = None
    user_phone_number = ''
    if request.user.is_authenticated:
        try:
            phone_rel = request.user.recipient_profile.phone_number_relations.select_related(
                'phone_number__country'
            ).first()
            if phone_rel:
                user_phone_country_id = phone_rel.phone_number.country.id
                user_phone_number = phone_rel.phone_number.phone_number
        except Exception:
            pass

    return render(request, 'base/index.html', {
        'landing_coupons': landing_coupons,
        'all_countries': all_countries,
        'user_phone_country_id': user_phone_country_id,
        'user_phone_number': user_phone_number,
    })


@require_POST
def contact_request_create(request):
    """Saves a contact request from the landing page form. Returns JSON."""
    name = request.POST.get('name', '').strip()
    company = request.POST.get('company', '').strip()
    email = request.POST.get('email', '').strip()
    phone_country_code = request.POST.get('phone_country_code', '').strip()
    phone_number_raw = request.POST.get('phone_number', '').strip()
    phone = f"{phone_country_code} {phone_number_raw}".strip() if phone_number_raw else phone_country_code
    request_type = request.POST.get('request_type', 'general')
    message_text = request.POST.get('message', '').strip()

    if not name or not email or not message_text:
        return JsonResponse({'success': False, 'error': gettext('Name, email and message are required.')}, status=400)

    valid_types = [c[0] for c in ContactRequest.REQUEST_TYPE_CHOICES]
    if request_type not in valid_types:
        request_type = 'general'

    ContactRequest.objects.create(
        name=name,
        company=company,
        email=email,
        phone=phone,
        request_type=request_type,
        message=message_text,
    )
    return JsonResponse({'success': True, 'message': gettext('Message sent! We will contact you soon.')})


def issuer_base(request):
    return render(request, 'base/issuer_base.html')


def recipient_base(request):
    return render(request, 'base/recipient_base.html')


@login_required
@issuer_active_required
def issuer_dashboard(request):
    if not hasattr(request.user, 'issuer_profile'):
        context = {'page_title': gettext('Issuer Dashboard')}
        return render(request, 'base/issuer_dashboard.html', context)

    issuer_profile = request.user.issuer_profile

    total_certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).count()

    total_unlinked_certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=True
    ).count()

    total_courses = Course.objects.filter(
        issuer_profile=issuer_profile
    ).count()

    total_recipients = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).values('recipient_email').distinct().count()

    # Open Badges: how many eligible certs still lack a badge (drives the dashboard prompt).
    open_badges_pending_count = 0
    try:
        from openbadges.services import certificates_without_active_badge
        open_badges_pending_count = certificates_without_active_badge(issuer_profile).count()
    except Exception:
        open_badges_pending_count = 0

    context = {
        'page_title': gettext('Issuer Dashboard'),
        'total_certificates': total_certificates,
        'total_unlinked_certificates': total_unlinked_certificates,
        'total_courses': total_courses,
        'total_recipients': total_recipients,
        'open_badges_pending_count': open_badges_pending_count,
    }

    return render(request, 'base/issuer_dashboard.html', context)
