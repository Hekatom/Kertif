# payments/tests.py

from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from decimal import Decimal
from unittest.mock import patch, MagicMock

from profiles.models import IssuerProfile
from cart.models import Cart, CartItem, CartItemType
from payments.models import Payment, PaymentStatus, PaymentMethod
from payments.services import MercadoPagoService
from payments.views import process_approved_payment

class PaymentFlowTestCase(TestCase):
    def setUp(self):
        # Crear usuario
        self.user = User.objects.create_user(
            username='testuser',
            email='test@example.com',
            password='testpass123',
            first_name='Test',
            last_name='User'
        )
        
        # IMPORTANTE: Obtener el IssuerProfile que se creó automáticamente por el signal
        # en lugar de intentar crear uno nuevo
        try:
            self.issuer = IssuerProfile.objects.get(user=self.user)
        except IssuerProfile.DoesNotExist:
            # Si por alguna razón no existe, crearlo
            self.issuer = IssuerProfile.objects.create(
                user=self.user,
                name='Test Issuer',
                email='test@example.com',
            )
        
        # Asegurarse de que esté inactivo para los tests
        self.issuer.is_active = False
        self.issuer.save()
        
        # Crear estados
        self.pending_status, _ = PaymentStatus.objects.get_or_create(
            slug='pending',
            defaults={'name': 'Pendiente'}
        )
        self.approved_status, _ = PaymentStatus.objects.get_or_create(
            slug='approved',
            defaults={'name': 'Aprobado'}
        )
        
        # Crear método de pago
        self.payment_method, _ = PaymentMethod.objects.get_or_create(
            slug='mercadopago',
            defaults={'name': 'MercadoPago', 'is_active': True}
        )
        
        # Crear tipos de items
        self.activation_type, _ = CartItemType.objects.get_or_create(
            slug='activation_fee',
            defaults={'name': 'Tarifa de Activación'}
        )
        
        # Crear carrito
        self.cart, _ = Cart.objects.get_or_create(
            user=self.user,
            issuer_profile=self.issuer
        )
        
        # Limpiar items existentes y agregar nuevo
        self.cart.items.all().delete()
        CartItem.objects.create(
            cart=self.cart,
            item_type=self.activation_type,
            is_activation_fee=True,
            activation_price=Decimal('99.00')
        )
        
        self.client = Client()
    
    def test_checkout_requires_login(self):
        """Test que checkout requiere login"""
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith('/accounts/login/'))
    
    def test_checkout_with_empty_cart(self):
        """Test checkout con carrito vacío"""
        self.cart.items.all().delete()
        self.client.login(username='testuser', password='testpass123')
        
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('cart'))
    
    @patch('payments.services.MercadoPagoService.create_order')
    def test_checkout_creates_payment(self, mock_create_order):
        """Test que checkout crea un pago"""
        mock_create_order.return_value = {
            'status': 200,
            'response': {
                'id': 'test-preference-123',
                'init_point': 'https://mercadopago.com/checkout/test'
            }
        }
        
        self.client.login(username='testuser', password='testpass123')
        response = self.client.get(reverse('checkout'))
        
        self.assertEqual(response.status_code, 200)
        
        # Verificar que se creó un pago
        payment_exists = Payment.objects.filter(user=self.user).exists()
        self.assertTrue(payment_exists)
        
        if payment_exists:
            payment = Payment.objects.filter(user=self.user).first()
            self.assertEqual(payment.total, Decimal('99.00'))
            self.assertTrue(payment.includes_activation_fee)
    
    def test_process_approved_payment_activates_account(self):
        """Test que procesar pago aprobado activa la cuenta"""
        payment = Payment.objects.create(
            user=self.user,
            issuer_profile=self.issuer,
            cart_snapshot={'items': []},
            subtotal=Decimal('99.00'),
            total=Decimal('99.00'),
            status=self.pending_status,
            payment_method=self.payment_method,
            includes_activation_fee=True,
            idempotency_key='test-key-123'
        )
        
        process_approved_payment(payment)
        
        # Recargar objetos
        payment.refresh_from_db()
        self.issuer.refresh_from_db()
        
        self.assertEqual(payment.status, self.approved_status)
        self.assertTrue(self.issuer.is_active)
        self.assertIsNotNone(payment.paid_date)
    
    def test_process_approved_payment_is_idempotent(self):
        """Test que procesar pago es idempotente"""
        payment = Payment.objects.create(
            user=self.user,
            issuer_profile=self.issuer,
            cart_snapshot={'items': []},
            subtotal=Decimal('99.00'),
            total=Decimal('99.00'),
            status=self.pending_status,
            payment_method=self.payment_method,
            includes_activation_fee=True,
            idempotency_key='test-key-456'
        )
        
        # Procesar dos veces
        process_approved_payment(payment)
        first_paid_date = payment.paid_date
        
        process_approved_payment(payment)
        
        # Verificar que solo se procesó una vez
        payment.refresh_from_db()
        self.assertEqual(payment.status, self.approved_status)
        self.assertEqual(payment.paid_date, first_paid_date)  # La fecha no cambió


class MercadoPagoServiceTestCase(TestCase):
    """Tests para el servicio de MercadoPago"""
    
    @patch('mercadopago.SDK')
    def test_create_order_success(self, mock_sdk):
        """Test creación exitosa de orden"""
        # Mock del SDK
        mock_instance = MagicMock()
        mock_sdk.return_value = mock_instance
        
        mock_preference = MagicMock()
        mock_instance.preference.return_value = mock_preference
        
        mock_preference.create.return_value = {
            'status': 200,
            'response': {
                'id': 'test-123',
                'init_point': 'https://test.com'
            }
        }
        
        # Crear servicio y probar
        service = MercadoPagoService()
        
        payment_data = {
            'items': [{'title': 'Test', 'quantity': 1, 'unit_price': 99.00}],
            'payer': {'email': 'test@test.com'},
            'back_urls': {},
            'external_reference': '123',
            'notification_url': 'https://test.com/webhook/',
            'idempotency_key': 'test-key'
        }
        
        result = service.create_order(payment_data)
        
        self.assertEqual(result['status'], 200)
        self.assertIn('id', result['response'])