# === Librerías estándar de Python ===
import os
import mimetypes
from io import BytesIO
from datetime import datetime
from urllib.parse import urlencode

# === Librerías de terceros (Django y otros paquetes) ===
import pandas as pd
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse, FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

# === Importaciones locales (tus modelos, decoradores, etc.) ===
from .models import Certificate, CertificateStatus, CertificateIssuerRel, CertificateType
from courses.models import Course
from profiles.models import RecipientProfile, ProfilePhoneNumberRel
from profiles.decorators import issuer_active_required
from base.models import Country, PhoneNumber
from cart.models import Cart, CartItem, CartItemType


@login_required
def recipient_certificate_list(request):
    if not hasattr(request.user, 'recipient_profile'):
        messages.error(request, 'Debes tener un perfil de receptor para ver tus certificados.')
        return redirect('home')
    
    search_query = request.GET.get('search', '').strip()
    
    active_status = CertificateStatus.objects.filter(name='Active').first()
    
    certificates = Certificate.objects.filter(
        recipient=request.user,
        unlinked_certificate=False,
        status=active_status
    ).select_related(
        'course',
        'status',
        'course__duration_units',
        'course__issuer_profile',
    ).prefetch_related(
        'issuer_relationships__issuer__issuer_profile'
    ).order_by('-issue_date')
    
    if search_query:
        certificates = certificates.filter(
            Q(id__icontains=search_query) |
            Q(course__name__icontains=search_query) |
            Q(course_name__icontains=search_query) |
            Q(issuer_relationships__issuer__issuer_profile__name__icontains=search_query)
        ).distinct()
    
    context = {
        'page_title': 'Mis Certificados',
        'certificates': certificates,
        'search_query': search_query
    }
    return render(request, 'certificates/recipient_certificate_list.html', context)


def certificate_base(request):
    return render(request, 'certificates/share_base_example.html')


@login_required
@issuer_active_required
def issuer_certificate_list(request):
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor para ver certificados.')
        return redirect('home')
    
    certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).select_related(
        'recipient',
        'recipient__recipient_profile',
        'course',
        'status',
        'certificate_type'
    ).order_by('-creation_date')
    
    search_query = request.GET.get('search', '').strip()
    if search_query:
        certificates = certificates.filter(
            Q(id__icontains=search_query) |
            Q(course__id__icontains=search_query) |
            Q(course_name__icontains=search_query) |
            Q(recipient__recipient_profile__name__icontains=search_query) |
            Q(recipient__recipient_profile__last_name__icontains=search_query) |
            Q(recipient_email__icontains=search_query)
        )
    
    context = {
        'page_title': 'Certificados emitidos',
        'certificates': certificates,
        'search_query': search_query
    }
    return render(request, 'certificates/issuer_certificate_list.html', context)


@login_required
def unlink_certificate(request, certificate_id):
    certificate = get_object_or_404(
        Certificate,
        id=certificate_id,
        unlinked_certificate=False
    )
    user = request.user
    
    is_issuer = (
        hasattr(user, "issuer_profile")
        and certificate.course
        and certificate.course.issuer_profile == user.issuer_profile
    )
    
    is_recipient = (
        certificate.recipient == user
        and hasattr(user, "recipient_profile")
    )
    
    if not (is_issuer or is_recipient):
        messages.error(request, "No tienes permiso para desvincular este certificado.")
        return redirect('home')
    
    if request.method == "POST":
        reason = request.POST.get('unlink_reason', '').strip()
        if not reason:
            messages.error(request, "Debes indicar la razón de la desvinculación.")
            return redirect('issuer_certificate_list' if is_issuer else 'recipient_certificate_list')
        
        certificate.unlinked_certificate = True
        certificate.unlink_reason = reason
        certificate.unlink_date = timezone.now()
        certificate.unlink_user = user
        
        if is_issuer:
            certificate.unlink_issuer = user.issuer_profile
            certificate.unlink_recipient = None
        else:
            certificate.unlink_recipient = user.recipient_profile
            certificate.unlink_issuer = None
        
        certificate.save()
        
        messages.success(request, f"El certificado #{certificate.id} fue desvinculado exitosamente.")
        return redirect('issuer_certificate_list' if is_issuer else 'recipient_certificate_list')
    
    messages.error(request, "Solicitud inválida.")
    return redirect('home')


@login_required
@issuer_active_required  
def issuer_certificate_create(request):
    """Vista principal para seleccionar curso y modo de emisión"""
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor para crear certificados.')
        return redirect('issuer_certificate_list')
    
    issuer_profile = request.user.issuer_profile
    user_courses = Course.objects.filter(issuer_profile=issuer_profile).order_by('-creation_date')
    
    # Verificar si el usuario tiene cursos
    if not user_courses.exists():
        messages.warning(request, 'Debes crear al menos un curso antes de emitir certificados.')
        return redirect('issuer_course_create')
    
    # Si se envía el formulario con un curso seleccionado
    if request.method == 'POST':
        course_id = request.POST.get('course')
        emission_type = request.POST.get('emission_type')
        
        if not course_id:
            messages.error(request, 'Debes seleccionar un curso.')
            return redirect('issuer_certificate_create')
        
        # Verificar que el curso pertenece al issuer
        course = get_object_or_404(Course, id=course_id, issuer_profile=issuer_profile)
        
        if emission_type == 'single':
            return redirect('issuer_certificate_create_single_from_course', course_id=course_id)
        elif emission_type == 'bulk':
            return redirect('issuer_certificate_create_bulk_from_course', course_id=course_id)
        else:
            messages.error(request, 'Tipo de emisión inválido.')
            return redirect('issuer_certificate_create')
    
    context = {
        'page_title': 'Emitir Certificados',
        'user_courses': user_courses,
        'CERTIFICATE_EMISSION_FEE': settings.CERTIFICATE_EMISSION_FEE,
    }
    
    return render(request, 'certificates/issuer_certificate_create.html', context)


@login_required
@issuer_active_required
def issuer_certificate_create_single(request, course_id=None):
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor para crear certificados.')
        return redirect('issuer_certificate_list')
    
    issuer_profile = request.user.issuer_profile
    user_courses = Course.objects.filter(issuer_profile=issuer_profile).order_by('-creation_date')
    
    selected_course = None
    if course_id:
        selected_course = get_object_or_404(Course, id=course_id, issuer_profile=issuer_profile)
    
    all_countries = Country.objects.all().order_by('name')
    
    if request.method == 'POST':
        course_pk = request.POST.get('course') or course_id
        recipient_email = request.POST.get('recipient_email', '').strip().lower()
        recipient_first_name = request.POST.get('recipient_first_name', '').strip()
        recipient_last_name = request.POST.get('recipient_last_name', '').strip()
        country_code = request.POST.get('country_code', '').strip() or request.POST.get('country', '').strip()
        phone_number = request.POST.get('phone_number', '').strip()
        
        errors = []
        if not course_pk:
            errors.append('Debes seleccionar un curso.')
        if not recipient_email:
            errors.append('El correo electrónico del destinatario es obligatorio.')
        if not recipient_first_name:
            errors.append('El nombre del destinatario es obligatorio.')
        if not recipient_last_name:
            errors.append('El apellido del destinatario es obligatorio.')
        if not country_code:
            errors.append('Debes seleccionar un país para el teléfono.')
        if not phone_number:
            errors.append('El número de teléfono es obligatorio.')
        
        if errors:
            for error in errors:
                messages.error(request, error)
            
            context = {
                'page_title': 'Emitir Nuevo Certificado',
                'user_courses': user_courses,
                'selected_course': selected_course,
                'all_countries': all_countries,
                'form_data': request.POST,
            }
            return render(request, 'certificates/issuer_certificate_create_single.html', context)
        
        try:
            with transaction.atomic():
                course = get_object_or_404(Course, id=course_pk, issuer_profile=issuer_profile)
                
                recipient_user = None
                try:
                    recipient_user = User.objects.get(email=recipient_email)
                except User.DoesNotExist:
                    pass
                
                issue_date_str = request.POST.get('issue_date', '').strip()
                issue_date = datetime.strptime(issue_date_str, '%Y-%m-%d').date() if issue_date_str else None
                
                expiration_date_str = request.POST.get('expiration_date', '').strip()
                expiration_date = datetime.strptime(expiration_date_str, '%Y-%m-%d').date() if expiration_date_str else None
                
                renewal_required = request.POST.get('renewal_required') == 'on'
                renewal_date_str = request.POST.get('renewal_date', '').strip()
                renewal_date = datetime.strptime(renewal_date_str, '%Y-%m-%d').date() if renewal_date_str else None
                
                inherit_description = request.POST.get('inherit_description') == 'on'
                if inherit_description:
                    description = course.description if hasattr(course, 'description') else ''
                else:
                    description = request.POST.get('description', '').strip()
                
                individual_notes = request.POST.get('individual_certificate_notes', '').strip()
                recipient_government_id = request.POST.get('recipient_government_id', '').strip()
                
                pending_status = CertificateStatus.objects.filter(name='Pending Payment').first()
                if not pending_status:
                    pending_status = CertificateStatus.objects.create(name='Pending Payment')
                
                override_picture = request.FILES.get('override_recipient_picture')
                
                regular_cert_type = CertificateType.objects.filter(slug='regular').first()
                diploma_file = request.FILES.get('diploma_file')
                
                if diploma_file:
                    if diploma_file.size > 4 * 1024 * 1024:
                        messages.error(request, "El archivo del diploma no puede superar los 4 MB.")
                        context = {
                            'page_title': 'Emitir Nuevo Certificado',
                            'user_courses': user_courses,
                            'selected_course': selected_course,
                            'all_countries': all_countries,
                            'form_data': request.POST,
                        }
                        return render(request, 'certificates/issuer_certificate_create_single.html', context)
                    
                    allowed_extensions = ['.jpg', '.jpeg', '.png', '.pdf', '.doc', '.docx', '.html']
                    ext = os.path.splitext(diploma_file.name)[1].lower()
                    if ext not in allowed_extensions:
                        messages.error(request, "Formato inválido. Solo se permiten: imágenes, PDF, DOC, DOCX y HTML.")
                        context = {
                            'page_title': 'Emitir Nuevo Certificado',
                            'user_courses': user_courses,
                            'selected_course': selected_course,
                            'all_countries': all_countries,
                            'form_data': request.POST,
                        }
                        return render(request, 'certificates/issuer_certificate_create_single.html', context)
                
                certificate = Certificate.objects.create(
                    certificate_type=regular_cert_type,
                    issue_date=issue_date,
                    expiration_date=expiration_date,
                    renewal_required=renewal_required,
                    renewal_date=renewal_date,
                    description=description,
                    individual_certificate_notes=individual_notes,
                    status=pending_status,
                    recipient=recipient_user,
                    recipient_email=recipient_email,
                    recipient_name=recipient_first_name,
                    recipient_last_name=recipient_last_name,
                    recipient_phone_country_id=country_code,
                    recipient_phone_number=phone_number,
                    recipient_government_id=recipient_government_id,
                    override_recipient_picture=override_picture,
                    course=course,
                    course_name=course.name,
                    diploma_file=diploma_file
                )
                
                CertificateIssuerRel.objects.create(
                    certificate=certificate,
                    issuer=request.user
                )
                
                cart, _ = Cart.objects.get_or_create(
                    user=request.user,
                    issuer_profile=issuer_profile
                )
                
                cert_type = CartItemType.objects.get(slug='certificate_emission')
                
                CartItem.objects.create(
                    cart=cart,
                    item_type=cert_type,
                    certificate=certificate,
                    certificate_price=settings.CERTIFICATE_EMISSION_FEE,
                    quantity=1
                )
                
                messages.success(
                    request, 
                    f'Certificado #{certificate.id} creado exitosamente para {recipient_first_name} {recipient_last_name} '
                    f'y agregado al carrito. El certificado no será emitido hasta completar el pago.'
                )
                
                return redirect('cart')
                
        except Exception as e:
            messages.error(request, f'Error al crear el certificado: {str(e)}')
            
            context = {
                'page_title': 'Emitir Nuevo Certificado',
                'user_courses': user_courses,
                'selected_course': selected_course,
                'all_countries': all_countries,
                'form_data': request.POST,
            }
            return render(request, 'certificates/issuer_certificate_create_single.html', context)
    
    context = {
        'page_title': 'Emitir Nuevo Certificado',
        'user_courses': user_courses,
        'selected_course': selected_course,
        'all_countries': all_countries,
        'CERTIFICATE_EMISSION_FEE': settings.CERTIFICATE_EMISSION_FEE,
    }
    
    return render(request, 'certificates/issuer_certificate_create_single.html', context)


@login_required
def check_recipient_email(request):
    email = request.GET.get('email', '').strip().lower()
    
    if not email:
        return JsonResponse({'exists': False})
    
    try:
        user = User.objects.get(email=email)
        
        if hasattr(user, 'recipient_profile'):
            recipient_profile = user.recipient_profile
            
            phone_relation = recipient_profile.phone_number_relations.first()
            phone_data = None
            if phone_relation:
                phone_data = {
                    'country_id': phone_relation.phone_number.country.id,
                    'country_name': phone_relation.phone_number.country.name,
                    'phone_code': phone_relation.phone_number.country.phone_code,
                    'phone_number': phone_relation.phone_number.phone_number
                }
            
            return JsonResponse({
                'exists': True,
                'first_name': recipient_profile.name or '',
                'last_name': recipient_profile.last_name or '',
                'profile_name': recipient_profile.name or '',
                'government_id': '',
                'phone': phone_data
            })
        else:
            return JsonResponse({
                'exists': True,
                'first_name': user.first_name or '',
                'last_name': user.last_name or '',
                'profile_name': '',
                'government_id': '',
                'phone': None
            })
            
    except User.DoesNotExist:
        return JsonResponse({'exists': False})


@login_required
@issuer_active_required
def issuer_related_recipients(request):
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor para ver destinatarios.')
        return redirect('home')
    
    certificates = Certificate.objects.filter(
        issuer_relationships__issuer=request.user,
        unlinked_certificate=False
    ).select_related(
        'recipient',
        'recipient__recipient_profile',
        'course',
        'status',
        'certificate_type'
    ).order_by('recipient_email', '-creation_date')
    
    search_query = request.GET.get('search', '').strip()
    if search_query:
        certificates = certificates.filter(
            Q(recipient__recipient_profile__name__icontains=search_query) |
            Q(recipient__recipient_profile__last_name__icontains=search_query) |
            Q(recipient_email__icontains=search_query)
        )
    
    recipients_dict = {}
    for cert in certificates:
        email = cert.recipient_email
        if email not in recipients_dict:
            recipients_dict[email] = {
                'email': email,
                'name': '',
                'last_name': '',
                'recipient_user': cert.recipient,
                'certificates': []
            }
            
            if cert.recipient and hasattr(cert.recipient, 'recipient_profile'):
                profile = cert.recipient.recipient_profile
                recipients_dict[email]['name'] = profile.name or ''
                recipients_dict[email]['last_name'] = profile.last_name or ''
        
        recipients_dict[email]['certificates'].append(cert)
    
    recipients_list = list(recipients_dict.values())
    
    context = {
        'page_title': 'Destinatarios Relacionados',
        'recipients': recipients_list,
        'search_query': search_query,
        'total_recipients': len(recipients_list)
    }
    
    return render(request, 'certificates/issuer_related_recipients.html', context)


@login_required
def recipient_certificate_relation(request):
    user = request.user
    
    if not hasattr(user, 'recipient_profile'):
        messages.error(request, 'Necesitas completar tu perfil primero.')
        return redirect('profile_completion')
    
    recipient_profile = user.recipient_profile
    
    active_status = CertificateStatus.objects.filter(name='Active').first()
    
    unlinked_certificates = Certificate.objects.filter(
        recipient_email=user.email,
        unlinked_certificate=False,
        status=active_status
    ).exclude(
        recipient=user
    ).select_related(
        'course',
        'course__issuer_profile',
        'recipient_phone_country'
    ).order_by('-creation_date')
    
    if request.method == 'POST':
        try:
            with transaction.atomic():
                selected_cert_ids = request.POST.getlist('selected_certificates')
                
                for cert_id in selected_cert_ids:
                    try:
                        cert = Certificate.objects.get(
                            id=cert_id,
                            recipient_email=user.email
                        )
                        
                        cert.recipient_name = request.POST.get(f'name_{cert_id}', cert.recipient_name)
                        cert.recipient_last_name = request.POST.get(f'last_name_{cert_id}', cert.recipient_last_name)
                        
                        country_id = request.POST.get(f'country_{cert_id}')
                        if country_id:
                            cert.recipient_phone_country_id = country_id
                        
                        phone = request.POST.get(f'phone_{cert_id}')
                        if phone:
                            cert.recipient_phone_number = phone
                        
                        cert.recipient = user
                        cert.save()
                        
                    except Certificate.DoesNotExist:
                        continue
                
                messages.success(
                    request,
                    f'{len(selected_cert_ids)} certificado(s) vinculado(s) exitosamente.'
                )
                return redirect('recipient_certificate_list')
                
        except Exception as e:
            messages.error(request, f'Error al vincular certificados: {str(e)}')
            return redirect('recipient_certificate_relation')
    
    context = {
        'page_title': 'Vincular Certificados',
        'certificates': unlinked_certificates,
        'all_countries': Country.objects.all().order_by('name'),
    }
    
    return render(request, 'certificates/recipient_certificate_relation.html', context)


@login_required
@issuer_active_required
def issuer_certificate_detail(request, certificate_id):
    certificate = get_object_or_404(Certificate, id=certificate_id)
    
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor.')
        return redirect('issuer_dashboard')
    
    is_issuer = CertificateIssuerRel.objects.filter(
        certificate=certificate,
        issuer=request.user
    ).exists()
    
    if not is_issuer:
        messages.error(request, 'No tienes permiso para ver este certificado.')
        return redirect('issuer_certificate_list')
    
    issuer_rels = certificate.issuer_relationships.select_related('issuer__issuer_profile').all()
    issuers = [rel.issuer for rel in issuer_rels]
    if len(issuers) == 0 and certificate.course and hasattr(certificate.course, 'issuer_profile') and certificate.course.issuer_profile:
        issuers.append(certificate.course.issuer_profile.user)
    
    renewals = certificate.renewals.all().order_by('renewal_count')
    
    diploma_mime_type = None
    diploma_extension = None
    if certificate.diploma_file:
        diploma_extension = os.path.splitext(certificate.diploma_file.name)[1].lower()
        diploma_mime_type = mimetypes.guess_type(certificate.diploma_file.name)[0]
    
    is_pending_payment = certificate.status and certificate.status.name == 'Pending Payment'
    
    context = {
        'page_title': f'Certificado #{certificate.id} - Vista Emisor',
        'certificate': certificate,
        'issuers': issuers,
        'renewals': renewals,
        'view_type': 'issuer',
        'diploma_mime_type': diploma_mime_type,
        'diploma_extension': diploma_extension,
        'is_pending_payment': is_pending_payment,
    }
    
    return render(request, 'certificates/issuer_certificate_detail.html', context)


@login_required
def recipient_certificate_detail(request, certificate_id):
    certificate = get_object_or_404(Certificate, id=certificate_id)
    
    if not hasattr(request.user, 'recipient_profile'):
        messages.error(request, 'Debes tener un perfil de receptor.')
        return redirect('home')
    
    if certificate.recipient != request.user:
        messages.error(request, 'No tienes permiso para ver este certificado.')
        return redirect('recipient_certificate_list')
    
    active_status = CertificateStatus.objects.filter(name='Active').first()
    if certificate.status != active_status:
        messages.error(request, 'Este certificado aún no ha sido emitido o no está activo.')
        return redirect('recipient_certificate_list')
    
    issuer_rels = certificate.issuer_relationships.select_related('issuer__issuer_profile').all()
    issuers = [rel.issuer for rel in issuer_rels]
    if len(issuers) == 0 and certificate.course and hasattr(certificate.course, 'issuer_profile') and certificate.course.issuer_profile:
        issuers.append(certificate.course.issuer_profile.user)
    
    renewals = certificate.renewals.all().order_by('renewal_count')
    
    linkedin_url = None
    if not certificate.unlinked_certificate:
        organization_name = None
        
        if issuers and hasattr(issuers[0], 'issuer_profile'):
            organization_name = issuers[0].issuer_profile.name
        
        if not organization_name and certificate.course and hasattr(certificate.course, 'issuer_profile'):
            organization_name = certificate.course.issuer_profile.name
        
        linkedin_params = {
            'startTask': 'CERTIFICATION_NAME',
            'name': certificate.course_name,
            'organizationName': organization_name,
            'certId': str(certificate.id),
            'certUrl': request.build_absolute_uri(reverse('public_certificate_detail', args=[certificate.id])),
        }
        
        if certificate.issue_date:
            linkedin_params['issueYear'] = certificate.issue_date.year
            linkedin_params['issueMonth'] = certificate.issue_date.month
        
        if certificate.expiration_date:
            linkedin_params['expirationYear'] = certificate.expiration_date.year
            linkedin_params['expirationMonth'] = certificate.expiration_date.month
        
        linkedin_url = f"https://www.linkedin.com/profile/add?{urlencode(linkedin_params)}"
    
    diploma_mime_type = None
    diploma_extension = None
    if certificate.diploma_file:
        diploma_extension = os.path.splitext(certificate.diploma_file.name)[1].lower()
        diploma_mime_type = mimetypes.guess_type(certificate.diploma_file.name)[0]
    
    context = {
        'page_title': f'Mi Certificado - {certificate.course_name}',
        'certificate': certificate,
        'issuers': issuers,
        'renewals': renewals,
        'view_type': 'recipient',
        'linkedin_url': linkedin_url,
        'diploma_mime_type': diploma_mime_type,
        'diploma_extension': diploma_extension,
    }
    
    return render(request, 'certificates/recipient_certificate_detail.html', context)


def public_certificate_detail(request, certificate_id):
    certificate = get_object_or_404(Certificate, id=certificate_id)
    
    if certificate.unlinked_certificate:
        context = {
            'page_title': 'Certificado No Disponible',
            'certificate': certificate,
            'view_type': 'public',
            'is_unlinked': True,
        }
        return render(request, 'certificates/public_certificate_detail.html', context)
    
    active_status = CertificateStatus.objects.filter(name='Active').first()
    if certificate.status != active_status:
        context = {
            'page_title': 'Certificado No Disponible',
            'certificate': certificate,
            'view_type': 'public',
            'is_unlinked': True,
            'is_not_active': True,
        }
        return render(request, 'certificates/public_certificate_detail.html', context)
    
    issuer_rels = certificate.issuer_relationships.select_related('issuer__issuer_profile').all()
    issuers = [rel.issuer for rel in issuer_rels]
    
    diploma_mime_type = None
    diploma_extension = None
    if certificate.diploma_file:
        diploma_extension = os.path.splitext(certificate.diploma_file.name)[1].lower()
        diploma_mime_type = mimetypes.guess_type(certificate.diploma_file.name)[0]
    
    context = {
        'page_title': f'Certificado - {certificate.course_name}',
        'certificate': certificate,
        'issuers': issuers,
        'view_type': 'public',
        'is_unlinked': False,
        'diploma_mime_type': diploma_mime_type,
        'diploma_extension': diploma_extension,
    }
    
    return render(request, 'certificates/public_certificate_detail.html', context)


@login_required
def download_diploma(request, certificate_id):
    """Vista para descargar el archivo de diploma"""
    certificate = get_object_or_404(Certificate, id=certificate_id)
    
    is_issuer = False
    is_recipient = False
    
    if hasattr(request.user, 'issuer_profile'):
        is_issuer = CertificateIssuerRel.objects.filter(
            certificate=certificate,
            issuer=request.user
        ).exists()
    
    if hasattr(request.user, 'recipient_profile'):
        is_recipient = certificate.recipient == request.user
    
    if not (is_issuer or is_recipient):
        raise Http404("No tienes permiso para descargar este diploma.")
    
    if is_recipient and not is_issuer:
        active_status = CertificateStatus.objects.filter(name='Active').first()
        if certificate.status != active_status:
            raise Http404("Este certificado aún no ha sido emitido.")
    
    if not certificate.diploma_file:
        raise Http404("Este certificado no tiene un diploma adjunto.")
    
    response = FileResponse(certificate.diploma_file.open('rb'))
    response['Content-Type'] = mimetypes.guess_type(certificate.diploma_file.name)[0] or 'application/octet-stream'
    response['Content-Disposition'] = f'attachment; filename="{os.path.basename(certificate.diploma_file.name)}"'
    
    return response


def parse_date_flexible(date_str):
    """Intenta parsear una fecha en múltiples formatos comunes"""
    if not date_str or date_str == '':
        return None
    
    date_formats = [
        '%d/%m/%Y',
        '%Y-%m-%d',
        '%m/%d/%Y',
        '%d-%m-%Y',
        '%Y/%m/%d',
    ]
    
    for fmt in date_formats:
        try:
            return datetime.strptime(str(date_str).strip(), fmt).date()
        except (ValueError, AttributeError):
            continue
    
    return None


@login_required
@issuer_active_required
def issuer_certificate_create_bulk(request, course_id=None):
    """Vista para emisión de certificados en volumen"""
    if not hasattr(request.user, 'issuer_profile'):
        messages.error(request, 'Debes tener un perfil de emisor para crear certificados.')
        return redirect('issuer_certificate_list')
    
    issuer_profile = request.user.issuer_profile
    user_courses = Course.objects.filter(issuer_profile=issuer_profile).order_by('-creation_date')
    all_countries = Country.objects.all().order_by('name')
    
    # Obtener curso si se pasa por parámetro
    selected_course = None
    if course_id:
        selected_course = get_object_or_404(Course, id=course_id, issuer_profile=issuer_profile)
    
    context = {
        'page_title': 'Emisión en Volumen',
        'user_courses': user_courses,
        'selected_course': selected_course,
        'all_countries': all_countries,
        'CERTIFICATE_EMISSION_FEE': settings.CERTIFICATE_EMISSION_FEE,
    }
    
    if request.method == 'POST':
        
        # Si es la confirmación final con imágenes y diplomas
        if 'confirm_bulk' in request.POST:
            return process_bulk_certificates(request, issuer_profile)
        
        # Si es el upload inicial del archivo
        course_pk = request.POST.get('course') or course_id
        uploaded_file = request.FILES.get('bulk_file')
        
        if not course_pk:
            messages.error(request, 'Debes seleccionar un curso.')
            return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
        
        if not uploaded_file:
            messages.error(request, 'Debes subir un archivo CSV o Excel.')
            return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
        
        course = get_object_or_404(Course, id=course_pk, issuer_profile=issuer_profile)
        
        # Parse file
        try:
            file_extension = os.path.splitext(uploaded_file.name)[1].lower()
            
            if file_extension == '.csv':
                df = pd.read_csv(uploaded_file, encoding='utf-8')
            elif file_extension in ['.xlsx', '.xls']:
                df = pd.read_excel(uploaded_file, dtype=str)
            else:
                messages.error(request, 'Formato de archivo no válido. Solo CSV y Excel.')
                return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
            
            # Validar columnas requeridas
            required_columns = [
                'recipient_email',
                'recipient_first_name', 
                'recipient_last_name',
                'country_code',
                'phone_number'
            ]
            
            df.columns = df.columns.str.strip()
            
            missing_columns = [col for col in required_columns if col not in df.columns]
            if missing_columns:
                messages.error(
                    request, 
                    f'Faltan columnas requeridas: {", ".join(missing_columns)}. '
                    f'Descarga la plantilla para ver el formato correcto.'
                )
                return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
            
            if df.empty:
                messages.error(request, 'El archivo está vacío.')
                return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
            
            df = df.fillna('')
            df['recipient_email'] = df['recipient_email'].astype(str).str.strip().str.lower()
            
            # Parsear y normalizar fechas
            date_columns = ['issue_date', 'expiration_date']
            for col in date_columns:
                if col in df.columns:
                    df[col] = df[col].apply(lambda x: parse_date_flexible(x))
                    df[col] = df[col].apply(lambda x: x.strftime('%Y-%m-%d') if x else '')
            
            # Validar emails
            invalid_rows = []
            for idx, row in df.iterrows():
                email = str(row['recipient_email']).strip()
                if not email or '@' not in email or email == 'nan':
                    invalid_rows.append(idx + 2)
            
            if invalid_rows:
                messages.error(
                    request,
                    f'Emails inválidos en las filas: {", ".join(map(str, invalid_rows))}'
                )
                return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
            
            recipients_data = df.to_dict('records')
            
            request.session['bulk_recipients'] = recipients_data
            request.session['bulk_course_id'] = str(course.id)
            
            context.update({
                'recipients_data': recipients_data,
                'course': course,
                'show_review': True,
            })
            
            messages.success(
                request,
                f'Archivo procesado exitosamente. {len(recipients_data)} certificados listos para emitir.'
            )
            
        except Exception as e:
            messages.error(request, f'Error al procesar el archivo: {str(e)}')
            return render(request, 'certificates/issuer_certificate_create_bulk.html', context)
    
    return render(request, 'certificates/issuer_certificate_create_bulk.html', context)


def process_bulk_certificates(request, issuer_profile):
    """Procesa y crea los certificados en bulk"""
    recipients_data = request.session.get('bulk_recipients')
    course_id = request.session.get('bulk_course_id')
    
    if not recipients_data or not course_id:
        messages.error(request, 'Datos de sesión perdidos. Por favor intenta nuevamente.')
        return redirect('issuer_certificate_create_bulk')
    
    course = get_object_or_404(Course, id=course_id, issuer_profile=issuer_profile)
    
    # Obtener imágenes y diplomas subidos
    uploaded_images = {}
    uploaded_diplomas = {}
    
    for key, file in request.FILES.items():
        if key.startswith('custom_image_'):
            row_index = int(key.replace('custom_image_', ''))
            uploaded_images[row_index] = file
        elif key.startswith('diploma_file_'):
            row_index = int(key.replace('diploma_file_', ''))
            uploaded_diplomas[row_index] = file
    
    try:
        with transaction.atomic():
            pending_status = CertificateStatus.objects.filter(name='Pending Payment').first()
            if not pending_status:
                pending_status = CertificateStatus.objects.create(name='Pending Payment')
            
            regular_cert_type = CertificateType.objects.filter(slug='regular').first()
            
            cart, _ = Cart.objects.get_or_create(
                user=request.user,
                issuer_profile=issuer_profile
            )
            cert_type = CartItemType.objects.get(slug='certificate_emission')
            
            created_certificates = []
            
            for idx, recipient in enumerate(recipients_data):
                # Buscar usuario existente
                recipient_user = None
                try:
                    recipient_user = User.objects.get(email=recipient['recipient_email'])
                except User.DoesNotExist:
                    pass
                
                # Obtener país por código ISO
                country = None
                try:
                    country_code_upper = str(recipient['country_code']).strip().upper()
                    country = Country.objects.get(code=country_code_upper)
                except (Country.DoesNotExist, ValueError):
                    country = Country.objects.filter(
                        phone_code=recipient['country_code']
                    ).first()
                
                # Imagen personalizada si existe
                custom_image = uploaded_images.get(idx)
                
                # Diploma si existe
                diploma_file = uploaded_diplomas.get(idx)
                
                # Validar tamaño del diploma
                if diploma_file and diploma_file.size > 4 * 1024 * 1024:
                    messages.warning(
                        request, 
                        f'El diploma para {recipient["recipient_first_name"]} {recipient["recipient_last_name"]} '
                        f'supera los 4 MB y no será incluido.'
                    )
                    diploma_file = None
                
                # Parsear fechas
                issue_date = parse_date_flexible(recipient.get('issue_date', ''))
                expiration_date = parse_date_flexible(recipient.get('expiration_date', ''))
                
                # Crear certificado
                certificate = Certificate.objects.create(
                    certificate_type=regular_cert_type,
                    issue_date=issue_date,
                    expiration_date=expiration_date,
                    description=recipient.get('description', course.description if hasattr(course, 'description') else ''),
                    individual_certificate_notes=recipient.get('notes', ''),
                    status=pending_status,
                    recipient=recipient_user,
                    recipient_email=recipient['recipient_email'],
                    recipient_name=recipient['recipient_first_name'],
                    recipient_last_name=recipient['recipient_last_name'],
                    recipient_phone_country=country,
                    recipient_phone_number=recipient['phone_number'],
                    recipient_government_id=recipient.get('government_id', ''),
                    override_recipient_picture=custom_image,
                    course=course,
                    course_name=course.name,
                    diploma_file=diploma_file,
                )
                
                CertificateIssuerRel.objects.create(
                    certificate=certificate,
                    issuer=request.user
                )
                
                CartItem.objects.create(
                    cart=cart,
                    item_type=cert_type,
                    certificate=certificate,
                    certificate_price=settings.CERTIFICATE_EMISSION_FEE,
                    quantity=1
                )
                
                created_certificates.append(certificate.id)
            
            # Limpiar sesión
            del request.session['bulk_recipients']
            del request.session['bulk_course_id']
            
            messages.success(
                request,
                f'¡{len(created_certificates)} certificados creados exitosamente y agregados al carrito!'
            )
            
            return redirect('cart')
            
    except Exception as e:
        messages.error(request, f'Error al crear certificados: {str(e)}')
        return redirect('issuer_certificate_create_bulk')


@login_required
def download_bulk_template(request):
    """Descarga plantilla Excel para emisión en volumen"""
    
    # Obtener curso si se pasa por parámetro
    course_id = request.GET.get('course_id')
    course_description = ''
    
    if course_id and hasattr(request.user, 'issuer_profile'):
        try:
            course = Course.objects.get(
                id=course_id, 
                issuer_profile=request.user.issuer_profile
            )
            course_description = course.description if hasattr(course, 'description') else ''
        except Course.DoesNotExist:
            pass
    
    # Crear DataFrame con columnas de ejemplo
    template_data = {
        'recipient_email': ['OBLIGATORIO - ejemplo1@email.com', 'OBLIGATORIO - ejemplo2@email.com'],
        'recipient_first_name': ['OBLIGATORIO - Juan', 'OBLIGATORIO - María'],
        'recipient_last_name': ['OBLIGATORIO - Pérez García', 'OBLIGATORIO - López Rodríguez'],
        'country_code': ['OBLIGATORIO - MX', 'OBLIGATORIO - AR'],
        'phone_number': ['OBLIGATORIO - 5512345678', 'OBLIGATORIO - 1145678901'],
        'government_id': ['OBLIGATORIO - FEVP010317HJCRZTA5', 'OBLIGATORIO - 78456321989'],
        'issue_date': ['OPCIONAL - 3/11/2025', 'OPCIONAL - 13/11/2025'],
        'expiration_date': ['OPCIONAL - 13/11/2026', ''],
        'description': [course_description or 'OPCIONAL - Descripción del curso heredada', ''],
        'notes': ['OPCIONAL - Excelente desempeño', ''],
    }
    
    df = pd.DataFrame(template_data)
    
    # Crear DataFrame con lista de países disponibles
    countries = Country.objects.all().order_by('name')
    countries_data = {
        'Código (usar este)': [c.code for c in countries],
        'País': [c.name for c in countries],
        'Nombre en Inglés': [c.english_name or '' for c in countries],
        'Código telefónico': [c.phone_code for c in countries],
    }
    df_countries = pd.DataFrame(countries_data)
    
    # Crear archivo Excel en memoria
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, sheet_name='Certificados', index=False)
        df_countries.to_excel(writer, sheet_name='Códigos de Países', index=False, startrow=1)
        
        workbook = writer.book
        worksheet_certs = writer.sheets['Certificados']
        worksheet_countries = writer.sheets['Códigos de Países']
        
        header_format = workbook.add_format({
            'bold': True,
            'bg_color': '#4472C4',
            'font_color': 'white',
            'border': 1
        })
        
        header_format_countries = workbook.add_format({
            'bold': True,
            'bg_color': '#70AD47',
            'font_color': 'white',
            'border': 1
        })
        
        note_format = workbook.add_format({
            'italic': True,
            'text_wrap': True,
            'bg_color': '#FFF2CC',
            'border': 1
        })
        
        for col_num, value in enumerate(df.columns.values):
            worksheet_certs.write(0, col_num, value, header_format)
        
        worksheet_countries.merge_range('A1:D1', 
            '📋 Usa el código de la columna "Código (usar este)" en tu archivo de certificados. '
            'Ejemplo: MX para México, AR para Argentina, US para Estados Unidos, etc.',
            note_format)
        
        for col_num, value in enumerate(df_countries.columns.values):
            worksheet_countries.write(1, col_num, value, header_format_countries)
        
        worksheet_certs.set_column('A:A', 25)
        worksheet_certs.set_column('B:C', 20)
        worksheet_certs.set_column('D:D', 12)
        worksheet_certs.set_column('E:E', 15)
        worksheet_certs.set_column('F:J', 18)
        
        worksheet_countries.set_column('A:A', 18)
        worksheet_countries.set_column('B:C', 30)
        worksheet_countries.set_column('D:D', 18)
        
        worksheet_countries.set_row(0, 30)
    
    output.seek(0)
    
    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename=plantilla_certificados_volumen.xlsx'
    
    return response