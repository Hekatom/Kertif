# digitization/views.py
import uuid
import json
import logging
from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.http import require_POST, require_http_methods
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext
from django.db import transaction
from django.conf import settings

from .models import DigitizedCertificate, DigitizationPayment, DigitizationOrderType
from payments.models import PaymentStatus, PaymentMethod
from payments.services import MercadoPagoService
from profiles.models import RecipientProfile
from base.models import Country

logger = logging.getLogger('payments')

INDIVIDUAL_SLUG = 'individual'
BUNDLE_SLUG = 'bundle'


def _get_recipient(request):
    """Returns RecipientProfile or None."""
    try:
        return request.user.recipient_profile
    except RecipientProfile.DoesNotExist:
        return None


# ─── Upload views ─────────────────────────────────────────────────────────────

@login_required
def digitization_upload(request, order_type_slug=INDIVIDUAL_SLUG):
    """
    GET:  Show upload form for individual cert or bundle (10 certs).
    POST: Save DigitizedCertificate records and redirect to checkout.
    """
    recipient = _get_recipient(request)
    if not recipient:
        messages.error(request, gettext('You need to complete your profile before continuing.'))
        return redirect('profile_completion')

    order_type = get_object_or_404(DigitizationOrderType, slug=order_type_slug, is_active=True)
    max_items = order_type.max_items

    # Build context shared between GET and error renders
    all_countries = Country.objects.all().order_by('name')
    phone_rel = recipient.phone_number_relations.select_related(
        'phone_number__country'
    ).first()
    recipient_phone = {
        'country_id': phone_rel.phone_number.country.id if phone_rel else None,
        'phone_code': phone_rel.phone_number.country.get_phone_code_display() if phone_rel else '',
        'phone_number': phone_rel.phone_number.phone_number if phone_rel else '',
    }

    context_base = {
        'page_title': gettext('Digitize Certificate') if order_type_slug == INDIVIDUAL_SLUG else gettext('Bundle of 10 Certificates'),
    }

    if request.method == 'POST':
        titles = request.POST.getlist('title')
        issuer_names = request.POST.getlist('issuer_name')
        issue_dates = request.POST.getlist('issue_date')
        expiration_dates = request.POST.getlist('expiration_date')
        descriptions = request.POST.getlist('description')
        contact_email = request.POST.get('contact_email', request.user.email)

        # Combine country phone code + number into a single stored string
        phone_code = request.POST.get('contact_phone_code', '').strip()
        phone_number_raw = request.POST.get('contact_phone_number', '').strip()
        contact_phone = f"{phone_code} {phone_number_raw}".strip() if phone_number_raw else ''

        files = request.FILES.getlist('file')

        def _error_render(msg):
            messages.error(request, msg)
            return render(request, 'digitization/upload.html', {
                'page_title': context_base['page_title'],
                'order_type': order_type,
                'max_items': max_items,
                'cert_range': range(max_items),
                'recipient': recipient,
                'all_countries': all_countries,
                'recipient_phone': recipient_phone,
            })

        if not titles or not files:
            return _error_render(gettext('You must provide at least one certificate.'))
        if len(titles) != len(files):
            return _error_render(gettext('The number of files must match the number of certificates.'))
        if order_type_slug == BUNDLE_SLUG and len(files) != max_items:
            return _error_render(
                gettext('The bundle includes exactly %(max)s certificates. You uploaded %(count)s.')
                % {'max': max_items, 'count': len(files)}
            )

        def _safe_date(values, idx):
            # parse_date returns None for malformed input instead of raising — avoids a 500
            # on tampered/invalid date strings reaching the DateField.
            if idx < len(values) and values[idx]:
                return parse_date(values[idx])
            return None

        created_ids = []
        for i, (title, f) in enumerate(zip(titles, files)):
            cert = DigitizedCertificate.objects.create(
                user=request.user,
                recipient_profile=recipient,
                title=title.strip(),
                issuer_name=(issuer_names[i] if i < len(issuer_names) else '').strip(),
                issue_date=_safe_date(issue_dates, i),
                expiration_date=_safe_date(expiration_dates, i),
                description=descriptions[i] if i < len(descriptions) else '',
                contact_email=contact_email,
                contact_phone=contact_phone,
                file=f,
                is_published=False,
            )
            created_ids.append(str(cert.id))

        # Store pending cert IDs in session for checkout
        request.session['pending_digitization_ids'] = created_ids
        request.session['pending_digitization_order_type'] = order_type_slug
        return redirect('digitization_checkout')

    context = {
        **context_base,
        'order_type': order_type,
        'max_items': max_items,
        'cert_range': range(max_items),
        'recipient': recipient,
        'all_countries': all_countries,
        'recipient_phone': recipient_phone,
    }
    return render(request, 'digitization/upload.html', context)


# ─── Checkout ─────────────────────────────────────────────────────────────────

@login_required
def digitization_checkout(request):
    """
    Checkout page for digitization orders.
    Creates a DigitizationPayment record and shows the MercadoPago Brick.
    """
    recipient = _get_recipient(request)
    if not recipient:
        return redirect('profile_completion')

    pending_ids = request.session.get('pending_digitization_ids', [])
    order_type_slug = request.session.get('pending_digitization_order_type', INDIVIDUAL_SLUG)

    if not pending_ids:
        messages.warning(request, gettext('You have no certificates pending payment.'))
        return redirect('digitization_upload')

    certs = DigitizedCertificate.objects.filter(
        id__in=pending_ids,
        user=request.user,
        is_published=False,
        payment__isnull=True,
    )
    if not certs.exists():
        messages.error(request, gettext('The certificates have already been processed or are not valid.'))
        request.session.pop('pending_digitization_ids', None)
        return redirect('digitization_list')

    order_type = get_object_or_404(DigitizationOrderType, slug=order_type_slug, is_active=True)
    total = order_type.price

    payment_method, _ = PaymentMethod.objects.get_or_create(
        slug='mercadopago', defaults={'name': 'MercadoPago', 'is_active': True}
    )
    pending_status, _ = PaymentStatus.objects.get_or_create(
        slug='pending', defaults={'name': 'Pendiente'}
    )

    idempotency_key = DigitizationPayment.generate_idempotency_key(request.user.id)
    cart_snapshot = {
        'order_type': order_type_slug,
        'items': [
            {'id': str(c.id), 'title': c.title, 'issuer_name': c.issuer_name}
            for c in certs
        ],
        'total': float(total),
        'timestamp': timezone.now().isoformat(),
    }

    payment = DigitizationPayment.objects.create(
        user=request.user,
        recipient_profile=recipient,
        order_type=order_type,
        cart_snapshot=cart_snapshot,
        subtotal=total,
        total=total,
        status=pending_status,
        payment_method=payment_method,
        idempotency_key=idempotency_key,
        metadata={'user_email': request.user.email},
    )

    # Link certs to this payment
    certs.update(payment=payment)

    context = {
        'page_title': gettext('Checkout — Digitization'),
        'recipient': recipient,
        'payment': payment,
        'certs': certs,
        'order_type': order_type,
        'amount': float(total),
    }
    return render(request, 'digitization/checkout.html', context)


# ─── MercadoPago Brick endpoint ───────────────────────────────────────────────

@csrf_exempt
@require_http_methods(["POST"])
def digitization_process_order(request):
    """Receives Card Payment Brick data and processes the digitization payment."""
    try:
        data = json.loads(request.body)
        external_reference = data.get('external_reference')
        if not external_reference:
            return JsonResponse({'status': 'error', 'message': 'external_reference requerido'}, status=400)

        payment = get_object_or_404(DigitizationPayment, id=external_reference)

        mp_service = MercadoPagoService()
        order_data = {
            'type': data.get('type', 'online'),
            'processing_mode': data.get('processing_mode', 'automatic'),
            'total_amount': data.get('total_amount'),
            'external_reference': str(payment.id),
            'payer': data.get('payer'),
            'transactions': data.get('transactions'),
            'idempotency_key': payment.idempotency_key,
        }

        mp_response = mp_service.create_order(order_data)

        if mp_response['status'] in [200, 201]:
            order_info = mp_response['response']
            payment.order_id = order_info.get('id')
            payment.save(update_fields=['order_id'])

            payments_list = order_info.get('transactions', {}).get('payments', [])
            if payments_list:
                payment.payment_id = str(payments_list[0].get('id', ''))
                payment.save(update_fields=['payment_id'])

            if order_info.get('status') == 'processed':
                _process_approved_digitization(payment)
                return JsonResponse({
                    'status': 'success',
                    'redirect_url': f'/digitization/success/{payment.id}/',
                })
            elif order_info.get('status') == 'rejected':
                rejected_status = PaymentStatus.objects.get(slug='rejected')
                payment.status = rejected_status
                payment.save(update_fields=['status'])
                return JsonResponse({
                    'status': 'error',
                    'redirect_url': f'/digitization/failure/{payment.id}/',
                })
            return JsonResponse({
                'status': 'pending',
                'redirect_url': f'/digitization/pending/{payment.id}/',
            })

        error_msg = mp_response.get('response', {}).get('message', gettext('Unknown error'))
        return JsonResponse({'status': 'error', 'message': error_msg}, status=400)

    except Exception as e:
        logger.error(f"Error processing digitization order: {e}", exc_info=True)
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


def _process_approved_digitization(payment: DigitizationPayment):
    """Idempotent approval handler for digitization payments."""
    if payment.status.slug == 'approved':
        return

    with transaction.atomic():
        approved_status, _ = PaymentStatus.objects.get_or_create(
            slug='approved', defaults={'name': 'Aprobado'}
        )
        payment.status = approved_status
        payment.paid_at = timezone.now()
        payment.save(update_fields=['status', 'paid_at'])

        for cert in payment.certificates.select_for_update():
            cert.publish()

        logger.info(
            f"Digitization payment {payment.id} approved — "
            f"{payment.certificates.count()} cert(s) published."
        )


# ─── Webhook ─────────────────────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(["POST", "GET"])
def digitization_webhook(request):
    if request.method == 'GET':
        return JsonResponse({'status': 'ok'})
    try:
        data = json.loads(request.body)
        mp_service = MercadoPagoService()
        processed = mp_service.process_webhook(data)

        if processed.get('type') == 'payment':
            payment_data = processed.get('data', {})
            external_reference = payment_data.get('external_reference')
            if external_reference:
                try:
                    payment = DigitizationPayment.objects.select_for_update().get(
                        id=external_reference
                    )
                    if payment_data.get('status') == 'approved':
                        with transaction.atomic():
                            _process_approved_digitization(payment)
                    elif payment_data.get('status') == 'rejected':
                        rejected_status = PaymentStatus.objects.get(slug='rejected')
                        payment.status = rejected_status
                        payment.save(update_fields=['status'])
                except DigitizationPayment.DoesNotExist:
                    logger.warning(f"DigitizationPayment not found: {external_reference}")
        from django.http import HttpResponse
        return HttpResponse(status=200)
    except Exception as e:
        logger.error(f"Digitization webhook error: {e}")
        from django.http import HttpResponse
        return HttpResponse(status=500)


# ─── Status pages ─────────────────────────────────────────────────────────────

@login_required
def digitization_success(request, payment_id):
    payment = get_object_or_404(DigitizationPayment, id=payment_id, user=request.user)
    request.session.pop('pending_digitization_ids', None)
    request.session.pop('pending_digitization_order_type', None)
    return render(request, 'digitization/success.html', {
        'page_title': gettext('Successful Digitization'),
        'payment': payment,
        'certs': payment.certificates.all(),
    })


@login_required
def digitization_failure(request, payment_id):
    payment = get_object_or_404(DigitizationPayment, id=payment_id, user=request.user)
    return render(request, 'digitization/failure.html', {
        'page_title': gettext('Payment Error'),
        'payment': payment,
    })


@login_required
def digitization_pending(request, payment_id):
    payment = get_object_or_404(DigitizationPayment, id=payment_id, user=request.user)
    return render(request, 'digitization/pending.html', {
        'page_title': gettext('Pending Payment'),
        'payment': payment,
    })


# ─── Recipient list ───────────────────────────────────────────────────────────

@login_required
def digitization_list(request):
    """List all digitized certificates for the logged-in recipient."""
    recipient = _get_recipient(request)
    if not recipient:
        return redirect('profile_completion')

    certs = DigitizedCertificate.objects.filter(
        user=request.user, is_published=True
    ).select_related('payment', 'payment__order_type')

    return render(request, 'digitization/list.html', {
        'page_title': gettext('My Digitized Certificates'),
        'certs': certs,
        'recipient': recipient,
    })


@login_required
def digitization_detail(request, cert_id):
    """Detail view of a digitized certificate (owner only)."""
    cert = get_object_or_404(
        DigitizedCertificate, id=cert_id, user=request.user
    )
    return render(request, 'digitization/detail.html', {
        'page_title': cert.title,
        'cert': cert,
    })


def digitization_public_detail(request, cert_id):
    """Public view of a published digitized certificate."""
    cert = get_object_or_404(DigitizedCertificate, id=cert_id, is_published=True)
    return render(request, 'digitization/public_detail.html', {
        'page_title': cert.title,
        'cert': cert,
    })
