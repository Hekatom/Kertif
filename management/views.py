# management/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Count, Sum, Q, Avg
from django.db.models.functions import TruncMonth
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.core.paginator import Paginator
from datetime import timedelta
from decimal import Decimal
import os
import json

from .decorators import staff_required, superuser_required

from profiles.models import IssuerProfile, RecipientProfile
from certificates.models import Certificate, CertificateStatus, CertificateType
from courses.models import Course
from cart.models import Cart, CartItem
from payments.models import Payment, PaymentStatus, Coupon, IssuerPricing
from verifications.models import Verification, VerificationStatus
from blog.models import Post, PostComment
from base.models import ContactRequest
from digitization.models import DigitizedCertificate, DigitizationPayment
from django.contrib.auth.models import User, Permission
from django.contrib.contenttypes.models import ContentType


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _date_range_filter(request, field='creation_date'):
    r = request.GET.get('range', '30')
    try:
        days = int(r)
    except ValueError:
        days = 30
    if days > 0:
        since = timezone.now() - timedelta(days=days)
        return Q(**{f'{field}__gte': since}), days
    return Q(), 0


# ─── Main Dashboard ──────────────────────────────────────────────────────────

@staff_required
def dashboard(request):
    now = timezone.now()
    thirty_days_ago = now - timedelta(days=30)

    total_issuers = IssuerProfile.objects.count()
    active_issuers = IssuerProfile.objects.filter(is_active=True).count()
    pending_issuers = IssuerProfile.objects.filter(is_active=False, is_completed=True).count()
    new_issuers_30d = IssuerProfile.objects.filter(creation_date__gte=thirty_days_ago).count()

    total_recipients = RecipientProfile.objects.count()
    new_recipients_30d = RecipientProfile.objects.filter(creation_date__gte=thirty_days_ago).count()

    active_status = CertificateStatus.objects.filter(name='Active').first()
    pending_status = CertificateStatus.objects.filter(name='Pending Payment').first()

    total_certificates = Certificate.objects.filter(unlinked_certificate=False).count()
    active_certificates = Certificate.objects.filter(
        status=active_status, unlinked_certificate=False
    ).count() if active_status else 0
    pending_certificates = Certificate.objects.filter(
        status=pending_status, unlinked_certificate=False
    ).count() if pending_status else 0
    new_certificates_30d = Certificate.objects.filter(
        creation_date__gte=thirty_days_ago, unlinked_certificate=False
    ).count()

    approved_status = PaymentStatus.objects.filter(slug='approved').first()
    total_revenue = Payment.objects.filter(
        status=approved_status
    ).aggregate(t=Sum('total'))['t'] or Decimal('0.00')
    revenue_30d = Payment.objects.filter(
        status=approved_status, paid_date__gte=thirty_days_ago
    ).aggregate(t=Sum('total'))['t'] or Decimal('0.00')
    total_payments = Payment.objects.filter(status=approved_status).count()
    pending_payments = Payment.objects.filter(status__slug='pending').count()

    pending_verifications = Verification.objects.filter(status__slug='pending').count()
    total_verifications = Verification.objects.count()
    verified_issuers = Verification.objects.filter(is_verified=True).count()

    six_months_ago = now - timedelta(days=180)
    revenue_by_month = (
        Payment.objects
        .filter(status=approved_status, paid_date__gte=six_months_ago)
        .annotate(month=TruncMonth('paid_date'))
        .values('month')
        .annotate(total=Sum('total'), count=Count('id'))
        .order_by('month')
    )
    certs_by_month = (
        Certificate.objects
        .filter(creation_date__gte=six_months_ago, unlinked_certificate=False)
        .annotate(month=TruncMonth('creation_date'))
        .values('month')
        .annotate(count=Count('id'))
        .order_by('month')
    )
    users_by_month = (
        User.objects
        .filter(date_joined__gte=six_months_ago)
        .annotate(month=TruncMonth('date_joined'))
        .values('month')
        .annotate(count=Count('id'))
        .order_by('month')
    )

    top_issuers = (
        IssuerProfile.objects
        .annotate(cert_count=Count(
            'courses__certificates',
            filter=Q(courses__certificates__unlinked_certificate=False)
        ))
        .order_by('-cert_count')[:5]
    )

    latest_verifications = Verification.objects.filter(
        status__slug='pending'
    ).select_related('issuer_profile', 'user').order_by('-creation_date')[:5]

    recent_payments = Payment.objects.select_related(
        'user', 'issuer_profile', 'status'
    ).order_by('-created_date')[:5]

    blog_posts = Post.objects.filter(status='published').count()
    pending_comments = PostComment.objects.filter(is_approved=False).count()
    total_contact_requests = ContactRequest.objects.count()
    unread_contact_requests = ContactRequest.objects.filter(is_read=False).count()
    total_courses = Course.objects.filter(deleted=False).count()

    # Coupon stats
    active_coupons_count = Coupon.objects.filter(is_active=True).count()
    public_coupons_count = Coupon.objects.filter(is_active=True, is_public=True).count()

    context = {
        'page_title': 'Platform Dashboard',
        'section': 'dashboard',
        'total_issuers': total_issuers,
        'active_issuers': active_issuers,
        'pending_issuers': pending_issuers,
        'new_issuers_30d': new_issuers_30d,
        'issuer_activation_rate': round(
            (active_issuers / total_issuers * 100) if total_issuers else 0, 1
        ),
        'total_recipients': total_recipients,
        'new_recipients_30d': new_recipients_30d,
        'total_certificates': total_certificates,
        'active_certificates': active_certificates,
        'pending_certificates': pending_certificates,
        'new_certificates_30d': new_certificates_30d,
        'total_revenue': total_revenue,
        'revenue_30d': revenue_30d,
        'total_payments': total_payments,
        'pending_payments': pending_payments,
        'pending_verifications': pending_verifications,
        'total_verifications': total_verifications,
        'verified_issuers': verified_issuers,
        'revenue_by_month_json': json.dumps([
            {'month': str(r['month'])[:7], 'total': float(r['total']), 'count': r['count']}
            for r in revenue_by_month
        ]),
        'certs_by_month_json': json.dumps([
            {'month': str(r['month'])[:7], 'count': r['count']} for r in certs_by_month
        ]),
        'users_by_month_json': json.dumps([
            {'month': str(r['month'])[:7], 'count': r['count']} for r in users_by_month
        ]),
        'top_issuers': top_issuers,
        'latest_verifications': latest_verifications,
        'recent_payments': recent_payments,
        'blog_posts': blog_posts,
        'pending_comments': pending_comments,
        'total_contact_requests': total_contact_requests,
        'unread_contact_requests': unread_contact_requests,
        'total_courses': total_courses,
        'active_coupons_count': active_coupons_count,
        'public_coupons_count': public_coupons_count,
    }
    return render(request, 'management/dashboard.html', context)


# ─── Issuers ─────────────────────────────────────────────────────────────────

@staff_required
def issuer_list(request):
    qs = IssuerProfile.objects.select_related('user').annotate(
        cert_count=Count(
            'courses__certificates',
            filter=Q(courses__certificates__unlinked_certificate=False)
        ),
        course_count=Count('courses', filter=Q(courses__deleted=False)),
        payment_count=Count('payments', filter=Q(payments__status__slug='approved')),
        revenue=Sum('payments__total', filter=Q(payments__status__slug='approved')),
    )
    status_filter = request.GET.get('status', '')
    verified_filter = request.GET.get('verified', '')
    q = request.GET.get('q', '').strip()

    if status_filter == 'active':
        qs = qs.filter(is_active=True)
    elif status_filter == 'inactive':
        qs = qs.filter(is_active=False)
    elif status_filter == 'pending':
        qs = qs.filter(is_completed=True, is_active=False)
    elif status_filter == 'incomplete':
        qs = qs.filter(is_completed=False)

    if verified_filter == 'yes':
        qs = qs.filter(verifications__is_verified=True)
    elif verified_filter == 'no':
        qs = qs.filter(verifications__is_verified=False)

    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(email__icontains=q) | Q(user__username__icontains=q)
        )

    sort = request.GET.get('sort', '-creation_date')
    allowed_sorts = [
        'name', '-name', 'creation_date', '-creation_date',
        '-cert_count', '-revenue', '-course_count',
    ]
    if sort in allowed_sorts:
        qs = qs.order_by(sort)

    paginator = Paginator(qs, 25)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Issuers', 'section': 'issuers',
        'page_obj': page, 'q': q,
        'status_filter': status_filter, 'verified_filter': verified_filter,
        'sort': sort, 'total_count': qs.count(),
    }
    return render(request, 'management/issuer_list.html', context)


@staff_required
def issuer_detail(request, issuer_id):
    issuer = get_object_or_404(
        IssuerProfile.objects.select_related('user').prefetch_related(
            'language_relations__language',
            'phone_number_relations__phone_number__country',
            'courses', 'verifications', 'payments',
        ),
        id=issuer_id,
    )
    courses = Course.objects.filter(issuer_profile=issuer, deleted=False).annotate(
        cert_count=Count('certificates', filter=Q(certificates__unlinked_certificate=False))
    ).order_by('-creation_date')
    certificates = Certificate.objects.filter(
        issuer_relationships__issuer=issuer.user, unlinked_certificate=False
    ).select_related('status', 'certificate_type', 'recipient__recipient_profile').order_by('-creation_date')
    payments = Payment.objects.filter(issuer_profile=issuer).select_related('status').order_by('-created_date')
    verification = Verification.objects.filter(issuer_profile=issuer).order_by('-creation_date').first()
    approved_status = PaymentStatus.objects.filter(slug='approved').first()
    total_revenue = payments.filter(status=approved_status).aggregate(t=Sum('total'))['t'] or Decimal('0.00')
    active_status = CertificateStatus.objects.filter(name='Active').first()
    pending_pay_status = CertificateStatus.objects.filter(name='Pending Payment').first()
    active_certs = certificates.filter(status=active_status).count() if active_status else 0
    pending_certs = certificates.filter(status=pending_pay_status).count() if pending_pay_status else 0
    context = {
        'page_title': f'Issuer: {issuer.name}', 'section': 'issuers',
        'issuer': issuer, 'courses': courses, 'certificates': certificates[:50],
        'payments': payments, 'verification': verification,
        'total_revenue': total_revenue, 'active_certs': active_certs,
        'pending_certs': pending_certs, 'total_certs': certificates.count(),
        'languages': [rel.language for rel in issuer.language_relations.all()],
        'phones': [rel.phone_number for rel in issuer.phone_number_relations.all()],
    }
    return render(request, 'management/issuer_detail.html', context)


@staff_required
@require_POST
def issuer_toggle_active(request, issuer_id):
    issuer = get_object_or_404(IssuerProfile, id=issuer_id)
    issuer.is_active = not issuer.is_active
    if not issuer.is_active:
        issuer.has_been_deactivated = True
        issuer.deactivation_date = timezone.now()
        issuer.deactivation_reason = request.POST.get('reason', 'Admin manual action')
    issuer.save()
    status = 'activated' if issuer.is_active else 'deactivated'
    messages.success(request, f'Issuer "{issuer.name}" has been {status}.')
    return redirect('management_issuer_detail', issuer_id=issuer_id)


# ─── Recipients ──────────────────────────────────────────────────────────────

@staff_required
def recipient_list(request):
    qs = RecipientProfile.objects.select_related('user').annotate(
        cert_count=Count(
            'user__certificates', filter=Q(user__certificates__unlinked_certificate=False)
        ),
    )
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(last_name__icontains=q) |
            Q(email__icontains=q) | Q(user__username__icontains=q)
        )
    if status_filter == 'active':
        qs = qs.filter(is_completed=True, has_been_deactivated=False)
    elif status_filter == 'deactivated':
        qs = qs.filter(has_been_deactivated=True)
    elif status_filter == 'incomplete':
        qs = qs.filter(is_completed=False)
    sort = request.GET.get('sort', '-creation_date')
    allowed_sorts = ['name', '-name', 'creation_date', '-creation_date', '-cert_count']
    if sort in allowed_sorts:
        qs = qs.order_by(sort)
    paginator = Paginator(qs, 25)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Recipients', 'section': 'recipients',
        'page_obj': page, 'q': q, 'status_filter': status_filter,
        'sort': sort, 'total_count': qs.count(),
    }
    return render(request, 'management/recipient_list.html', context)


@staff_required
def recipient_detail(request, recipient_id):
    recipient = get_object_or_404(
        RecipientProfile.objects.select_related('user').prefetch_related(
            'language_relations__language',
            'phone_number_relations__phone_number__country',
        ),
        id=recipient_id,
    )
    certificates = Certificate.objects.filter(
        recipient=recipient.user, unlinked_certificate=False
    ).select_related('status', 'course', 'certificate_type').order_by('-issue_date')
    active_status = CertificateStatus.objects.filter(name='Active').first()
    active_certs = certificates.filter(status=active_status).count() if active_status else 0
    context = {
        'page_title': f'Recipient: {recipient.name} {recipient.last_name or ""}',
        'section': 'recipients',
        'recipient': recipient,
        'certificates': certificates,
        'active_certs': active_certs,
        'total_certs': certificates.count(),
        'languages': [rel.language for rel in recipient.language_relations.all()],
        'phones': [rel.phone_number for rel in recipient.phone_number_relations.all()],
    }
    return render(request, 'management/recipient_detail.html', context)


# ─── Certificates ────────────────────────────────────────────────────────────

@staff_required
def certificate_list(request):
    qs = Certificate.objects.select_related(
        'status', 'certificate_type', 'course', 'recipient__recipient_profile'
    ).prefetch_related('issuer_relationships__issuer__issuer_profile')

    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    type_filter = request.GET.get('cert_type', '')
    unlinked_filter = request.GET.get('unlinked', '')

    if q:
        qs = qs.filter(
            Q(id__icontains=q) | Q(course_name__icontains=q) |
            Q(recipient_email__icontains=q) | Q(recipient_name__icontains=q) |
            Q(recipient_last_name__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status__name=status_filter)
    if type_filter:
        qs = qs.filter(certificate_type__slug=type_filter)
    if unlinked_filter == 'yes':
        qs = qs.filter(unlinked_certificate=True)
    elif unlinked_filter == 'no':
        qs = qs.filter(unlinked_certificate=False)

    sort = request.GET.get('sort', '-creation_date')
    allowed_sorts = [
        'creation_date', '-creation_date', 'issue_date', '-issue_date',
        'course_name', '-course_name',
    ]
    if sort in allowed_sorts:
        qs = qs.order_by(sort)

    all_statuses = CertificateStatus.objects.all()
    all_types = CertificateType.objects.all()
    paginator = Paginator(qs, 30)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Certificates', 'section': 'certificates',
        'page_obj': page, 'q': q, 'status_filter': status_filter,
        'type_filter': type_filter, 'unlinked_filter': unlinked_filter,
        'sort': sort, 'all_statuses': all_statuses,
        'all_types': all_types, 'total_count': qs.count(),
    }
    return render(request, 'management/certificate_list.html', context)


@staff_required
def certificate_detail(request, certificate_id):
    certificate = get_object_or_404(
        Certificate.objects.select_related(
            'status', 'certificate_type', 'course__issuer_profile',
            'recipient__recipient_profile', 'recipient_phone_country',
            'unlink_issuer', 'unlink_recipient',
        ).prefetch_related('issuer_relationships__issuer__issuer_profile', 'renewals'),
        id=certificate_id,
    )
    issuers = [rel.issuer for rel in certificate.issuer_relationships.all()]
    all_statuses = CertificateStatus.objects.all()
    context = {
        'page_title': f'Certificate #{certificate.id}', 'section': 'certificates',
        'certificate': certificate,
        'issuers': issuers,
        'renewals': certificate.renewals.all().order_by('renewal_count'),
        'all_statuses': all_statuses,
    }
    return render(request, 'management/certificate_detail.html', context)


@staff_required
@require_POST
def certificate_activate(request, certificate_id):
    certificate = get_object_or_404(Certificate, id=certificate_id)
    status_name = request.POST.get('status')
    if status_name:
        try:
            new_status = CertificateStatus.objects.get(name=status_name)
            certificate.status = new_status
            certificate.save()
            messages.success(request, f'Certificate #{certificate_id} status changed to "{status_name}".')
        except CertificateStatus.DoesNotExist:
            messages.error(request, 'Invalid status.')
    return redirect('management_certificate_detail', certificate_id=certificate_id)


# ─── Payments ────────────────────────────────────────────────────────────────

@staff_required
def payment_list(request):
    qs = Payment.objects.select_related('user', 'issuer_profile', 'status', 'payment_method')
    q = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '')
    coupon_filter = request.GET.get('coupon', '')
    date_range = request.GET.get('range', '30')

    if q:
        qs = qs.filter(
            Q(user__email__icontains=q) | Q(issuer_profile__name__icontains=q) |
            Q(payment_id__icontains=q) | Q(order_id__icontains=q) |
            Q(coupon_code__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status__slug=status_filter)
    if coupon_filter == 'with':
        qs = qs.exclude(coupon_code='')
    elif coupon_filter == 'without':
        qs = qs.filter(coupon_code='')
    try:
        days = int(date_range)
        if days > 0:
            qs = qs.filter(created_date__gte=timezone.now() - timedelta(days=days))
    except ValueError:
        pass

    approved = qs.filter(status__slug='approved')
    total_filtered_revenue = approved.aggregate(t=Sum('total'))['t'] or Decimal('0.00')
    all_statuses = PaymentStatus.objects.all()

    sort = request.GET.get('sort', '-created_date')
    allowed_sorts = ['created_date', '-created_date', 'total', '-total']
    if sort in allowed_sorts:
        qs = qs.order_by(sort)

    paginator = Paginator(qs, 30)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Payments', 'section': 'payments',
        'page_obj': page, 'q': q, 'status_filter': status_filter,
        'coupon_filter': coupon_filter, 'date_range': date_range,
        'sort': sort, 'all_statuses': all_statuses,
        'total_count': qs.count(), 'total_filtered_revenue': total_filtered_revenue,
    }
    return render(request, 'management/payment_list.html', context)


@staff_required
def payment_detail(request, payment_id):
    payment = get_object_or_404(
        Payment.objects.select_related(
            'user', 'issuer_profile', 'status', 'payment_method', 'coupon'
        ),
        id=payment_id,
    )
    transactions = payment.transactions.order_by('-created_date')
    context = {
        'page_title': f'Payment #{payment.id}', 'section': 'payments',
        'payment': payment, 'transactions': transactions,
        'cart_snapshot': json.dumps(payment.cart_snapshot, indent=2) if payment.cart_snapshot else '{}',
    }
    return render(request, 'management/payment_detail.html', context)


# ─── Verifications ───────────────────────────────────────────────────────────

@staff_required
def verification_list(request):
    qs = Verification.objects.select_related(
        'user', 'issuer_profile', 'status'
    ).prefetch_related('certificate_relations__certificate')
    status_filter = request.GET.get('status', '')
    verified_filter = request.GET.get('verified', '')
    q = request.GET.get('q', '').strip()
    if status_filter:
        qs = qs.filter(status__slug=status_filter)
    if verified_filter == 'yes':
        qs = qs.filter(is_verified=True)
    elif verified_filter == 'no':
        qs = qs.filter(is_verified=False)
    if q:
        qs = qs.filter(
            Q(full_name__icontains=q) | Q(issuer_profile__name__icontains=q)
        )
    all_statuses = VerificationStatus.objects.all()
    paginator = Paginator(qs.order_by('-creation_date'), 25)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Verifications', 'section': 'verifications',
        'page_obj': page, 'q': q, 'status_filter': status_filter,
        'verified_filter': verified_filter, 'all_statuses': all_statuses,
        'total_count': qs.count(),
    }
    return render(request, 'management/verification_list.html', context)


@staff_required
def verification_detail(request, verification_id):
    verification = get_object_or_404(
        Verification.objects.select_related('user', 'issuer_profile', 'status')
        .prefetch_related('certificate_relations__certificate'),
        id=verification_id,
    )
    all_statuses = VerificationStatus.objects.all()
    context = {
        'page_title': f'Verification #{verification.id}', 'section': 'verifications',
        'verification': verification, 'all_statuses': all_statuses,
        'certificates': [rel.certificate for rel in verification.certificate_relations.all()],
    }
    return render(request, 'management/verification_detail.html', context)


@staff_required
@require_POST
def verification_approve(request, verification_id):
    verification = get_object_or_404(Verification, id=verification_id)
    approved_status, _ = VerificationStatus.objects.get_or_create(
        slug='approved', defaults={'name': 'Aprobada'}
    )
    verification.status = approved_status
    verification.is_verified = True
    verification.verification_date = timezone.now()
    verification.save()
    messages.success(request, f'Verification for "{verification.issuer_profile.name}" approved.')
    return redirect('management_verification_detail', verification_id=verification_id)


@staff_required
@require_POST
def verification_reject(request, verification_id):
    verification = get_object_or_404(Verification, id=verification_id)
    rejected_status, _ = VerificationStatus.objects.get_or_create(
        slug='rejected', defaults={'name': 'Rechazada'}
    )
    verification.status = rejected_status
    verification.is_verified = False
    verification.save()
    messages.success(request, f'Verification for "{verification.issuer_profile.name}" rejected.')
    return redirect('management_verification_detail', verification_id=verification_id)


# ─── Blog ────────────────────────────────────────────────────────────────────

@staff_required
def blog_overview(request):
    posts = Post.objects.select_related('category').annotate(
        approved_comments=Count('comments', filter=Q(comments__is_approved=True)),
        total_comments=Count('comments'),
    ).order_by('-created_at')
    status_filter = request.GET.get('status', '')
    if status_filter:
        posts = posts.filter(status=status_filter)
    paginator = Paginator(posts, 20)
    page = paginator.get_page(request.GET.get('page'))
    pending_comments = PostComment.objects.filter(
        is_approved=False
    ).select_related('post').order_by('-created_at')[:20]
    # Newsletter was permanently removed (blog migration 0002); no stats here.
    context = {
        'page_title': 'Blog Overview', 'section': 'blog',
        'page_obj': page, 'status_filter': status_filter,
        'pending_comments': pending_comments,
    }
    return render(request, 'management/blog_overview.html', context)


# ─── Platform Settings (superuser only) ─────────────────────────────────────

@superuser_required
def platform_settings(request):
    from django.conf import settings as dj_settings
    safe_settings = {
        'DEBUG': dj_settings.DEBUG,
        'SITE_URL': getattr(dj_settings, 'SITE_URL', 'N/A'),
        'ALLOWED_HOSTS': dj_settings.ALLOWED_HOSTS,
        'LANGUAGE_CODE': dj_settings.LANGUAGE_CODE,
        'TIME_ZONE': dj_settings.TIME_ZONE,
        'EMAIL_BACKEND': dj_settings.EMAIL_BACKEND,
        'DATABASE_ENGINE': dj_settings.DATABASES['default']['ENGINE'],
        'DATABASE_NAME': str(dj_settings.DATABASES['default']['NAME']),
        'STATIC_URL': dj_settings.STATIC_URL,
        'MEDIA_URL': dj_settings.MEDIA_URL,
        'ACTIVATION_FEE': str(getattr(dj_settings, 'ACTIVATION_FEE', 'N/A')),
        'CERTIFICATE_EMISSION_FEE': str(getattr(dj_settings, 'CERTIFICATE_EMISSION_FEE', 'N/A')),
        'MERCADOPAGO_ENABLED': getattr(dj_settings, 'MERCADOPAGO_ENABLED', False),
        'MERCADOPAGO_PUBLIC_KEY': (
            dj_settings.MERCADOPAGO_PUBLIC_KEY[:12] + '***'
            if getattr(dj_settings, 'MERCADOPAGO_PUBLIC_KEY', None) else 'Not set'
        ),
        'ACCOUNT_EMAIL_VERIFICATION': getattr(dj_settings, 'ACCOUNT_EMAIL_VERIFICATION', 'N/A'),
        'INSTALLED_APPS': dj_settings.INSTALLED_APPS,
        'MIDDLEWARE': dj_settings.MIDDLEWARE,
    }
    context = {
        'page_title': 'Platform Settings', 'section': 'settings',
        'safe_settings': safe_settings,
    }
    return render(request, 'management/platform_settings.html', context)


@superuser_required
@require_POST
def save_settings(request):
    messages.info(request, 'To change settings that require a restart, use the .env editor.')
    return redirect('management_settings')


@superuser_required
def env_editor(request):
    from django.conf import settings as dj_settings
    env_path = dj_settings.BASE_DIR / '.env'
    env_content = ''
    env_exists = env_path.exists()
    if env_exists:
        env_content = env_path.read_text(encoding='utf-8')
    env_lines = []
    sensitive_keys = {
        'SECRET_KEY', 'MERCADOPAGO_ACCESS_TOKEN', 'MERCADOPAGO_PUBLIC_KEY',
        'GOOGLE_CLIENT_SECRET', 'LINKEDIN_CLIENT_SECRET',
        'EMAIL_HOST_PASSWORD', 'DATABASE_URL',
    }
    for line in env_content.splitlines():
        if '=' in line and not line.strip().startswith('#'):
            key, _, value = line.partition('=')
            key = key.strip()
            value = value.strip()
            is_sensitive = key in sensitive_keys
            env_lines.append({
                'key': key,
                'value': value if not is_sensitive else value[:8] + '••••••••',
                'is_sensitive': is_sensitive,
                'raw': line,
            })
        else:
            env_lines.append({'key': None, 'value': None, 'is_sensitive': False, 'raw': line})
    context = {
        'page_title': '.env Editor', 'section': 'settings',
        'env_lines': env_lines, 'env_content': env_content,
        'env_path': str(env_path), 'env_exists': env_exists,
    }
    return render(request, 'management/env_editor.html', context)


@superuser_required
@require_POST
def save_env(request):
    from django.conf import settings as dj_settings
    env_path = dj_settings.BASE_DIR / '.env'
    new_content = request.POST.get('env_content', '')
    if not new_content.strip():
        messages.error(request, 'Cannot save an empty .env file.')
        return redirect('management_env_editor')
    try:
        if env_path.exists():
            backup_path = dj_settings.BASE_DIR / '.env.backup'
            backup_path.write_text(env_path.read_text(encoding='utf-8'), encoding='utf-8')
        env_path.write_text(new_content, encoding='utf-8')
        messages.success(
            request, '.env file saved successfully. Restart the server to apply changes.'
        )
    except Exception as e:
        messages.error(request, f'Error saving .env file: {str(e)}')
    return redirect('management_env_editor')


# ─── Coupons ─────────────────────────────────────────────────────────────────

@staff_required
def coupon_list(request):
    qs = Coupon.objects.annotate(payment_count=Count('payments'))
    status_filter = request.GET.get('status', '')
    type_filter = request.GET.get('discount_type', '')
    public_filter = request.GET.get('public', '')
    q = request.GET.get('q', '').strip()
    now = timezone.now()

    if status_filter == 'active':
        qs = qs.filter(is_active=True)
    elif status_filter == 'inactive':
        qs = qs.filter(is_active=False)
    elif status_filter == 'expired':
        qs = qs.filter(valid_until__lt=now)
    elif status_filter == 'unlimited':
        qs = qs.filter(max_uses__isnull=True)

    if type_filter:
        qs = qs.filter(discount_type=type_filter)
    if public_filter == 'yes':
        qs = qs.filter(is_public=True)
    elif public_filter == 'no':
        qs = qs.filter(is_public=False)
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(description__icontains=q))

    sort = request.GET.get('sort', '-created_at')
    allowed_sorts = [
        'code', '-code', 'created_at', '-created_at',
        '-payment_count', 'valid_until', '-valid_until',
    ]
    if sort in allowed_sorts:
        qs = qs.order_by(sort)

    paginator = Paginator(qs, 30)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Coupons', 'section': 'coupons',
        'page_obj': page, 'q': q,
        'status_filter': status_filter, 'type_filter': type_filter,
        'public_filter': public_filter, 'sort': sort,
        'total_count': qs.count(), 'now': now,
    }
    return render(request, 'management/coupon_list.html', context)


@staff_required
def coupon_detail(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id)
    payments = Payment.objects.filter(coupon=coupon).select_related(
        'user', 'issuer_profile', 'status'
    ).order_by('-created_date')
    context = {
        'page_title': f'Coupon: {coupon.code}', 'section': 'coupons',
        'coupon': coupon,
        'payments': payments,
        'allowed_profiles': coupon.allowed_profiles.all(),
        'now': timezone.now(),
    }
    return render(request, 'management/coupon_detail.html', context)


@staff_required
def coupon_create(request):
    all_issuers = IssuerProfile.objects.filter(is_completed=True).order_by('name')
    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        description = request.POST.get('description', '').strip()
        discount_type = request.POST.get('discount_type', 'fixed')
        discount_value = request.POST.get('discount_value', '0')
        valid_from = request.POST.get('valid_from') or None
        valid_until = request.POST.get('valid_until') or None
        max_uses_raw = request.POST.get('max_uses', '').strip()
        max_uses = int(max_uses_raw) if max_uses_raw.isdigit() else None
        show_message = bool(request.POST.get('show_message'))
        message_text = request.POST.get('message_text', '').strip()
        message_color = request.POST.get('message_color', 'success')
        is_public = bool(request.POST.get('is_public'))
        is_active = bool(request.POST.get('is_active', True))
        allowed_ids = request.POST.getlist('allowed_profiles')

        if not code:
            messages.error(request, 'El código del cupón es requerido.')
        elif Coupon.objects.filter(code__iexact=code).exists():
            messages.error(request, f'Ya existe un cupón con el código "{code}".')
        else:
            try:
                from decimal import Decimal as D
                coupon = Coupon.objects.create(
                    code=code, description=description,
                    discount_type=discount_type,
                    discount_value=D(discount_value),
                    valid_from=valid_from or timezone.now(),
                    valid_until=valid_until or None,
                    max_uses=max_uses,
                    show_message=show_message,
                    message_text=message_text,
                    message_color=message_color,
                    is_public=is_public,
                    is_active=is_active,
                    created_by=request.user,
                )
                if allowed_ids:
                    coupon.allowed_profiles.set(
                        IssuerProfile.objects.filter(id__in=allowed_ids)
                    )
                messages.success(request, f'Coupon "{coupon.code}" created successfully.')
                return redirect('management_coupon_detail', coupon_id=coupon.id)
            except Exception as e:
                messages.error(request, f'Error creating coupon: {str(e)}')

    context = {
        'page_title': 'Create Coupon', 'section': 'coupons',
        'all_issuers': all_issuers,
        'color_choices': Coupon.COLOR_CHOICES,
        'discount_choices': Coupon.DISCOUNT_TYPE_CHOICES,
        'form_data': request.POST,
    }
    return render(request, 'management/coupon_form.html', context)


@staff_required
def coupon_edit(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id)
    all_issuers = IssuerProfile.objects.filter(is_completed=True).order_by('name')
    if request.method == 'POST':
        code = request.POST.get('code', '').strip().upper()
        description = request.POST.get('description', '').strip()
        discount_type = request.POST.get('discount_type', 'fixed')
        discount_value = request.POST.get('discount_value', '0')
        valid_from = request.POST.get('valid_from') or None
        valid_until = request.POST.get('valid_until') or None
        max_uses_raw = request.POST.get('max_uses', '').strip()
        max_uses = int(max_uses_raw) if max_uses_raw.isdigit() else None
        show_message = bool(request.POST.get('show_message'))
        message_text = request.POST.get('message_text', '').strip()
        message_color = request.POST.get('message_color', 'success')
        is_public = bool(request.POST.get('is_public'))
        is_active = bool(request.POST.get('is_active'))
        allowed_ids = request.POST.getlist('allowed_profiles')

        if not code:
            messages.error(request, 'El código del cupón es requerido.')
        elif Coupon.objects.filter(code__iexact=code).exclude(id=coupon.id).exists():
            messages.error(request, f'Ya existe otro cupón con el código "{code}".')
        else:
            try:
                from decimal import Decimal as D
                coupon.code = code
                coupon.description = description
                coupon.discount_type = discount_type
                coupon.discount_value = D(discount_value)
                coupon.valid_from = valid_from or timezone.now()
                coupon.valid_until = valid_until or None
                coupon.max_uses = max_uses
                coupon.show_message = show_message
                coupon.message_text = message_text
                coupon.message_color = message_color
                coupon.is_public = is_public
                coupon.is_active = is_active
                coupon.save()
                if allowed_ids:
                    coupon.allowed_profiles.set(
                        IssuerProfile.objects.filter(id__in=allowed_ids)
                    )
                else:
                    coupon.allowed_profiles.clear()
                messages.success(request, f'Coupon "{coupon.code}" updated successfully.')
                return redirect('management_coupon_detail', coupon_id=coupon.id)
            except Exception as e:
                messages.error(request, f'Error updating coupon: {str(e)}')

    context = {
        'page_title': f'Edit Coupon: {coupon.code}', 'section': 'coupons',
        'coupon': coupon, 'all_issuers': all_issuers,
        'color_choices': Coupon.COLOR_CHOICES,
        'discount_choices': Coupon.DISCOUNT_TYPE_CHOICES,
        'allowed_ids': list(coupon.allowed_profiles.values_list('id', flat=True)),
        'form_data': request.POST if request.method == 'POST' else None,
    }
    return render(request, 'management/coupon_form.html', context)


@staff_required
@require_POST
def coupon_toggle_active(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id)
    coupon.is_active = not coupon.is_active
    coupon.save()
    status = 'activated' if coupon.is_active else 'deactivated'
    messages.success(request, f'Coupon "{coupon.code}" has been {status}.')
    return redirect('management_coupon_detail', coupon_id=coupon_id)


# ─── User Permissions ────────────────────────────────────────────────────────

# Quick-grant permission sets per management section
SECTION_PERMS = {
    'issuers': ['profiles.view_issuerprofile', 'profiles.change_issuerprofile'],
    'recipients': ['profiles.view_recipientprofile', 'profiles.change_recipientprofile'],
    'certificates': ['certificates.view_certificate', 'certificates.change_certificate'],
    'payments': ['payments.view_payment', 'payments.change_payment'],
    'verifications': ['verifications.view_verification', 'verifications.change_verification'],
    'blog': [
        'blog.view_post', 'blog.change_post', 'blog.add_post',
        'blog.view_postcomment', 'blog.change_postcomment',
    ],
    'coupons': [
        'payments.view_coupon', 'payments.change_coupon',
        'payments.add_coupon', 'payments.delete_coupon',
    ],
}


def _resolve_perms(perm_strings):
    """Resolve 'app_label.codename' strings to Permission objects."""
    result = []
    for ps in perm_strings:
        app_label, codename = ps.split('.')
        try:
            result.append(Permission.objects.get(
                content_type__app_label=app_label, codename=codename
            ))
        except Permission.DoesNotExist:
            pass
    return result


@superuser_required
def user_list_for_permissions(request):
    qs = User.objects.all().order_by('username')
    q = request.GET.get('q', '').strip()
    if q:
        qs = qs.filter(
            Q(username__icontains=q) | Q(email__icontains=q) |
            Q(first_name__icontains=q) | Q(last_name__icontains=q)
        )
    paginator = Paginator(qs, 30)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'User Permissions', 'section': 'users',
        'page_obj': page, 'q': q, 'total_count': qs.count(),
    }
    return render(request, 'management/user_list_permissions.html', context)


@superuser_required
def user_permissions(request, user_id):
    target = get_object_or_404(User, id=user_id)
    action = request.POST.get('action') if request.method == 'POST' else None

    if action == 'set_staff':
        target.is_staff = bool(request.POST.get('is_staff'))
        target.is_superuser = bool(request.POST.get('is_superuser'))
        target.save()
        messages.success(request, f'Account flags updated for {target.username}.')
        return redirect('management_user_permissions', user_id=user_id)

    if action == 'set_permissions':
        selected_ids = request.POST.getlist('permissions')
        selected_perms = Permission.objects.filter(id__in=selected_ids)
        target.user_permissions.set(selected_perms)
        messages.success(request, f'Permissions updated for {target.username}.')
        return redirect('management_user_permissions', user_id=user_id)

    if action == 'add_management_access':
        section = request.POST.get('section', '')
        perm_strings = SECTION_PERMS.get(section, [])
        perms = _resolve_perms(perm_strings)
        existing = list(target.user_permissions.all())
        target.user_permissions.set(list(set(existing + perms)))
        messages.success(request, f'Quick grant "{section}" applied to {target.username}.')
        return redirect('management_user_permissions', user_id=user_id)

    if action == 'clear_permissions':
        target.user_permissions.clear()
        messages.success(request, f'All permissions cleared for {target.username}.')
        return redirect('management_user_permissions', user_id=user_id)

    # GET — build permissions grid grouped by app
    all_permissions = Permission.objects.select_related('content_type').order_by(
        'content_type__app_label', 'codename'
    )
    current_perm_ids = set(target.user_permissions.values_list('id', flat=True))

    from collections import defaultdict
    perms_by_app = defaultdict(list)
    for perm in all_permissions:
        perms_by_app[perm.content_type.app_label].append(perm)

    context = {
        'page_title': f'Permissions: {target.username}', 'section': 'users',
        'target': target,
        'perms_by_app': dict(sorted(perms_by_app.items())),
        'current_perm_ids': current_perm_ids,
        'section_keys': list(SECTION_PERMS.keys()),
    }
    return render(request, 'management/user_permissions.html', context)


# ─── Contact Requests ─────────────────────────────────────────────────────────

@staff_required
def contact_request_list(request):
    qs = ContactRequest.objects.all()
    is_read_filter = request.GET.get('is_read', '')
    request_type_filter = request.GET.get('request_type', '')
    q = request.GET.get('q', '').strip()

    if is_read_filter == 'yes':
        qs = qs.filter(is_read=True)
    elif is_read_filter == 'no':
        qs = qs.filter(is_read=False)
    if request_type_filter:
        qs = qs.filter(request_type=request_type_filter)
    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(email__icontains=q) |
            Q(company__icontains=q) | Q(message__icontains=q)
        )

    paginator = Paginator(qs.order_by('-created_at'), 25)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Contact Requests',
        'section': 'contact_requests',
        'page_obj': page,
        'q': q,
        'is_read_filter': is_read_filter,
        'request_type_filter': request_type_filter,
        'request_type_choices': ContactRequest.REQUEST_TYPE_CHOICES,
        'total_count': qs.count(),
        'unread_count': ContactRequest.objects.filter(is_read=False).count(),
    }
    return render(request, 'management/contact_request_list.html', context)


@staff_required
def contact_request_detail(request, contact_id):
    contact = get_object_or_404(ContactRequest, id=contact_id)
    contact.mark_as_read()
    context = {
        'page_title': f'Contact: {contact.name}',
        'section': 'contact_requests',
        'contact': contact,
    }
    return render(request, 'management/contact_request_detail.html', context)


@staff_required
@require_POST
def contact_request_mark_read(request, contact_id):
    contact = get_object_or_404(ContactRequest, id=contact_id)
    contact.mark_as_read()
    return JsonResponse({'success': True, 'is_read': contact.is_read})


# ─── Issuer Custom Pricing ────────────────────────────────────────────────────

@staff_required
def issuer_pricing_list(request):
    pricings = IssuerPricing.objects.select_related(
        'issuer_profile', 'created_by'
    ).order_by('-created_at')
    context = {
        'page_title': 'Custom Issuer Pricing',
        'section': 'issuer_pricing',
        'pricings': pricings,
    }
    return render(request, 'management/issuer_pricing_list.html', context)


@staff_required
def issuer_pricing_edit(request, issuer_id):
    issuer = get_object_or_404(IssuerProfile, id=issuer_id)
    pricing, created = IssuerPricing.objects.get_or_create(
        issuer_profile=issuer,
        defaults={'created_by': request.user}
    )

    if request.method == 'POST':
        price_raw = request.POST.get('certificate_price', '').strip()
        notes = request.POST.get('notes', '').strip()

        if price_raw == '':
            pricing.certificate_price = None
        else:
            try:
                pricing.certificate_price = Decimal(price_raw)
            except Exception:
                messages.error(request, 'Precio inválido. Ingresa un número válido o déjalo vacío para usar el precio por defecto.')
                return redirect('management_issuer_pricing_edit', issuer_id=issuer_id)

        pricing.notes = notes
        pricing.save()
        messages.success(
            request,
            f'Precio personalizado actualizado para {issuer.name}. '
            f'Precio efectivo: ${pricing.get_certificate_price()} MXN/cert.'
        )
        return redirect('management_issuer_detail', issuer_id=issuer_id)

    from django.conf import settings as dj_settings
    context = {
        'page_title': f'Custom Pricing: {issuer.name}',
        'section': 'issuer_pricing',
        'issuer': issuer,
        'pricing': pricing,
        'default_price': getattr(dj_settings, 'CERTIFICATE_EMISSION_FEE', Decimal('35.00')),
    }
    return render(request, 'management/issuer_pricing_edit.html', context)


# ─── Digitization Management ──────────────────────────────────────────────────

@staff_required
def digitization_cert_list(request):
    qs = DigitizedCertificate.objects.select_related(
        'user', 'recipient_profile', 'payment', 'payment__order_type'
    )
    review_filter = request.GET.get('review_status', '')
    published_filter = request.GET.get('is_published', '')
    q = request.GET.get('q', '').strip()

    if review_filter:
        qs = qs.filter(review_status=review_filter)
    if published_filter == 'yes':
        qs = qs.filter(is_published=True)
    elif published_filter == 'no':
        qs = qs.filter(is_published=False)
    if q:
        qs = qs.filter(
            Q(title__icontains=q) | Q(issuer_name__icontains=q) |
            Q(user__email__icontains=q) | Q(contact_email__icontains=q)
        )

    paginator = Paginator(qs.order_by('-created_at'), 25)
    page = paginator.get_page(request.GET.get('page'))
    context = {
        'page_title': 'Digitized Certificates',
        'section': 'digitization',
        'page_obj': page,
        'q': q,
        'review_filter': review_filter,
        'published_filter': published_filter,
        'review_choices': DigitizedCertificate.REVIEW_STATUS_CHOICES,
        'total_count': qs.count(),
        'pending_review_count': DigitizedCertificate.objects.filter(
            review_status='pending_review', is_published=True
        ).count(),
    }
    return render(request, 'management/digitization_list.html', context)


@staff_required
def digitization_cert_detail(request, cert_id):
    cert = get_object_or_404(
        DigitizedCertificate.objects.select_related(
            'user', 'recipient_profile', 'payment', 'payment__order_type'
        ),
        id=cert_id,
    )

    if request.method == 'POST':
        review_status = request.POST.get('review_status', '')
        staff_notes = request.POST.get('staff_notes', '').strip()
        valid_statuses = [c[0] for c in DigitizedCertificate.REVIEW_STATUS_CHOICES]
        if review_status in valid_statuses:
            cert.review_status = review_status
        cert.staff_notes = staff_notes
        cert.save(update_fields=['review_status', 'staff_notes'])
        messages.success(request, 'Certificate review status updated.')
        return redirect('management_digitization_cert_detail', cert_id=cert_id)

    context = {
        'page_title': f'Digitized Cert #{cert.id}',
        'section': 'digitization',
        'cert': cert,
        'review_choices': DigitizedCertificate.REVIEW_STATUS_CHOICES,
    }
    return render(request, 'management/digitization_cert_detail.html', context)
