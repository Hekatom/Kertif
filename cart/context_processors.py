from .models import Cart

def cart_processor(request):
    """Agrega información del carrito al contexto global"""
    cart_items_count = 0
    
    if request.user.is_authenticated:
        try:
            cart = Cart.objects.get(user=request.user)
            cart_items_count = cart.get_items_count()
        except Cart.DoesNotExist:
            pass
    
    return {
        'cart_items_count': cart_items_count
    }