from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.utils.translation import gettext
from decimal import Decimal
from .models import Cart, CartItem, CartItemType
from profiles.models import IssuerProfile
from certificates.models import Certificate


@login_required
def cart_view(request):
    """Vista principal del carrito"""
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')
    
    # Obtener o crear carrito
    cart, created = Cart.objects.get_or_create(
        user=request.user,
        issuer_profile=issuer
    )
    
    # Separar items eliminables y no eliminables
    all_items = cart.items.all()
    deletable_items = all_items.filter(is_deletable=True)
    non_deletable_items = all_items.filter(is_deletable=False)
    
    context = {
        'page_title': gettext('Shopping Cart'),
        'issuer': issuer,
        'cart': cart,
        'cart_items': all_items,
        'deletable_items': deletable_items,
        'non_deletable_items': non_deletable_items,
        'has_deletable_items': deletable_items.exists(),
        'total': cart.get_total(),
        'items_count': cart.get_items_count()
    }
    
    return render(request, 'cart/cart.html', context)


@login_required
def add_to_cart(request, item_type, item_id=None):
    """Agregar item al carrito (usado internamente por otras vistas)"""
    try:
        issuer = request.user.issuer_profile
    except IssuerProfile.DoesNotExist:
        messages.error(request, gettext('You do not have an issuer profile.'))
        return redirect('profile_completion')
    
    # Obtener o crear carrito
    cart, created = Cart.objects.get_or_create(
        user=request.user,
        issuer_profile=issuer
    )
    
    cart_item_type = get_object_or_404(CartItemType, slug=item_type)
    
    if item_type == 'activation_fee':
        # Verificar si ya existe tarifa de activación
        if cart.has_activation_fee():
            messages.info(request, gettext('The activation fee is already in your cart.'))
            return redirect('cart')
        
        # Agregar tarifa de activación
        from django.conf import settings
        activation_price = getattr(settings, 'ACTIVATION_FEE', Decimal('99.00'))
        
        CartItem.objects.create(
            cart=cart,
            item_type=cart_item_type,
            is_activation_fee=True,
            activation_price=activation_price
        )
        messages.success(request, gettext('Activation fee added to the cart.'))
    
    elif item_type == 'certificate_emission':
        if not item_id:
            messages.error(request, gettext('Certificate ID not provided.'))
            return redirect('cart')

        certificate = get_object_or_404(Certificate, id=item_id)

        if CartItem.objects.filter(cart=cart, certificate=certificate).exists():
            messages.info(request, gettext('This certificate is already in your cart.'))
            return redirect('cart')

        # Use custom issuer price if configured, otherwise fall back to settings default
        from django.conf import settings
        from payments.models import IssuerPricing
        default_price = getattr(settings, 'CERTIFICATE_EMISSION_FEE', Decimal('35.00'))
        try:
            cert_price = issuer.custom_pricing.get_certificate_price()
        except IssuerPricing.DoesNotExist:
            cert_price = default_price

        CartItem.objects.create(
            cart=cart,
            item_type=cart_item_type,
            certificate=certificate,
            certificate_price=cert_price,
            quantity=1,
        )
        messages.success(request, gettext('Certificate added to the cart.'))
    
    return redirect('cart')


# cart/views.py
@login_required
def remove_from_cart(request, item_id):
    """Eliminar item del carrito"""
    cart_item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    
    # VERIFICAR SI ES ELIMINABLE
    if not cart_item.can_delete():
        messages.error(
            request,
            gettext(
                'The activation fee cannot be removed from the cart. '
                'It is required to activate your issuer account.'
            )
        )
        return redirect('cart')
    
    item_description = cart_item.get_description()
    cart_item.delete()
    
    messages.success(request, gettext('%(item)s removed from the cart.') % {'item': item_description})
    return redirect('cart')


# cart/views.py

@login_required
def clear_cart(request):
    """Vaciar el carrito completamente (excepto items imborrables)"""
    if request.method == 'POST':
        try:
            cart = Cart.objects.get(user=request.user)
            
            # Contar items eliminables antes de borrar
            deletable_items = cart.items.filter(is_deletable=True)
            deletable_count = deletable_items.count()
            
            # Verificar si hay items no eliminables
            non_deletable_items = cart.items.filter(is_deletable=False)
            non_deletable_count = non_deletable_items.count()
            
            if deletable_count == 0:
                messages.info(request, gettext('There are no removable items in your cart.'))
            else:
                # Solo eliminar items eliminables
                deletable_items.delete()

                if non_deletable_count > 0:
                    messages.success(
                        request,
                        gettext(
                            '%(deletable)s item(s) removed. '
                            '%(non_deletable)s required item(s) remain in the cart.'
                        ) % {'deletable': deletable_count, 'non_deletable': non_deletable_count}
                    )
                else:
                    messages.success(request, gettext('Cart emptied successfully (%(count)s items removed).') % {'count': deletable_count})

        except Cart.DoesNotExist:
            messages.info(request, gettext('You have no items in the cart.'))
            
        return redirect('cart')
    
    # Si no es POST, redirigir al carrito
    return redirect('cart')


@login_required
def cart_count(request):
    """API endpoint para obtener el número de items en el carrito"""
    try:
        cart = Cart.objects.get(user=request.user)
        count = cart.get_items_count()
    except Cart.DoesNotExist:
        count = 0
    
    return JsonResponse({'count': count})