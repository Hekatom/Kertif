from django.db.models.signals import post_save
from django.dispatch import receiver
from django.contrib.auth.models import User
from allauth.account.signals import user_signed_up
from allauth.socialaccount.signals import pre_social_login
from .models import IssuerProfile, RecipientProfile


@receiver(post_save, sender=User)
def create_user_profiles(sender, instance, created, **kwargs):
    """
    Automatically create both IssuerProfile and RecipientProfile when a User is created.
    Los perfiles se crean pero NO se marcan como completos (is_completed=False).
    """
    if created:
        email = instance.email or ''
        
        # Intentar obtener nombre del User
        if instance.first_name and instance.last_name:
            name = f"{instance.first_name} {instance.last_name}".strip()
        elif instance.first_name:
            name = instance.first_name
        else:
            # Fallback: username o parte del email
            name = instance.username or email.split('@')[0] or 'Usuario'
        
        # Crear IssuerProfile (sin marcar como completo)
        if not hasattr(instance, 'issuer_profile'):
            IssuerProfile.objects.create(
                user=instance,
                name=name,
                email=email,
                is_completed=False  # IMPORTANTE: Forzar completar perfil
            )
        
        # Crear RecipientProfile (sin marcar como completo)
        if not hasattr(instance, 'recipient_profile'):
            RecipientProfile.objects.create(
                user=instance,
                name=instance.first_name or name,
                last_name=instance.last_name or '',
                email=email,
                is_completed=False  # IMPORTANTE: Forzar completar perfil
            )


@receiver(user_signed_up)
def populate_profile_from_social(sender, request, user, **kwargs):
    """
    Populate profile data from social account information.
    Se ejecuta después de que allauth crea un usuario desde login social.
    
    IMPORTANTE: NO marcamos is_completed=True para forzar a completar el perfil.
    """
    sociallogin = kwargs.get('sociallogin')
    
    if not sociallogin:
        return
    
    extra_data = sociallogin.account.extra_data
    provider = sociallogin.account.provider
    
    # Extraer datos según el provider
    profile_picture_url = None
    linkedin_url = None
    
    # Google
    if provider == 'google':
        profile_picture_url = extra_data.get('picture')
        
    # GitHub (por si lo agregas después)
    elif provider == 'github':
        profile_picture_url = extra_data.get('avatar_url')
        
    # Facebook (por si lo agregas después)
    elif provider == 'facebook':
        picture_data = extra_data.get('picture', {})
        if isinstance(picture_data, dict):
            profile_picture_url = picture_data.get('data', {}).get('url')
    
    # LinkedIn
    elif provider == 'linkedin_oauth2':
        linkedin_url = extra_data.get('publicProfileUrl')
        # LinkedIn profile picture
        profile_pic = extra_data.get('profilePicture', {})
        if isinstance(profile_pic, dict):
            display_image = profile_pic.get('displayImage~', {})
            elements = display_image.get('elements', [])
            if elements:
                identifiers = elements[0].get('identifiers', [])
                if identifiers:
                    profile_picture_url = identifiers[0].get('identifier')
    
    # Microsoft
    elif provider == 'microsoft':
        # Microsoft no proporciona foto directamente en extra_data
        # Se necesita una llamada adicional a Graph API si se quiere la foto
        pass
    
    # Actualizar IssuerProfile con datos sociales (si existen)
    try:
        issuer_profile = user.issuer_profile
        
        # Actualizar LinkedIn URL si está disponible
        if linkedin_url and not issuer_profile.linkedin_link:
            issuer_profile.linkedin_link = linkedin_url
        
        # NO descargamos la imagen automáticamente por ahora
        # El usuario puede agregar su foto en el profile completion
        # Si quieres descargar la foto automáticamente, necesitas agregar
        # lógica adicional con requests y ContentFile
        
        # NO marcamos is_completed=True
        issuer_profile.save()
        
    except IssuerProfile.DoesNotExist:
        pass
    
    # Actualizar RecipientProfile con datos sociales
    try:
        recipient_profile = user.recipient_profile
        
        # Actualizar LinkedIn URL si está disponible
        if linkedin_url and not recipient_profile.linkedin_link:
            recipient_profile.linkedin_link = linkedin_url
        
        # NO marcamos is_completed=True
        recipient_profile.save()
        
    except RecipientProfile.DoesNotExist:
        pass


@receiver(post_save, sender=User)
def sync_user_email_to_profiles(sender, instance, **kwargs):
    """
    Keep email in sync between User and both profiles when user is updated.
    """
    if not kwargs.get('created', False):  # Solo para usuarios existentes
        try:
            if hasattr(instance, 'issuer_profile') and instance.issuer_profile:
                if instance.email and instance.issuer_profile.email != instance.email:
                    instance.issuer_profile.email = instance.email
                    instance.issuer_profile.save()
        except IssuerProfile.DoesNotExist:
            pass
        
        try:
            if hasattr(instance, 'recipient_profile') and instance.recipient_profile:
                if instance.email and instance.recipient_profile.email != instance.email:
                    instance.recipient_profile.email = instance.email
                    instance.recipient_profile.save()
        except RecipientProfile.DoesNotExist:
            pass