from django.shortcuts import redirect
from django.urls import reverse
from .models import Cart

class EmptyCartCheckoutMiddleware:
    """Previene acceso a checkout con carrito vacío"""
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        if request.path == reverse('checkout') and request.user.is_authenticated:
            try:
                cart = Cart.objects.get(user=request.user)
                if cart.get_items_count() == 0:
                    return redirect('cart')
            except Cart.DoesNotExist:
                return redirect('cart')
        
        return self.get_response(request)