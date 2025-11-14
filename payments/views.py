# payments/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from django.utils import timezone
from django.db import transaction
from decimal import Decimal
import json
import uuid
import logging
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count, Sum, Q
from datetime import timedelta

from .models import Payment, PaymentStatus, PaymentMethod, Transaction
from .services import MercadoPagoService
from cart.models import Cart
from profiles.models import IssuerProfile
from certificates.models import CertificateStatus

logger = logging.getLogger(__name__)

@login_required
def checkout(request):
    """Vista de checkout CON Card Payment Brick"""
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, 'No tienes un perfil de emisor.')
        return redirect('profile_completion')
    
    # Obtener carrito
    try:
        cart = Cart.objects.get(user=request.user, issuer_profile=issuer)
    except Cart.DoesNotExist:
        messages.warning(request, 'Tu carrito está vacío.')
        return redirect('cart')
    
    # Verificar que el carrito tenga items
    if cart.get_items_count() == 0:
        messages.warning(request, 'Tu carrito está vacío.')
        return redirect('cart')
    
    try:
        with transaction.atomic():
            # Crear snapshot del carrito
            cart_items_data = []
            
            for item in cart.items.all():
                item_data = {
                    'type': item.item_type.slug,
                    'description': item.get_description(),
                    'quantity': item.quantity,
                    'unit_price': float(item.activation_price if item.is_activation_fee else item.certificate_price),
                    'subtotal': float(item.get_subtotal())
                }
                
                if item.certificate:
                    item_data['certificate_id'] = item.certificate.id
                
                cart_items_data.append(item_data)
            
            cart_snapshot = {
                'items': cart_items_data,
                'total': float(cart.get_total()),
                'timestamp': timezone.now().isoformat()
            }
            
            # Obtener o crear método de pago de MercadoPago
            payment_method, _ = PaymentMethod.objects.get_or_create(
                slug='mercadopago',
                defaults={
                    'name': 'MercadoPago',
                    'is_active': True
                }
            )
            
            # Obtener status pendiente
            pending_status, _ = PaymentStatus.objects.get_or_create(
                slug='pending',
                defaults={'name': 'Pendiente'}
            )
            
            # Generar idempotency key
            idempotency_key = f"{request.user.id}-{uuid.uuid4()}"
            
            # Crear registro de pago
            payment = Payment.objects.create(
                user=request.user,
                issuer_profile=issuer,
                cart_snapshot=cart_snapshot,
                subtotal=cart.get_total(),
                tax=Decimal('0.00'),
                total=cart.get_total(),
                status=pending_status,
                payment_method=payment_method,
                includes_activation_fee=cart.has_activation_fee(),
                certificates_count=cart.get_certificates_count(),
                idempotency_key=idempotency_key,
                metadata={
                    'user_email': request.user.email,
                    'issuer_name': issuer.name,
                }
            )
            
            logger.info(f"Checkout iniciado - Payment ID: {payment.id}")
            
            context = {
                'page_title': 'Checkout',
                'issuer': issuer,
                'cart': cart,
                'payment': payment,
                'amount': float(payment.total),
            }
            
            return render(request, 'payments/checkout.html', context)
            
    except Exception as e:
        logger.error(f"Error en checkout: {str(e)}", exc_info=True)
        messages.error(request, f'Error al procesar el checkout: {str(e)}')
        return redirect('cart')

@csrf_exempt
@require_http_methods(["POST"])
def process_order(request):
    """
    Endpoint para procesar la order desde el Card Payment Brick
    Este es el endpoint que recibe los datos del formulario
    """
    try:
        data = json.loads(request.body)
        logger.info(f"Datos recibidos del Brick: {data}")
        
        # Extraer external_reference que contiene el payment_id
        external_reference = data.get('external_reference')
        if not external_reference:
            return JsonResponse({
                'status': 'error',
                'message': 'external_reference no proporcionado'
            }, status=400)
        
        payment = get_object_or_404(Payment, id=external_reference)
        
        # Construir URL de webhook
        base_url = settings.SITE_URL.rstrip('/')
        webhook_url = f"{base_url}/payments/webhook/"
        
        # Preparar datos para MercadoPago Orders API
        mp_service = MercadoPagoService()
        
        order_data = {
            'type': data.get('type', 'online'),
            'processing_mode': data.get('processing_mode', 'automatic'),
            'total_amount': data.get('total_amount'),
            'external_reference': str(payment.id),
            'payer': data.get('payer'),
            'transactions': data.get('transactions'),
            'idempotency_key': payment.idempotency_key
        }
        
        logger.info(f"Creando order en MercadoPago: {order_data}")
        
        # Crear order en MercadoPago
        mp_response = mp_service.create_order(order_data)
        
        logger.info(f"Respuesta de MercadoPago: {mp_response}")
        
        if mp_response['status'] in [200, 201]:
            order_info = mp_response['response']
            
            # Guardar IDs de MercadoPago
            payment.order_id = order_info.get('id')
            payment.save()
            
            # Extraer información de la transacción de pago
            transactions = order_info.get('transactions', {})
            payments_list = transactions.get('payments', [])
            
            if payments_list:
                payment_info = payments_list[0]
                payment.payment_id = payment_info.get('id')
                payment.save()
                
                # Crear transacción
                Transaction.objects.create(
                    payment=payment,
                    transaction_type='charge',
                    amount=Decimal(str(payment_info.get('amount', payment.total))),
                    status=payment_info.get('status', 'pending'),
                    external_id=str(payment_info.get('id', '')),
                    raw_response=payment_info
                )
            
            # Verificar el estado de la order
            order_status = order_info.get('status')
            
            if order_status == 'processed':
                # Pago aprobado
                process_approved_payment(payment)
                
                return JsonResponse({
                    'status': 'success',
                    'message': 'Pago procesado exitosamente',
                    'payment_status': 'approved',
                    'redirect_url': f'/payments/success/{payment.id}/'
                })
            elif order_status == 'rejected':
                # Pago rechazado
                rejected_status = PaymentStatus.objects.get(slug='rejected')
                payment.status = rejected_status
                payment.save()
                
                return JsonResponse({
                    'status': 'error',
                    'message': 'Pago rechazado',
                    'payment_status': 'rejected',
                    'redirect_url': f'/payments/failure/{payment.id}/'
                })
            else:
                # Pago pendiente
                return JsonResponse({
                    'status': 'pending',
                    'message': 'Pago en proceso',
                    'payment_status': 'pending',
                    'redirect_url': f'/payments/pending/{payment.id}/'
                })
        else:
            error_message = mp_response.get('response', {}).get('message', 'Error desconocido')
            logger.error(f"Error de MercadoPago: {error_message}")
            
            return JsonResponse({
                'status': 'error',
                'message': error_message,
                'details': mp_response.get('response', {})
            }, status=400)
            
    except Exception as e:
        logger.error(f"Error al procesar order: {str(e)}", exc_info=True)
        return JsonResponse({
            'status': 'error',
            'message': str(e)
        }, status=500)

def process_approved_payment(payment: Payment):
    """
    Procesa un pago aprobado (función auxiliar para idempotencia)
    Esta función es idempotente - puede llamarse múltiples veces sin efectos secundarios
    """
    # Verificar si ya fue procesado
    if payment.status.slug == 'approved':
        logger.info(f"Payment {payment.id} ya fue procesado, saltando")
        return
    
    with transaction.atomic():
        # Actualizar status del pago
        approved_status = PaymentStatus.objects.get(slug='approved')
        payment.status = approved_status
        payment.paid_date = timezone.now()
        payment.save()
        
        # Activar cuenta si incluye tarifa de activación
        if payment.includes_activation_fee:
            payment.issuer_profile.is_active = True
            payment.issuer_profile.save()
            logger.info(f"Cuenta activada para user {payment.user.id}")
        
        # Activar certificados
        active_status, _ = CertificateStatus.objects.get_or_create(
            name='Active'
        )
        
        for item_data in payment.cart_snapshot['items']:
            if 'certificate_id' in item_data:
                from certificates.models import Certificate
                try:
                    cert = Certificate.objects.select_for_update().get(id=item_data['certificate_id'])
                    
                    # CORRECCIÓN: Verificar si el status existe antes de comparar
                    if cert.status is None or cert.status.name != 'Activo':  # Idempotencia
                        cert.status = active_status
                        cert.save()
                        logger.info(f"Certificado {cert.id} activado")
                        # TODO: Enviar email al recipient
                    else:
                        logger.info(f"Certificado {cert.id} ya está activo, saltando")
                        
                except Certificate.DoesNotExist:
                    logger.warning(f"Certificate {item_data['certificate_id']} no encontrado")
                except Exception as e:
                    logger.error(f"Error al activar certificado {item_data.get('certificate_id')}: {str(e)}")
        
        # Vaciar carrito
        try:
            cart = Cart.objects.get(user=payment.user)
            cart.clear()
            logger.info(f"Carrito vaciado para user {payment.user.id}")
        except Cart.DoesNotExist:
            pass

@login_required
def payment_success(request, payment_id):
    """Callback de pago exitoso"""
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    
    context = {
        'page_title': 'Pago Exitoso',
        'issuer': request.user.issuer_profile,
        'payment': payment,
    }
    
    return render(request, 'payments/payment_success.html', context)

@login_required
def payment_failure(request, payment_id):
    """Callback de pago fallido"""
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    
    context = {
        'page_title': 'Pago Fallido',
        'issuer': request.user.issuer_profile,
        'payment': payment
    }
    
    return render(request, 'payments/payment_failure.html', context)

@login_required
def payment_pending(request, payment_id):
    """Callback de pago pendiente"""
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    
    context = {
        'page_title': 'Pago Pendiente',
        'issuer': request.user.issuer_profile,
        'payment': payment
    }
    
    return render(request, 'payments/payment_pending.html', context)

@csrf_exempt
@require_http_methods(["POST", "GET"])
def payment_webhook(request):
    """
    Webhook de MercadoPago para confirmación de pagos
    Este es el endpoint crítico para la idempotencia y procesamiento correcto
    """
    if request.method == 'GET':
        # MercadoPago hace un GET inicial para validar la URL
        return HttpResponse(status=200)
    
    try:
        # Obtener datos del webhook
        data = json.loads(request.body)
        logger.info(f"Webhook recibido: {data}")
        
        # Procesar con el servicio
        mp_service = MercadoPagoService()
        processed_data = mp_service.process_webhook(data)
        
        if processed_data['type'] == 'payment':
            payment_data = processed_data['data']
            
            if payment_data:
                # Buscar el pago en nuestra BD
                external_reference = payment_data.get('external_reference')
                
                if external_reference:
                    try:
                        payment = Payment.objects.select_for_update().get(id=external_reference)
                        
                        # Crear transacción
                        Transaction.objects.create(
                            payment=payment,
                            transaction_type='charge',
                            amount=Decimal(str(payment_data['transaction_amount'])),
                            status=payment_data['status'],
                            external_id=str(payment_data['id']),
                            raw_response=payment_data
                        )
                        
                        # Si el pago fue aprobado, procesarlo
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

@login_required
def payment_history(request):
    """Vista de historial de pagos"""
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, 'No tienes un perfil de emisor.')
        return redirect('profile_completion')
    
    payments = Payment.objects.filter(user=request.user).order_by('-created_date')
    
    context = {
        'page_title': 'Historial de Pagos',
        'issuer': issuer,
        'payments': payments
    }
    
    return render(request, 'payments/payment_history.html', context)

@login_required
def payment_detail(request, payment_id):
    """Vista de detalle de pago"""
    payment = get_object_or_404(Payment, id=payment_id, user=request.user)
    
    context = {
        'page_title': f'Detalle de Pago #{payment.id}',
        'issuer': request.user.issuer_profile,
        'payment': payment
    }
    
    return render(request, 'payments/payment_detail.html', context)