from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def issuer_active_required(view_func):
    """
    Decorador que verifica que el usuario tenga un IssuerProfile activo.
    Usar en vistas que requieran emisión de certificados o gestión de cursos.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Verificar autenticación
        if not request.user.is_authenticated:
            return redirect('account_login')
        
        # Verificar que tenga issuer_profile
        if not hasattr(request.user, 'issuer_profile'):
            messages.error(request, 'Necesitas un perfil de emisor para acceder a esta página.')
            return redirect('profile_completion')
        
        # Verificar que esté activo
        if not request.user.issuer_profile.is_active:
            messages.error(
                request,
                'Tu cuenta de emisor no está activa. Completa tu pago para activarla.'
            )
            return redirect('issuer_profile')
        
        # Si todo está bien, ejecutar la vista
        return view_func(request, *args, **kwargs)
    
    return wrapper


def issuer_profile_required(view_func):
    """
    Decorador que solo verifica que exista IssuerProfile (sin verificar is_active).
    Útil para vistas como edición de perfil donde el usuario debe poder acceder
    incluso si su cuenta está inactiva.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('account_login')
        
        if not hasattr(request.user, 'issuer_profile'):
            messages.error(request, 'Necesitas un perfil de emisor.')
            return redirect('profile_completion')
        
        return view_func(request, *args, **kwargs)
    
    return wrapper