# payments/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from django.utils import timezone
from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext
from decimal import Decimal
import json
import uuid
import logging

from .models import Payment, PaymentStatus, PaymentMethod, Transaction, Coupon
from .services import MercadoPagoService
from cart.models import Cart
from profiles.models import IssuerProfile
from certificates.models import CertificateStatus

logger = logging.getLogger(__name__)


# ─── Checkout ─────────────────────────────────────────────────────────────────

@login_required
def checkout(request):
    """Checkout view with Card Payment Brick and coupon support.
    When total == 0 (full coupon discount) the Brick is hidden and a free-order
    button is shown instead, since MercadoPago rejects $0 payments.
    """
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')

    try:
        cart = Cart.objects.get(user=request.user, issuer_profile=issuer)
    except Cart.DoesNotExist:
        messages.warning(request, gettext('Your cart is empty.'))
        return redirect('cart')

    if cart.get_items_count() == 0:
        messages.warning(request, gettext('Your cart is empty.'))
        return redirect('cart')

    # ── Coupon resolution from session ────────────────────────────────────────
    applied_coupon = None
    discount_amount = Decimal('0.00')
    coupon_error = None
    subtotal = cart.get_total()

    code_in_session = request.session.get('applied_coupon_code')
    if code_in_session:
        try:
            applied_coupon = Coupon.objects.get(code__iexact=code_in_session)
            valid, err_msg = applied_coupon.is_valid(issuer_profile=issuer)
            if valid:
                discount_amount = applied_coupon.calculate_discount(subtotal)
            else:
                coupon_error = err_msg
                applied_coupon = None
                request.session.pop('applied_coupon_code', None)
        except Coupon.DoesNotExist:
            request.session.pop('applied_coupon_code', None)

    total = max(subtotal - discount_amount, Decimal('0.00'))
    is_free = (total == Decimal('0.00'))

    try:
        with transaction.atomic():
            cart_items_data = []
            for item in cart.items.all():
                item_data = {
                    'type': item.item_type.slug,
                    'description': item.get_description(),
                    'quantity': item.quantity,
                    'unit_price': float(
                        item.activation_price if item.is_activation_fee else item.certificate_price
                    ),
                    'subtotal': float(item.get_subtotal()),
                }
                if item.certificate:
                    item_data['certificate_id'] = item.certificate.id
                cart_items_data.append(item_data)

            cart_snapshot = {
                'items': cart_items_data,
                'subtotal': float(subtotal),
                'discount_amount': float(discount_amount),
                'total': float(total),
                'timestamp': timezone.now().isoformat(),
            }

            payment_method, _ = PaymentMethod.objects.get_or_create(
                slug='mercadopago', defaults={'name': 'MercadoPago', 'is_active': True}
            )
            pending_status, _ = PaymentStatus.objects.get_or_create(
                slug='pending', defaults={'name': 'Pendiente'}
            )
            idempotency_key = f"{request.user.id}-{uuid.uuid4()}"

            payment = Payment.objects.create(
                user=request.user,
                issuer_profile=issuer,
                cart_snapshot=cart_snapshot,
                subtotal=subtotal,
                tax=Decimal('0.00'),
                total=total,
                status=pending_status,
                payment_method=payment_method,
                includes_activation_fee=cart.has_activation_fee(),
                certificates_count=cart.get_certificates_count(),
                idempotency_key=idempotency_key,
                coupon=applied_coupon,
                coupon_code=applied_coupon.code if applied_coupon else '',
                discount_amount=discount_amount,
                metadata={
                    'user_email': request.user.email,
                    'issuer_name': issuer.name,
                    'is_free_order': is_free,
                },
            )

            # Create explicit FK between this payment and each certificate it covers
            from .models import PaymentCertificateRel
            from certificates.models import Certificate as Cert
            for item in cart.items.filter(item_type__slug='certificate_emission'):
                if item.certificate_id:
                    PaymentCertificateRel.objects.get_or_create(
                        payment=payment,
                        certificate_id=item.certificate_id,
                        defaults={'amount': item.certificate_price or Decimal('0.00')},
                    )

            logger.info(
                f"Checkout iniciado - Payment ID: {payment.id} | "
                f"total: {total} | is_free: {is_free}"
            )

            context = {
                'page_title': gettext('Checkout'),
                'issuer': issuer,
                'cart': cart,
                'payment': payment,
                'amount': float(total),
                'subtotal': subtotal,
                'discount_amount': discount_amount,
                'applied_coupon': applied_coupon,
                'coupon_error': coupon_error,
                'is_free': is_free,   # ← new: template hides Brick when True
            }
            return render(request, 'payments/checkout.html', context)

    except Exception as e:
        logger.error(f"Error en checkout: {str(e)}", exc_info=True)
        messages.error(request, gettext('Error processing checkout: %(error)s') % {'error': str(e)})
        return redirect('cart')


# ─── Coupon AJAX endpoints ────────────────────────────────────────────────────

@login_required
@require_POST
def apply_coupon(request):
    """AJAX: validate and store a coupon code in the session."""
    try:
        data = json.loads(request.body)
        code = data.get('code', '').strip().upper()
    except (json.JSONDecodeError, AttributeError):
        code = request.POST.get('code', '').strip().upper()

    if not code:
        return JsonResponse({'valid': False, 'error': gettext('Enter a coupon code.')})

    try:
        coupon = Coupon.objects.get(code__iexact=code)
    except Coupon.DoesNotExist:
        return JsonResponse({'valid': False, 'error': gettext('Coupon not found.')})

    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        return JsonResponse({'valid': False, 'error': gettext('You do not have an issuer profile.')})

    valid, error = coupon.is_valid(issuer_profile=issuer)
    if not valid:
        return JsonResponse({'valid': False, 'error': error})

    try:
        cart = Cart.objects.get(user=request.user, issuer_profile=issuer)
        subtotal = cart.get_total()
    except Cart.DoesNotExist:
        subtotal = Decimal('0.00')

    discount = coupon.calculate_discount(subtotal)
    new_total = max(subtotal - discount, Decimal('0.00'))
    request.session['applied_coupon_code'] = coupon.code

    uses_remaining = coupon.uses_remaining()
    return JsonResponse({
        'valid': True,
        'code': coupon.code,
        'discount_display': coupon.get_discount_display(),
        'discount_amount': float(discount),
        'new_total': float(new_total),
        'validity': coupon.get_validity_string(),
        'uses_remaining': uses_remaining,
        'show_message': coupon.show_message,
        'message_text': coupon.message_text if coupon.show_message else '',
        'message_color': coupon.message_color if coupon.show_message else 'success',
    })


@login_required
@require_POST
def remove_coupon(request):
    """AJAX: remove the coupon from session."""
    request.session.pop('applied_coupon_code', None)
    return JsonResponse({'removed': True})


# ─── Process free order (total == $0) ────────────────────────────────────────

@login_required
@require_POST
def process_free_order(request):
    """Handle orders whose total is $0 after coupon discount.
    No MercadoPago call is needed; we directly call process_approved_payment().
    """
    payment_id = request.POST.get('payment_id')
    if not payment_id:
        logger.error("process_free_order called without payment_id")
        messages.error(request, gettext('Invalid payment reference.'))
        return redirect('cart')

    payment = get_object_or_404(Payment, id=payment_id, user=request.user)

    if payment.total != Decimal('0.00'):
        logger.warning(
            f"process_free_order called for payment {payment.id} "
            f"with non-zero total {payment.total}"
        )
        messages.error(request, gettext('This order requires payment. Use the card form.'))
        return redirect('checkout')

    if payment.status.slug == 'approved':
        logger.info(f"process_free_order: payment {payment.id} already approved, redirecting")
        request.session.pop('applied_coupon_code', None)
        return redirect('payment_success', payment_id=payment.id)

    logger.info(f"process_free_order: processing free payment {payment.id}")
    process_approved_payment(payment)
    request.session.pop('applied_coupon_code', None)
    messages.success(request, gettext('Your order has been processed successfully!'))
    return redirect('payment_success', payment_id=payment.id)


# ─── Process order (MercadoPago Brick) ────────────────────────────────────────

@csrf_exempt
@require_http_methods(["POST"])
def process_order(request):
    """Endpoint that receives data from Card Payment Brick."""
    try:
        data = json.loads(request.body)
        logger.info(f"Datos recibidos del Brick: {data}")

        external_reference = data.get('external_reference')
        if not external_reference:
            return JsonResponse(
                {'status': 'error', 'message': 'external_reference no proporcionado'}, status=400
            )

        payment = get_object_or_404(Payment, id=external_reference)
        base_url = settings.SITE_URL.rstrip('/')

        mp_service = MercadoPagoService()
        # A FRESH idempotency key per attempt. Reusing payment.idempotency_key made
        # MercadoPago return HTTP 409 (idempotency conflict) on any retry — e.g. trying a
        # second card after a decline — which hid the real rejection reason. external_reference
        # (payment.id) still ties attempts together, and process_approved_payment is idempotent.
        attempt_key = f"{payment.id}-{uuid.uuid4().hex}"
        order_data = {
            'type': data.get('type', 'online'),
            'processing_mode': data.get('processing_mode', 'automatic'),
            'total_amount': data.get('total_amount'),
            'external_reference': str(payment.id),
            'payer': data.get('payer'),
            'transactions': data.get('transactions'),
            'idempotency_key': attempt_key,
        }

        logger.info(f"Creando order en MercadoPago: {order_data}")
        mp_response = mp_service.create_order(order_data)
        logger.info(f"Respuesta de MercadoPago: {mp_response}")

        from .mp_errors import (
            friendly_message, generic_message, extract_payment_result, classify,
            extract_error_detail,
        )

        if mp_response['status'] in [200, 201]:
            order_info = mp_response['response']
            payment.order_id = order_info.get('id')
            payment.save(update_fields=['order_id'])

            transactions_mp = order_info.get('transactions', {}) or {}
            payments_list = transactions_mp.get('payments', []) or []
            if payments_list:
                payment_info = payments_list[0]
                payment.payment_id = payment_info.get('id')
                payment.save(update_fields=['payment_id'])
                Transaction.objects.create(
                    payment=payment,
                    transaction_type='charge',
                    amount=Decimal(str(payment_info.get('amount', payment.total))),
                    status=payment_info.get('status', 'pending'),
                    external_id=str(payment_info.get('id', '')),
                    raw_response=payment_info,
                )

            # The rejection reason lives at the payment level (order level is a roll-up).
            mp_status, status_detail = extract_payment_result(order_info)
            outcome = classify(mp_status)
            # Everything the frontend needs for console debugging.
            debug = {
                'order_id': payment.order_id,
                'payment_id': payment.payment_id,
                'mp_status': mp_status,
                'status_detail': status_detail,
                'outcome': outcome,
            }
            logger.info("MP order %s -> %s", payment.id, debug)

            if outcome == 'approved':
                process_approved_payment(payment)
                return JsonResponse({
                    'status': 'success',
                    'message': gettext('Payment processed successfully'),
                    'payment_status': 'approved',
                    'status_detail': status_detail,
                    'redirect_url': f'/payments/success/{payment.id}/',
                    'debug': debug,
                })
            elif outcome == 'rejected':
                rejected_status, _ = PaymentStatus.objects.get_or_create(
                    slug='rejected', defaults={'name': 'Rejected'})
                payment.status = rejected_status
                payment.save(update_fields=['status'])
                # No redirect_url: the frontend shows the reason as a banner so the buyer
                # can fix the card data and retry without leaving the checkout.
                return JsonResponse({
                    'status': 'error',
                    'message': friendly_message(status_detail),
                    'payment_status': 'rejected',
                    'status_detail': status_detail,
                    'failure_url': f'/payments/failure/{payment.id}/',
                    'debug': debug,
                })
            else:
                return JsonResponse({
                    'status': 'pending',
                    'message': gettext('We are processing your payment. You can check the status in your Payment History.'),
                    'payment_status': 'pending',
                    'status_detail': status_detail,
                    'redirect_url': f'/payments/pending/{payment.id}/',
                    'debug': debug,
                })
        else:
            mp_body = mp_response.get('response', {}) or {}
            # Some declines arrive as 4xx with the reason nested in the body — surface it.
            detail = extract_error_detail(mp_body)
            message = friendly_message(detail) if detail else generic_message()
            logger.error("MercadoPago API error (HTTP %s) detail=%s body=%s",
                         mp_response.get('status'), detail, mp_body)
            return JsonResponse({
                'status': 'error',
                'message': message,
                'payment_status': 'error',
                'status_detail': detail or 'api_error',
                'debug': {'http_status': mp_response.get('status'), 'status_detail': detail, 'mp_body': mp_body},
            }, status=400)

    except Exception as e:
        logger.error(f"Error al procesar order: {str(e)}", exc_info=True)
        return JsonResponse({'status': 'error', 'message': str(e)}, status=500)


def process_approved_payment(payment: Payment):
    """
    Idempotent handler for approved payments.
    Activates issuer, marks certificates active, increments coupon counter, clears cart.
    """
    if payment.status.slug == 'approved':
        logger.info(f"Payment {payment.id} ya fue procesado, saltando")
        return

    with transaction.atomic():
        approved_status = PaymentStatus.objects.get(slug='approved')
        payment.status = approved_status
        payment.paid_date = timezone.now()
        payment.save()

        if payment.includes_activation_fee:
            payment.issuer_profile.is_active = True
            payment.issuer_profile.save()
            logger.info(f"Cuenta activada para user {payment.user.id}")

        active_status, _ = CertificateStatus.objects.get_or_create(name='Active')

        for item_data in payment.cart_snapshot['items']:
            if 'certificate_id' in item_data:
                from certificates.models import Certificate
                try:
                    cert = Certificate.objects.select_for_update().get(
                        id=item_data['certificate_id']
                    )
                    if cert.status is None or cert.status.name != 'Active':
                        cert.status = active_status
                        cert.save()
                        logger.info(f"Certificado {cert.id} activado")
                    else:
                        logger.info(f"Certificado {cert.id} ya está activo, saltando")

                    # Open Badges: a paid regular certificate auto-gets its badge on activation.
                    try:
                        from openbadges.hooks import on_certificate_activated
                        on_certificate_activated(cert)
                    except Exception:
                        logger.error("OB auto-generation failed for cert %s", cert.id, exc_info=True)
                except Certificate.DoesNotExist:
                    logger.warning(f"Certificate {item_data['certificate_id']} no encontrado")
                except Exception as e:
                    logger.error(
                        f"Error al activar certificado {item_data.get('certificate_id')}: {str(e)}"
                    )

        # Increment coupon usage counter atomically
        if payment.coupon_id:
            Coupon.objects.filter(id=payment.coupon_id).update(times_used=F('times_used') + 1)
            logger.info(f"Coupon {payment.coupon_id} usage incremented")

        # Supersede other pending payments that cover the same items
        _supersede_duplicate_payments(payment)

        try:
            cart = Cart.objects.get(user=payment.user)
            cart.clear()
            logger.info(f"Carrito vaciado para user {payment.user.id}")
        except Cart.DoesNotExist:
            pass


def _supersede_duplicate_payments(approved_payment: Payment):
    """Marks other pending payments for the same certificates/activation as superseded.
    Called after a payment is approved. Idempotent.
    """
    try:
        superseded_status, _ = PaymentStatus.objects.get_or_create(
            slug='superseded', defaults={'name': 'Reemplazado'}
        )
        pending_status = PaymentStatus.objects.filter(slug='pending').first()
        if not pending_status:
            return

        # Certificates covered by this payment
        cert_ids = list(
            approved_payment.certificate_rels.values_list('certificate_id', flat=True)
        )

        duplicates = Payment.objects.filter(
            status=pending_status,
            user=approved_payment.user,
        ).exclude(id=approved_payment.id)

        to_supersede = []

        # Payments covering any of the same certificates
        if cert_ids:
            dup_for_certs = duplicates.filter(
                certificate_rels__certificate_id__in=cert_ids
            ).distinct()
            to_supersede.extend(dup_for_certs)

        # Payments for the same activation fee (same issuer)
        if approved_payment.includes_activation_fee:
            dup_for_activation = duplicates.filter(
                includes_activation_fee=True,
                issuer_profile=approved_payment.issuer_profile,
            ).distinct()
            to_supersede.extend(dup_for_activation)

        seen = set()
        for dup in to_supersede:
            if dup.id not in seen:
                seen.add(dup.id)
                dup.status = superseded_status
                dup.superseded_by = approved_payment
                dup.save(update_fields=['status', 'superseded_by'])
                logger.info(
                    f"Payment {dup.id} superseded by Payment {approved_payment.id}"
                )
    except Exception as e:
        logger.error(f"Error in _supersede_duplicate_payments: {e}")


# ─── Success / Failure / Pending ─────────────────────────────────────────────

@login_required
def payment_success(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    request.session.pop('applied_coupon_code', None)
    context = {
        'page_title': gettext('Successful Payment'),
        'issuer': request.user.issuer_profile,
        'payment': payment,
    }
    return render(request, 'payments/payment_success.html', context)


@login_required
def payment_failure(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    context = {
        'page_title': gettext('Failed Payment'),
        'issuer': request.user.issuer_profile,
        'payment': payment,
    }
    return render(request, 'payments/payment_failure.html', context)


@login_required
def payment_pending(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    context = {
        'page_title': gettext('Pending Payment'),
        'issuer': request.user.issuer_profile,
        'payment': payment,
    }
    return render(request, 'payments/payment_pending.html', context)


# ─── Webhook ─────────────────────────────────────────────────────────────────

@csrf_exempt
@require_http_methods(["POST", "GET"])
def payment_webhook(request):
    if request.method == 'GET':
        return HttpResponse(status=200)
    try:
        data = json.loads(request.body)
        logger.info(f"Webhook recibido: {data}")
        mp_service = MercadoPagoService()
        processed_data = mp_service.process_webhook(data)

        if processed_data['type'] == 'payment':
            payment_data = processed_data['data']
            if payment_data:
                external_reference = payment_data.get('external_reference')
                if external_reference:
                    try:
                        payment = Payment.objects.select_for_update().get(id=external_reference)
                        Transaction.objects.create(
                            payment=payment,
                            transaction_type='charge',
                            amount=Decimal(str(payment_data['transaction_amount'])),
                            status=payment_data['status'],
                            external_id=str(payment_data['id']),
                            raw_response=payment_data,
                        )
                        if payment_data['status'] == 'approved':
                            with transaction.atomic():
                                process_approved_payment(payment)
                        elif payment_data['status'] == 'rejected':
                            rejected_status = PaymentStatus.objects.get(slug='rejected')
                            payment.status = rejected_status
                            payment.save()
                    except Payment.DoesNotExist:
                        logger.warning(f"Payment no encontrado: {external_reference}")
        return HttpResponse(status=200)
    except json.JSONDecodeError:
        logger.error("Error al decodificar JSON del webhook")
        return HttpResponse(status=400)
    except Exception as e:
        logger.error(f"Error en webhook: {str(e)}")
        return HttpResponse(status=500)


# ─── History / Detail ─────────────────────────────────────────────────────────

@login_required
def payment_history(request):
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')
    payments = Payment.objects.filter(user=request.user).order_by('-created_date')
    context = {
        'page_title': gettext('Payment History'),
        'issuer': issuer,
        'payments': payments,
    }
    return render(request, 'payments/payment_history.html', context)


@login_required
def payment_detail(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    context = {
        'page_title': gettext('Payment Detail #%(id)s') % {'id': payment.id},
        'issuer': request.user.issuer_profile,
        'payment': payment,
    }
    return render(request, 'payments/payment_detail.html', context)
