from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.db.models import Count
from django.db import transaction
from base.models import Language, Country, PhoneNumber
from .models import IssuerProfile, RecipientProfile, ProfileLanguageRel, ProfilePhoneNumberRel
from certificates.models import Certificate
from urllib.parse import urlparse
import base64
from django.core.files.base import ContentFile
from io import BytesIO
from PIL import Image
from django.contrib.auth import logout as auth_logout
from django.utils.translation import gettext
from django.views.decorators.http import require_POST
from profiles.decorators import issuer_profile_required
from verifications.models import Verification
from django.http import JsonResponse
import json



# ============================================================================
# PROFILE COMPLETION VIEW
# ============================================================================


def base64_to_file(base64_string, user_id, profile_type):
    """
    Convierte base64 a archivo Django con nombre específico.
    OPTIMIZADO: Sin recompresión ya que la imagen viene pre-procesada del frontend.
    
    Args:
        base64_string: String base64 de la imagen (ya viene en 500x500px y comprimida)
        user_id: ID del usuario
        profile_type: 'issuer' o 'recipient'
    
    Returns:
        ContentFile con nombre: issuer_<user_id>.jpg o recipient_<user_id>.jpg
    """
    if not base64_string:
        return None
    
    try:
        # Separar metadata y datos
        format_part, imgstr = base64_string.split(';base64,')
        
        # Decodificar base64 directamente (SIN PIL, SIN recompresión)
        img_data = base64.b64decode(imgstr)
        
        # Determinar extensión del formato original
        if 'jpeg' in format_part or 'jpg' in format_part:
            ext = 'jpg'
        elif 'png' in format_part:
            ext = 'png'
        else:
            ext = 'jpg'  # Default a JPEG
        
        # Nombre específico según tipo de perfil
        filename = f"{profile_type}_{user_id}.{ext}"
        
        # Retornar directamente sin procesar (la imagen ya viene optimizada del frontend)
        return ContentFile(img_data, name=filename)
    
    except Exception as e:
        print(f"Error al procesar imagen base64: {e}")
        return None


@login_required
def profile_completion(request):
    """
    Complete user profile after signup.
    Creates or updates both IssuerProfile and RecipientProfile.
    """
    user = request.user
    
    # Asegurar username "User<ID>"
    if not user.username.startswith("User"):
        user.username = f"User{user.id}"
        user.save()
    
    # Obtener perfiles existentes
    issuer_profile = getattr(user, "issuer_profile", None)
    recipient_profile = getattr(user, "recipient_profile", None)
    
    # Si ya están completos → dashboard
    if (
        issuer_profile and recipient_profile
        and issuer_profile.is_completed
        and recipient_profile.is_completed
    ):
        messages.info(request, gettext('Your profile is already complete.'))
        return redirect('issuer_dashboard')
    
    # -----------------------------------------------------
    # POST: procesar datos enviados
    # -----------------------------------------------------
    if request.method == 'POST':
        # Leer imágenes recortadas en base64 (OBLIGATORIAS si se seleccionó archivo)
        base64_issuer = request.POST.get("profile_picture_cropped")
        base64_recipient = request.POST.get("recipient_profile_picture_cropped")
        
        # Verificar si se intentó subir imagen sin recortar
        if request.FILES.get('profile_picture') and not base64_issuer:
            messages.error(request, gettext('You must crop the issuer image before continuing.'))
            return redirect('profile_completion')
        
        if request.FILES.get('recipient_profile_picture') and not base64_recipient:
            messages.error(request, gettext('You must crop the recipient image before continuing.'))
            return redirect('profile_completion')
        
        # Convertir base64 → archivo Django con nombres específicos Y COMPRESIÓN
        cropped_issuer_file = base64_to_file(base64_issuer, user.id, "issuer")
        cropped_recipient_file = base64_to_file(base64_recipient, user.id, "recipient")
        
        same_data = request.POST.get('same_data') == 'yes'
        
        # Datos del Issuer (siempre obligatorios)
        name = request.POST.get('name', '').strip()
        country_id = request.POST.get('country_code')
        phone_number = request.POST.get('phone_number', '').strip()
        website = request.POST.get('website', '').strip()
        linkedin_link = request.POST.get('linkedin_link', '').strip()
        language_ids = request.POST.getlist('languages')
        
        if not name or not country_id or not phone_number or not language_ids:
            messages.error(request, gettext('Please complete all required fields.'))
            return redirect('profile_completion')

        # Validate FK references up-front so bad input becomes a friendly error, not a raw 500.
        if not (str(country_id).isdigit() and Country.objects.filter(id=country_id).exists()):
            messages.error(request, gettext('The selected country is not valid.'))
            return redirect('profile_completion')
        if (not all(str(l).isdigit() for l in language_ids)
                or Language.objects.filter(id__in=language_ids).count() != len(set(language_ids))):
            messages.error(request, gettext('One or more selected languages are not valid.'))
            return redirect('profile_completion')

        try:
            with transaction.atomic():
                # ======================================================
                # ✅ ISSUER PROFILE
                # ======================================================
                if issuer_profile:
                    issuer_profile.name = name
                    issuer_profile.website = website
                    issuer_profile.linkedin_link = linkedin_link
                    if cropped_issuer_file:
                        issuer_profile.profile_picture = cropped_issuer_file
                    issuer_profile.save()
                else:
                    issuer_profile = IssuerProfile.objects.create(
                        user=user,
                        name=name,
                        email=user.email,
                        website=website,
                        linkedin_link=linkedin_link,
                        profile_picture=cropped_issuer_file
                    )
                
                # Phone issuer
                issuer_phone, _ = PhoneNumber.objects.get_or_create(
                    country_id=country_id,
                    phone_number=phone_number
                )
                ProfilePhoneNumberRel.objects.update_or_create(
                    issuer_profile=issuer_profile,
                    defaults={'phone_number': issuer_phone}
                )
                
                # Languages issuer
                ProfileLanguageRel.objects.filter(issuer_profile=issuer_profile).delete()
                for lang_id in language_ids:
                    ProfileLanguageRel.objects.create(
                        issuer_profile=issuer_profile,
                        language_id=lang_id
                    )
                
                # ======================================================
                # ✅ RECIPIENT PROFILE (misma info que issuer)
                # ======================================================
                if same_data:
                    if recipient_profile:
                        recipient_profile.name = name
                        recipient_profile.last_name = ""
                        recipient_profile.website = website
                        recipient_profile.linkedin_link = linkedin_link
                        if cropped_recipient_file:
                            recipient_profile.profile_picture = cropped_recipient_file
                        elif cropped_issuer_file:
                            # Reuse the issuer image; rewind first — saving the issuer profile above
                            # consumed the file pointer, which would otherwise save a blank image.
                            cropped_issuer_file.seek(0)
                            recipient_profile.profile_picture.save(
                                f"recipient_{user.id}.png",
                                cropped_issuer_file.file,
                                save=False
                            )
                        recipient_profile.save()
                    else:
                        # Si usa misma imagen, crear copia con nombre recipient
                        recipient_picture = cropped_recipient_file
                        if not recipient_picture and cropped_issuer_file:
                            cropped_issuer_file.seek(0)  # rewind before reading (issuer save consumed it)
                            recipient_picture = ContentFile(
                                cropped_issuer_file.read(),
                                name=f"recipient_{user.id}.png"
                            )
                            cropped_issuer_file.seek(0)  # Reset file pointer
                        
                        recipient_profile = RecipientProfile.objects.create(
                            user=user,
                            name=name,
                            last_name="",
                            email=user.email,
                            website=website,
                            linkedin_link=linkedin_link,
                            profile_picture=recipient_picture
                        )
                    
                    # Phone recipient = issuer
                    ProfilePhoneNumberRel.objects.update_or_create(
                        recipient_profile=recipient_profile,
                        defaults={'phone_number': issuer_phone}
                    )
                    
                    # Languages recipient = issuer
                    ProfileLanguageRel.objects.filter(recipient_profile=recipient_profile).delete()
                    for lang_id in language_ids:
                        ProfileLanguageRel.objects.create(
                            recipient_profile=recipient_profile,
                            language_id=lang_id
                        )
                
                # ======================================================
                # ✅ RECIPIENT PROFILE (datos distintos)
                # ======================================================
                else:
                    # Nombres separados
                    recipient_first = request.POST.get('recipient_first_name', '').strip()
                    recipient_last = request.POST.get('recipient_last_name', '').strip()
                    
                    # Si no escribió nombre(s), usamos el nombre del issuer
                    if not recipient_first:
                        recipient_first = name
                    
                    # País/telefono
                    recipient_country_id = request.POST.get('recipient_country_code') or country_id
                    recipient_phone_number = (
                        request.POST.get('recipient_phone_number', '').strip() or phone_number
                    )
                    
                    # Redes / web
                    recipient_website = request.POST.get('recipient_website', '').strip() or website
                    recipient_linkedin = request.POST.get('recipient_linkedin_link', '').strip() or linkedin_link
                    
                    # Idiomas
                    recipient_language_ids = request.POST.getlist('recipient_languages') or language_ids

                    # Validate recipient FK references too (fall back to the validated issuer values).
                    if not (str(recipient_country_id).isdigit()
                            and Country.objects.filter(id=recipient_country_id).exists()):
                        recipient_country_id = country_id
                    if (not all(str(l).isdigit() for l in recipient_language_ids)
                            or Language.objects.filter(id__in=recipient_language_ids).count()
                            != len(set(recipient_language_ids))):
                        recipient_language_ids = language_ids

                    if recipient_profile:
                        recipient_profile.name = recipient_first
                        recipient_profile.last_name = recipient_last or ""
                        recipient_profile.website = recipient_website
                        recipient_profile.linkedin_link = recipient_linkedin
                        if cropped_recipient_file:
                            recipient_profile.profile_picture = cropped_recipient_file
                        recipient_profile.save()
                    else:
                        recipient_profile = RecipientProfile.objects.create(
                            user=user,
                            name=recipient_first,
                            last_name=recipient_last or "",
                            email=user.email,
                            website=recipient_website,
                            linkedin_link=recipient_linkedin,
                            profile_picture=cropped_recipient_file
                        )
                    
                    # Phone recipient
                    recipient_phone, _ = PhoneNumber.objects.get_or_create(
                        country_id=recipient_country_id,
                        phone_number=recipient_phone_number
                    )
                    ProfilePhoneNumberRel.objects.update_or_create(
                        recipient_profile=recipient_profile,
                        defaults={'phone_number': recipient_phone}
                    )
                    
                    # Languages
                    ProfileLanguageRel.objects.filter(recipient_profile=recipient_profile).delete()
                    for lang_id in recipient_language_ids:
                        ProfileLanguageRel.objects.create(
                            recipient_profile=recipient_profile,
                            language_id=lang_id
                        )
                
                # ======================================================
                # ✅ Marcar perfiles como completos
                # ======================================================
                issuer_profile.is_completed = True
                issuer_profile.save()
                recipient_profile.is_completed = True
                recipient_profile.save()
                
                # ======================================================
                # ✅ Certificados pendientes
                # ======================================================
                from certificates.models import Certificate
                pending_certificates = Certificate.objects.filter(
                    recipient_email=user.email,
                    recipient__isnull=True,
                    unlinked_certificate=False
                ).count()
                
                if pending_certificates > 0:
                    messages.success(
                        request,
                        gettext('Profile completed! We found %(count)s certificate(s) issued to your email.') % {'count': pending_certificates}
                    )
                    return redirect('recipient_certificate_relation')
                
                messages.success(request, gettext('Profile completed successfully!'))
                return redirect('issuer_dashboard')
        
        except Exception as e:
            messages.error(request, gettext('Error completing the profile: %(error)s') % {'error': str(e)})
            return redirect('profile_completion')

    # -----------------------------------------------------
    # GET
    # -----------------------------------------------------
    context = {
        'countries': Country.objects.all().order_by('name'),
        'languages': Language.objects.all().order_by('name'),
        'issuer_profile': issuer_profile,
        'recipient_profile': recipient_profile,
    }
    return render(request, 'profiles/profile_completion.html', context)



# ============================================================================
# PUBLIC PROFILE VIEWS
# ============================================================================

def public_issuer_profile(request, profile_id):
    """
    Public view of an issuer profile.
    Shows courses created, certificates issued, and profile information.
    """
    issuer_profile = get_object_or_404(
        IssuerProfile.objects.select_related('user').prefetch_related(
            'language_relations__language',
            'phone_number_relations__phone_number__country',
            'courses'
        ),
        id=profile_id
    )
    
    # Get profile languages
    languages = [rel.language for rel in issuer_profile.language_relations.all()]
    
    # Get phone numbers
    phone_numbers = [rel.phone_number for rel in issuer_profile.phone_number_relations.all()]
    
    # Get courses created by this issuer
    courses = issuer_profile.courses.all()[:10]  # Show latest 10 courses
    
    # Get total certificates issued
    total_certificates = sum(course.certificates.count() for course in issuer_profile.courses.all())
    
    # Get issuer certificates (type = issuer-certificate)
    issuer_certificates = Certificate.objects.filter(
        recipient_email=issuer_profile.email,
        certificate_type__slug='issuer-certificate'
    ).select_related(
        'course',
        'certificate_type'
    ).prefetch_related(
        'course__validity_institutions__official_validity_institution'
    ).order_by('-issue_date')
    
    # Group certificates in slides of 3 for desktop
    certificates_slides = []
    issuer_certs_list = list(issuer_certificates)
    for i in range(0, len(issuer_certs_list), 3):
        certificates_slides.append(issuer_certs_list[i:i+3])
    
    context = {
        'profile': issuer_profile,
        'languages': languages,
        'phone_numbers': phone_numbers,
        'courses': courses,
        'total_courses': issuer_profile.courses.count(),
        'total_certificates': total_certificates,
        'issuer_certificates': issuer_certificates,
        'certificates_slides': certificates_slides,
        'page_title': gettext('Profile of %(name)s') % {'name': issuer_profile.name},
    }
    
    return render(request, 'profiles/public_issuer_profile.html', context)


def public_recipient_profile(request, profile_id):
    """
    Public view of a recipient profile.
    Shows certificates received and profile information.
    """
    recipient_profile = get_object_or_404(
        RecipientProfile.objects.select_related('user').prefetch_related(
            'language_relations__language',
            'phone_number_relations__phone_number__country'
        ),
        id=profile_id
    )
    
    # Get profile languages
    languages = [rel.language for rel in recipient_profile.language_relations.all()]
    
    # Get phone numbers
    phone_numbers = [rel.phone_number for rel in recipient_profile.phone_number_relations.all()]
    
    # Get certificates received by this user
    certificates = recipient_profile.user.certificates.select_related(
        'course', 'status'
    ).all()[:10]  # Show latest 10 certificates
    
    context = {
        'profile': recipient_profile,
        'languages': languages,
        'phone_numbers': phone_numbers,
        'certificates': certificates,
        'total_certificates': recipient_profile.user.certificates.count(),
        'page_title': gettext('Profile of %(name)s') % {'name': recipient_profile.name},
    }
    
    return render(request, 'profiles/public_recipient_profile.html', context)


# ============================================================================
# PRIVATE PROFILE EDIT VIEWS
# ============================================================================

@login_required
@issuer_profile_required
def issuer_profile(request):
    """
    Edit issuer profile.
    Allows the user to update their issuer information.
    """
    try:
        issuer_profile = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')

    if request.method == 'POST':
        # Leer imagen recortada en base64
        base64_cropped = request.POST.get("profile_picture_cropped", "").strip()

        # Verificar si se intentó subir imagen sin recortar
        if request.FILES.get('profile_picture') and not base64_cropped:
            messages.error(request, gettext('You must crop the image before continuing.'))
            return redirect('issuer_profile')
        
        try:
            with transaction.atomic():
                # Update basic info
                issuer_profile.name = request.POST.get('name', '').strip()
                issuer_profile.website = request.POST.get('website', '').strip()
                issuer_profile.linkedin_link = request.POST.get('linkedin_link', '').strip()
                
                # Normalizar URLs (agrega https:// si falta)
                if issuer_profile.website and not urlparse(issuer_profile.website).scheme:
                    issuer_profile.website = 'https://' + issuer_profile.website
                if issuer_profile.linkedin_link and not urlparse(issuer_profile.linkedin_link).scheme:
                    issuer_profile.linkedin_link = 'https://' + issuer_profile.linkedin_link
                
                # Handle remove picture PRIMERO (antes de intentar guardar nueva)
                remove_picture = request.POST.get('remove_picture', 'false')
                if remove_picture == 'true':
                    if issuer_profile.profile_picture:
                        # Eliminar archivo físico
                        issuer_profile.profile_picture.delete(save=False)
                    issuer_profile.profile_picture = None
                
                # Handle cropped profile picture (solo si NO se está eliminando)
                elif base64_cropped:
                    # Eliminar imagen anterior ANTES de crear nueva (libera espacio)
                    if issuer_profile.profile_picture:
                        old_path = issuer_profile.profile_picture.path
                        issuer_profile.profile_picture.delete(save=False)
                    
                    cropped_file = base64_to_file(base64_cropped, request.user.id, "issuer")
                    if cropped_file:
                        issuer_profile.profile_picture = cropped_file
                    else:
                        messages.error(request, gettext('Error processing the image. Try a different image.'))
                        return redirect('issuer_profile')
                
                # Guardar perfil con imagen actualizada
                issuer_profile.save()
                
                # Update phone number
                country_id = request.POST.get('country_code')
                phone_number = request.POST.get('phone_number', '').strip()
                
                if country_id and phone_number:
                    # Delete old phone relations
                    issuer_profile.phone_number_relations.all().delete()
                    
                    # Create new phone number
                    phone, created = PhoneNumber.objects.get_or_create(
                        country_id=country_id,
                        phone_number=phone_number
                    )
                    
                    # Create relation
                    ProfilePhoneNumberRel.objects.create(
                        issuer_profile=issuer_profile,
                        phone_number=phone
                    )
                
                # Update languages
                language_ids = request.POST.getlist('languages')
                if language_ids:
                    # Delete old language relations
                    issuer_profile.language_relations.all().delete()
                    
                    # Create new language relations
                    for language_id in language_ids:
                        ProfileLanguageRel.objects.create(
                            issuer_profile=issuer_profile,
                            language_id=language_id
                        )
            
            messages.success(request, gettext('Profile updated successfully.'))
            return redirect('issuer_profile')

        except Exception as e:
            messages.error(request, gettext('Error updating the profile: %(error)s') % {'error': str(e)})
            return redirect('issuer_profile')
    
    # GET request
    # Get current data
    languages = [rel.language for rel in issuer_profile.language_relations.all()]
    phone_relation = issuer_profile.phone_number_relations.first()

    # Obtener la verificación si existe
    verification = None
    try:
        issuer = request.user.issuer_profile
        verification = Verification.objects.filter(
            issuer_profile=issuer
        ).order_by('-creation_date').first()
    except:
        pass
    
    context = {
        'profile': issuer_profile,
        'all_languages': Language.objects.all(),
        'all_countries': Country.objects.all(),
        'profile_languages': languages,
        'phone_relation': phone_relation,
        'page_title': gettext('Edit Issuer Profile'),
        'verification': verification,
    }
    
    return render(request, 'profiles/issuer_profile.html', context)


@login_required
def recipient_profile(request):
    """
    Edit recipient profile.
    Allows the user to update their recipient information.
    """
    try:
        recipient_profile = request.user.recipient_profile
    except RecipientProfile.DoesNotExist:
        messages.error(request, gettext('You do not have a recipient profile.'))
        return redirect('profile_completion')

    if request.method == 'POST':
        # Leer imagen recortada en base64
        base64_cropped = request.POST.get("profile_picture_cropped", "").strip()

        # Verificar si se intentó subir imagen sin recortar
        if request.FILES.get('profile_picture') and not base64_cropped:
            messages.error(request, gettext('You must crop the image before continuing.'))
            return redirect('recipient_profile')
        
        try:
            with transaction.atomic():
                # Update basic info
                recipient_profile.name = request.POST.get('name', '').strip()
                recipient_profile.last_name = request.POST.get('last_name', '').strip()
                recipient_profile.website = request.POST.get('website', '').strip()
                recipient_profile.linkedin_link = request.POST.get('linkedin_link', '').strip()
                
                # Normalizar URLs (agrega https:// si falta)
                if recipient_profile.website and not urlparse(recipient_profile.website).scheme:
                    recipient_profile.website = 'https://' + recipient_profile.website
                if recipient_profile.linkedin_link and not urlparse(recipient_profile.linkedin_link).scheme:
                    recipient_profile.linkedin_link = 'https://' + recipient_profile.linkedin_link
                
                # Handle remove picture PRIMERO (antes de intentar guardar nueva)
                remove_picture = request.POST.get('remove_picture', 'false')
                if remove_picture == 'true':
                    if recipient_profile.profile_picture:
                        # Eliminar archivo físico
                        recipient_profile.profile_picture.delete(save=False)
                    recipient_profile.profile_picture = None
                
                # Handle cropped profile picture (solo si NO se está eliminando)
                elif base64_cropped:
                    cropped_file = base64_to_file(base64_cropped, request.user.id, "recipient")
                    if cropped_file:
                        # Eliminar imagen anterior si existe
                        if recipient_profile.profile_picture:
                            recipient_profile.profile_picture.delete(save=False)
                        recipient_profile.profile_picture = cropped_file
                    else:
                        messages.error(request, gettext('Error processing the image. Try a different image.'))
                        return redirect('recipient_profile')
                
                # Guardar perfil con imagen actualizada
                recipient_profile.save()
                
                # Update phone number
                country_id = request.POST.get('country_code')
                phone_number = request.POST.get('phone_number', '').strip()
                
                if country_id and phone_number:
                    # Delete old phone relations
                    recipient_profile.phone_number_relations.all().delete()
                    
                    # Create new phone number
                    phone, created = PhoneNumber.objects.get_or_create(
                        country_id=country_id,
                        phone_number=phone_number
                    )
                    
                    # Create relation
                    ProfilePhoneNumberRel.objects.create(
                        recipient_profile=recipient_profile,
                        phone_number=phone
                    )
                
                # Update languages
                language_ids = request.POST.getlist('languages')
                if language_ids:
                    # Delete old language relations
                    recipient_profile.language_relations.all().delete()
                    
                    # Create new language relations
                    for language_id in language_ids:
                        ProfileLanguageRel.objects.create(
                            recipient_profile=recipient_profile,
                            language_id=language_id
                        )
            
            messages.success(request, gettext('Profile updated successfully.'))
            return redirect('recipient_profile')

        except Exception as e:
            messages.error(request, gettext('Error updating the profile: %(error)s') % {'error': str(e)})
            return redirect('recipient_profile')
    
    # GET request
    # Get current data
    languages = [rel.language for rel in recipient_profile.language_relations.all()]
    phone_relation = recipient_profile.phone_number_relations.first()
    
    context = {
        'profile': recipient_profile,
        'all_languages': Language.objects.all(),
        'all_countries': Country.objects.all(),
        'profile_languages': languages,
        'phone_relation': phone_relation,
        'page_title': gettext('Edit Recipient Profile'),
    }
    
    return render(request, 'profiles/recipient_profile.html', context)

@require_POST
@login_required
def instant_logout(request):
    """Logout instantáneo sin confirmación"""
    auth_logout(request)
    messages.success(request, gettext('You have signed out successfully.'))
    return redirect('home')

@login_required
@require_POST
def deactivate_account(request):
    """
    Desactivar cuenta del usuario - elimina información sensible pero mantiene
    datos necesarios para los certificados
    """
    try:
        data = json.loads(request.body)
        reason = data.get('reason', 'No especificado')
        confirmation = data.get('confirmation', False)
        
        if not confirmation:
            return JsonResponse({
                'success': False,
                'message': gettext('You must confirm that you have read and accepted the conditions.')
            }, status=400)
        
        user = request.user
        
        with transaction.atomic():
            # ============================================================
            # DESACTIVAR ISSUER PROFILE
            # ============================================================
            try:
                issuer_profile = user.issuer_profile
                
                # Marcar como desactivado
                issuer_profile.has_been_deactivated = True
                issuer_profile.deactivation_date = timezone.now()
                issuer_profile.deactivation_reason = reason
                
                # Desactivar cuenta
                issuer_profile.is_active = False
                issuer_profile.is_completed = False
                
                # Eliminar información sensible
                issuer_profile.website = None
                issuer_profile.linkedin_link = None
                
                # Mantener: name, email, profile_picture (necesarios para certificados)
                
                issuer_profile.save()
                
                # Eliminar relaciones de idiomas y teléfonos
                issuer_profile.language_relations.all().delete()
                issuer_profile.phone_number_relations.all().delete()
                
            except IssuerProfile.DoesNotExist:
                pass
            
            # ============================================================
            # DESACTIVAR RECIPIENT PROFILE
            # ============================================================
            try:
                recipient_profile = user.recipient_profile
                
                # Marcar como desactivado
                recipient_profile.has_been_deactivated = True
                recipient_profile.deactivation_date = timezone.now()
                recipient_profile.deactivation_reason = reason
                
                # Desactivar cuenta
                recipient_profile.is_completed = False
                
                # Eliminar información sensible
                recipient_profile.website = None
                recipient_profile.linkedin_link = None
                
                # Mantener: name, last_name, email, profile_picture (necesarios para certificados)
                
                recipient_profile.save()
                
                # Eliminar relaciones de idiomas y teléfonos
                recipient_profile.language_relations.all().delete()
                recipient_profile.phone_number_relations.all().delete()
                
            except RecipientProfile.DoesNotExist:
                pass
        
        return JsonResponse({
            'success': True,
            'message': gettext('Your account has been deactivated successfully.')
        })
        
    except json.JSONDecodeError:
        return JsonResponse({
            'success': False,
            'message': gettext('Error processing the request.')
        }, status=400)
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': gettext('Error deactivating the account: %(error)s') % {'error': str(e)}
        }, status=500)


@login_required
def account_settings(request):
    """
    Vista de configuración de cuenta donde el usuario puede desactivar su cuenta
    """
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')

    context = {
        'page_title': gettext('Account Settings'),
        'issuer': issuer,
    }
    
    return render(request, 'profiles/account_settings.html', context)