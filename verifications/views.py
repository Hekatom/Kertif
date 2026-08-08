from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext
from decimal import Decimal

from .models import Verification, VerificationStatus, VerificationCertificateRel
from certificates.models import Certificate, CertificateType, CertificateStatus
from profiles.models import IssuerProfile
from cart.models import Cart, CartItem, CartItemType
from django.conf import settings


@login_required
def issuer_verification(request):
    """Vista para el formulario de verificación de emisores"""
    
    # Verificar que el usuario tiene un IssuerProfile
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')
    
    # Verificar si ya tiene una verificación pendiente o aprobada
    existing_verification = Verification.objects.filter(
        user=request.user,
        issuer_profile=issuer
    ).first()
    
    if existing_verification:
        messages.info(request, gettext('You have already submitted a verification request.'))
        return redirect('issuer_profile')
    
    if request.method == 'POST':
        try:
            with transaction.atomic():
                # Obtener datos del formulario
                wants_verification = request.POST.get('wants_verification') == 'yes'
                
                # Crear la verificación
                verification = Verification.objects.create(
                    user=request.user,
                    issuer_profile=issuer,
                    wants_verification=wants_verification
                )
                
                if wants_verification:
                    # Datos obligatorios para emisor verificado
                    full_name = request.POST.get('full_name', '').strip()
                    identification_document = request.FILES.get('identification_document')
                    address_proof = request.FILES.get('address_proof')
                    privacy_accepted = request.POST.get('privacy_policy') == 'on'
                    
                    # Validaciones
                    if not full_name:
                        raise ValueError(gettext('Full name is required'))
                    if not identification_document:
                        raise ValueError(gettext('The identification image is required'))
                    if not address_proof:
                        raise ValueError(gettext('Proof of address is required'))
                    if not privacy_accepted:
                        raise ValueError(gettext('You must accept the privacy policy'))
                    
                    # Actualizar verificación
                    verification.full_name = full_name
                    verification.identification_document = identification_document
                    verification.address_proof = address_proof
                    verification.privacy_policy_accepted = privacy_accepted
                    verification.privacy_policy_accepted_date = timezone.now()
                    verification.save()
                    
                    # Obtain the issuer certificate type by canonical slug (never by id)
                    issuer_cert_type = CertificateType.objects.filter(
                        slug='issuer-certificate'
                    ).first()
                    
                    # Obtener un status por defecto (o crear uno)
                    default_status, _ = CertificateStatus.objects.get_or_create(
                        name='Pendiente'
                    )
                    
                    # Procesar certificaciones
                    cert_count = int(request.POST.get('cert_count', 0))
                    
                    for i in range(cert_count):
                        cert_name = request.POST.get(f'cert_name_{i}', '').strip()
                        cert_organization = request.POST.get(f'cert_organization_{i}', '').strip()
                        cert_image = request.FILES.get(f'cert_image_{i}')
                        cert_issue_date = request.POST.get(f'cert_issue_date_{i}')
                        cert_expiration_date = request.POST.get(f'cert_expiration_date_{i}')
                        cert_description = request.POST.get(f'cert_description_{i}', '').strip()
                        
                        if cert_name:  # Solo crear si tiene nombre
                            # Crear Certificate — certificate_type may be None if type not seeded yet
                            certificate = Certificate.objects.create(
                                certificate_type=issuer_cert_type,
                                issuer_certificate_image=cert_image,
                                issue_date=cert_issue_date if cert_issue_date else None,
                                expiration_date=cert_expiration_date if cert_expiration_date else None,
                                description=f"Organización: {cert_organization}\n\n{cert_description}",
                                status=default_status,
                                recipient=request.user,
                                recipient_name=request.user.first_name,
                                recipient_last_name=request.user.last_name,
                                recipient_email=request.user.email,
                                course_name=cert_name  # Usar el nombre de la certificación
                            )
                            
                            # Crear la relación con la verificación
                            VerificationCertificateRel.objects.create(
                                verification=verification,
                                certificate=certificate
                            )
                    
                    # Asignar status pendiente a la verificación
                    pending_status, _ = VerificationStatus.objects.get_or_create(
                        name='Pendiente',
                        defaults={'slug': 'pending'}
                    )
                    verification.status = pending_status
                    verification.save()
                else:
                    # Emisor simple, sin verificación
                    no_verification_status, _ = VerificationStatus.objects.get_or_create(
                        name='Sin Verificación',
                        defaults={'slug': 'no-verification'}
                    )
                    verification.status = no_verification_status
                    verification.save()
                
                # Agregar tarifa de activación al carrito automáticamente
                cart, _ = Cart.objects.get_or_create(
                    user=request.user,
                    issuer_profile=issuer
                )
                
                activation_type = CartItemType.objects.filter(slug='activation_fee').first()
                if activation_type is None:
                    raise ValueError(
                        gettext('The activation fee could not be added to the cart. '
                                'Contact support.')
                    )

                # Verificar que no exista ya en el carrito
                if not cart.items.filter(item_type=activation_type).exists():
                    CartItem.objects.create(
                        cart=cart,
                        item_type=activation_type,
                        is_activation_fee=True,
                        is_deletable=False,
                        activation_price=settings.ACTIVATION_FEE
                    )
                
                if wants_verification:
                    messages.success(
                        request,
                        gettext('Your verification request has been submitted successfully. '
                                'The activation fee was added to the cart. Proceed to payment to activate your account.')
                    )
                else:
                    messages.success(
                        request,
                        gettext('Your request has been registered. '
                                'The activation fee was added to the cart. Proceed to payment to activate your account.')
                    )
                
                # Redirigir al carrito
                return redirect('cart')
                
        except ValueError as e:
            messages.error(request, str(e))
        except Exception as e:
            messages.error(request, gettext('Error processing the request: %(error)s') % {'error': str(e)})
    
    context = {
        'page_title': gettext('Issuer Verification'),
        'issuer': issuer
    }
    
    return render(request, 'verifications/issuer_verification.html', context)