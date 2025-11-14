"""
Custom adapters for django-allauth to handle social account linking.
"""
from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib.auth.models import User
from django.contrib import messages


class CustomAccountAdapter(DefaultAccountAdapter):
    """
    Custom account adapter for regular email/password authentication.
    """
    
    def is_open_for_signup(self, request):
        """
        Permite registro normal en desarrollo.
        En producción, puedes deshabilitar esto si solo quieres OAuth.
        """
        return True  # Cambiar a False en producción si solo quieres OAuth
    
    def get_login_redirect_url(self, request):
        """
        Redirect después del login.
        """
        return '/profiles/complete/'
    
    def get_logout_redirect_url(self, request):
        """
        Redirect después del logout.
        """
        return '/'  # O la URL de tu home


class CustomSocialAccountAdapter(DefaultSocialAccountAdapter):
    """
    Custom social account adapter to handle account linking by email.
    
    Funcionalidad mejorada:
    1. Si el email ya existe, conecta automáticamente la nueva cuenta social
    2. Permite múltiples providers (Google + LinkedIn) para el mismo usuario
    3. Normaliza datos de ambos providers correctamente
    """
    
    def pre_social_login(self, request, sociallogin):
        """
        Se ejecuta antes de que el usuario inicie sesión con una cuenta social.
        Conecta automáticamente cuentas con el mismo email.
        """
        import json
        print("\n\n========== SOCIAL LOGIN DEBUG ==========")
        print("Provider:", sociallogin.account.provider)
        print("Email addresses:", sociallogin.email_addresses)
        print("Extra data:", json.dumps(sociallogin.account.extra_data, indent=2))
        print("------------------------------------------\n\n")
        
        # Si el usuario ya está autenticado, no hacemos nada
        if request.user.is_authenticated:
            return
        
        # Si no hay email, no podemos verificar duplicados
        if not sociallogin.email_addresses:
            return
        
        email = sociallogin.email_addresses[0].email.lower()
        current_provider = sociallogin.account.provider
        
        # Verificar si ya existe un usuario con este email
        try:
            existing_user = User.objects.get(email__iexact=email)
            
            # Verificar si ya tiene esta cuenta social conectada
            existing_social = existing_user.socialaccount_set.filter(
                provider=current_provider
            ).first()
            
            if existing_social:
                # Ya tiene esta cuenta social, permitir login normal
                return
            
            # Conectar esta nueva cuenta social al usuario existente
            sociallogin.connect(request, existing_user)
            
            # Mensaje informativo
            provider_names = {
                'google': 'Google',
                'linkedin': 'LinkedIn',
            }
            provider_name = provider_names.get(current_provider, current_provider.title())
            
            messages.success(
                request,
                f'Tu cuenta de {provider_name} ha sido conectada exitosamente.'
            )
            
        except User.DoesNotExist:
            # No existe usuario con este email, permitir registro normal
            pass
        except User.MultipleObjectsReturned:
            # No debería pasar si ACCOUNT_UNIQUE_EMAIL = True
            messages.error(
                request,
                'Error: Múltiples usuarios con el mismo email.'
            )
    
    def populate_user(self, request, sociallogin, data):
        """
        Poblar el objeto User con datos del provider social.
        Se ejecuta durante la creación del usuario.
        """
        print("\n\n=== POPULATE USER DEBUG ===")
        print("Provider:", sociallogin.account.provider)
        print("Extra data:", sociallogin.account.extra_data)
        print("===========================\n\n")
        
        user = super().populate_user(request, sociallogin, data)
        
        # Normalizar email
        if user.email:
            user.email = user.email.lower()
        
        # Extraer datos del provider
        extra_data = sociallogin.account.extra_data
        provider = sociallogin.account.provider
        
        # Google
        if provider == 'google':
            if not user.first_name:
                user.first_name = extra_data.get('given_name', '')
            if not user.last_name:
                user.last_name = extra_data.get('family_name', '')
            
        # LinkedIn - Estructura actualizada para OpenID Connect
        elif provider == 'linkedin':
            if not user.first_name:
                # LinkedIn puede devolver los datos de diferentes formas
                user.first_name = (
                    extra_data.get('given_name', '') or
                    extra_data.get('firstName', {}).get('localized', {}).get('en_US', '') or
                    extra_data.get('localizedFirstName', '')
                )
            if not user.last_name:
                user.last_name = (
                    extra_data.get('family_name', '') or
                    extra_data.get('lastName', {}).get('localized', {}).get('en_US', '') or
                    extra_data.get('localizedLastName', '')
                )
        
        # Generar username temporal único (se actualizará después con el ID)
        if not user.username:
            user.username = f"social_temp_{sociallogin.account.uid}"
        
        return user
    
    def save_user(self, request, sociallogin, form=None):
        """
        Guardar el usuario después de crearlo.
        """
        print("\n\n=== SAVE USER DEBUG ===")
        print("Social login:", sociallogin)
        print("Extra data:", sociallogin.account.extra_data)
        print("=======================\n\n")
        
        user = super().save_user(request, sociallogin, form)
        
        # Actualizar username a "User<ID>" después de guardar
        user.username = f"User{user.id}"
        user.save()
        
        return user
    
    def is_open_for_signup(self, request, sociallogin):
        """
        Controla si se permite el registro vía OAuth.
        """
        return True  # Siempre permitir registro social
    
    def is_auto_signup_allowed(self, request, sociallogin):
        """
        Permite auto-signup (registro automático sin form adicional).
        Retorna True siempre para evitar páginas de confirmación.
        """
        return True
    
    def get_connect_redirect_url(self, request, socialaccount):
        """
        Redirect después de conectar una cuenta social.
        """
        return '/profiles/complete/'