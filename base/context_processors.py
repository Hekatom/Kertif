from django.conf import settings

def mercadopago_settings(request):
    """Agrega configuración de MercadoPago al contexto global"""
    return {
        'MERCADOPAGO_PUBLIC_KEY': settings.MERCADOPAGO_PUBLIC_KEY,
        'MERCADOPAGO_ENABLED': getattr(settings, 'MERCADOPAGO_ENABLED', True),
    }