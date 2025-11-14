from django.shortcuts import redirect
from django.urls import reverse, resolve
from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist


class ProfileCompletionMiddleware:
    """
    Middleware to ensure users complete their profile after signup.
    Runs FIRST and is mandatory for all users.
    """

    def __init__(self, get_response):
        self.get_response = get_response

        # ✅ Nombres de URL exentas (mucho más seguro que usar path.startswith)
        self.exempt_names = {
            'profile_completion',
            'home',
            'account_login',
            'account_logout',
            'instant_logout',
        }

        # Prefijos exentos (estáticos y admin)
        self.exempt_prefixes = [
            '/admin/',
            '/static/',
            '/media/',
            '/accounts/',    # allauth
        ]

    def __call__(self, request):

        # ✅ Si no está autenticado → no aplica
        if not request.user.is_authenticated:
            return self.get_response(request)

        # ✅ Staff y superuser ignoran middleware
        if request.user.is_staff or request.user.is_superuser:
            return self.get_response(request)

        # ✅ Rutas con prefijo exento
        if any(request.path.startswith(p) for p in self.exempt_prefixes):
            return self.get_response(request)

        # ✅ Obtener nombre de URL actual de manera segura
        try:
            resolved = resolve(request.path)
            current_url_name = resolved.url_name
        except Exception:
            current_url_name = None

        # ✅ URLs exentas por nombre
        if current_url_name in self.exempt_names:
            return self.get_response(request)

        # ✅ Verificar perfiles completos
        user = request.user
        try:
            issuer_profile = user.issuer_profile
            recipient_profile = user.recipient_profile

            if not issuer_profile.is_completed or not recipient_profile.is_completed:
                messages.warning(
                    request,
                    'Por favor completa tu perfil para continuar.'
                )
                return redirect('profile_completion')

        except ObjectDoesNotExist:
            # Si los perfiles no existen (cosa rara gracias a signals) → completar
            messages.warning(
                request,
                'Por favor completa tu perfil para continuar.'
            )
            return redirect('profile_completion')

        return self.get_response(request)



class IssuerActivationMiddleware:
    """
    Middleware to verify that issuer profiles are active when accessing issuer functionality.
    This runs SECOND, after profiles are confirmed to be completed.
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        
        # URLs that don't require active issuer
        self.exempt_urls = [
            reverse('profile_completion'),
            reverse('account_logout'),
            reverse('instant_logout'),
            reverse('issuer_profile'),  # Permitir ver perfil para saber por qué está inactivo
            reverse('recipient_profile'),
            reverse('home'),
            '/admin/',
            '/static/',
            '/media/',
            '/accounts/',  # Rutas de allauth
        ]
        
        # URLs que requieren issuer activo (paths que empiezan con estos prefijos)
        self.issuer_required_prefixes = [
            '/certificates/issuer/',
            '/courses/',
            reverse('issuer_dashboard'),
            reverse('issuer_certificate_list'),
        ]
    
    def __call__(self, request):
        # Skip if user is not authenticated
        if not request.user.is_authenticated:
            return self.get_response(request)
        
        # Skip if accessing exempt URLs
        if any(request.path.startswith(url) for url in self.exempt_urls):
            return self.get_response(request)
        
        # Skip for staff/superuser
        if request.user.is_staff or request.user.is_superuser:
            return self.get_response(request)
        
        # Verificar si está intentando acceder a funcionalidad de emisor
        is_accessing_issuer_functionality = any(
            request.path.startswith(prefix) 
            for prefix in self.issuer_required_prefixes
        )
        
        # Si está accediendo a funcionalidad de emisor, verificar que esté activo
        if is_accessing_issuer_functionality:
            try:
                issuer_profile = request.user.issuer_profile
                
                if not issuer_profile.is_active:
                    messages.error(
                        request, 
                        'Tu cuenta de emisor no está activa. Contacta al administrador para activarla.'
                    )
                    return redirect('issuer_profile')
                    
            except Exception:
                # Si no tiene perfil de emisor, redirigir al perfil
                messages.error(request, 'No tienes un perfil de emisor.')
                return redirect('home')
        
        return self.get_response(request)