from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages


def staff_required(view_func):
    """
    Allows access to staff users and superusers.
    Used for the general management dashboard.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('account_login')
        if not (request.user.is_staff or request.user.is_superuser):
            messages.error(request, 'You do not have permission to access this area.')
            return redirect('home')
        return view_func(request, *args, **kwargs)
    return wrapper


def superuser_required(view_func):
    """
    Allows access only to superusers.
    Used for the sensitive settings management section.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect('account_login')
        if not request.user.is_superuser:
            messages.error(request, 'This section requires superuser access.')
            return redirect('management_dashboard')
        return view_func(request, *args, **kwargs)
    return wrapper
