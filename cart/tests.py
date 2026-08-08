# cart/tests.py
import json
import uuid
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.conf import settings

from .models import Cart, CartItem, CartItemType
from certificates.models import Certificate, CertificateStatus, CertificateType


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    uid = _uid()
    return User.objects.create_user(username=f'ct_{uid}', email=f'ct_{uid}@tests.com', password='pass')


def _activate_issuer(user):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = True
    issuer.save()
    return issuer


def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r


def _get_item_type(slug, name=None):
    obj, _ = CartItemType.objects.get_or_create(slug=slug, defaults={'name': name or slug})
    return obj


def _make_certificate():
    cert_type, _ = CertificateType.objects.get_or_create(slug='regular', defaults={'name': 'Regular'})
    status, _ = CertificateStatus.objects.get_or_create(name='Active')
    return Certificate.objects.create(
        certificate_type=cert_type, status=status,
        recipient_email=f'r_{_uid()}@tests.com',
        course_name=f'Course {_uid()}',
    )


class CartModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user)
        self.cart = Cart.objects.create(user=self.user, issuer_profile=self.issuer)
        self.act_type = _get_item_type('activation_fee', 'Activation Fee')
        self.cert_type = _get_item_type('certificate_emission', 'Certificate Emission')

    def test_str_includes_username(self):
        self.assertIn(self.user.username, str(self.cart))

    def test_get_total_empty_cart(self):
        self.assertEqual(self.cart.get_total(), Decimal('0'))

    def test_get_total_with_activation_fee(self):
        CartItem.objects.create(
            cart=self.cart, item_type=self.act_type,
            is_activation_fee=True, is_deletable=False,
            activation_price=settings.ACTIVATION_FEE
        )
        self.assertEqual(self.cart.get_total(), settings.ACTIVATION_FEE)

    def test_has_activation_fee_true(self):
        CartItem.objects.create(
            cart=self.cart, item_type=self.act_type,
            is_activation_fee=True, is_deletable=False,
            activation_price=settings.ACTIVATION_FEE
        )
        self.assertTrue(self.cart.has_activation_fee())

    def test_has_activation_fee_false_when_empty(self):
        self.assertFalse(self.cart.has_activation_fee())

    def test_get_certificates_count(self):
        for _ in range(2):
            CartItem.objects.create(
                cart=self.cart, item_type=self.cert_type,
                certificate=_make_certificate(),
                certificate_price=settings.CERTIFICATE_EMISSION_FEE
            )
        self.assertEqual(self.cart.get_certificates_count(), 2)

    def test_clear_removes_all_items(self):
        CartItem.objects.create(
            cart=self.cart, item_type=self.cert_type,
            certificate=_make_certificate(),
            certificate_price=settings.CERTIFICATE_EMISSION_FEE
        )
        self.cart.clear()
        self.assertEqual(self.cart.get_items_count(), 0)


class CartItemModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user)
        self.cart = Cart.objects.create(user=self.user, issuer_profile=self.issuer)
        self.act_type = _get_item_type('activation_fee')
        self.cert_type = _get_item_type('certificate_emission')

    def test_activation_fee_get_subtotal(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.act_type,
            is_activation_fee=True, is_deletable=False, activation_price=Decimal('499.00')
        )
        self.assertEqual(item.get_subtotal(), Decimal('499.00'))

    def test_cert_item_get_subtotal_with_quantity(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.cert_type,
            certificate=_make_certificate(), certificate_price=Decimal('35.00'), quantity=3
        )
        self.assertEqual(item.get_subtotal(), Decimal('105.00'))

    def test_activation_fee_not_deletable(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.act_type,
            is_activation_fee=True, is_deletable=False, activation_price=Decimal('499.00')
        )
        self.assertFalse(item.can_delete())

    def test_cert_item_is_deletable_by_default(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.cert_type,
            certificate=_make_certificate(), certificate_price=Decimal('35.00')
        )
        self.assertTrue(item.can_delete())

    def test_get_description_activation_fee(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.act_type,
            is_activation_fee=True, is_deletable=False, activation_price=Decimal('499.00')
        )
        self.assertIn('Activación', item.get_description())

    def test_get_description_certificate_with_course_name(self):
        cert = _make_certificate()
        cert.course_name = 'Django Advanced'
        cert.save()
        item = CartItem.objects.create(
            cart=self.cart, item_type=self.cert_type,
            certificate=cert, certificate_price=Decimal('35.00')
        )
        self.assertIn('Django Advanced', item.get_description())


class CartCountViewTest(TestCase):
    def test_unauthenticated_redirects(self):
        # cart_count is @login_required — unauthenticated users get 302
        response = self.client.get(reverse('cart_count'))
        self.assertEqual(response.status_code, 302)

    def test_zero_for_auth_user_with_no_cart(self):
        user = _make_user()
        _activate_issuer(user)
        _complete_recipient(user)
        self.client.force_login(user)
        response = self.client.get(reverse('cart_count'))
        self.assertEqual(json.loads(response.content)['count'], 0)

    def test_returns_correct_count(self):
        user = _make_user()
        _complete_recipient(user)
        issuer = _activate_issuer(user)
        cart = Cart.objects.create(user=user, issuer_profile=issuer)
        CartItem.objects.create(
            cart=cart, item_type=_get_item_type('certificate_emission'),
            certificate=_make_certificate(), certificate_price=Decimal('35.00')
        )
        self.client.force_login(user)
        self.assertEqual(json.loads(self.client.get(reverse('cart_count')).content)['count'], 1)


class RemoveFromCartViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user)
        self.cart = Cart.objects.create(user=self.user, issuer_profile=self.issuer)
        self.client.force_login(self.user)

    def test_cannot_remove_non_deletable_item(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=_get_item_type('activation_fee'),
            is_activation_fee=True, is_deletable=False, activation_price=Decimal('499.00')
        )
        self.client.post(reverse('remove_from_cart', kwargs={'item_id': item.id}))
        self.assertTrue(CartItem.objects.filter(id=item.id).exists())

    def test_can_remove_deletable_item(self):
        item = CartItem.objects.create(
            cart=self.cart, item_type=_get_item_type('certificate_emission'),
            certificate=_make_certificate(), certificate_price=Decimal('35.00'), is_deletable=True
        )
        self.client.post(reverse('remove_from_cart', kwargs={'item_id': item.id}))
        self.assertFalse(CartItem.objects.filter(id=item.id).exists())

    def test_remove_nonexistent_returns_404(self):
        # CART-E08: a bad item id is a clean 404, not a 500.
        response = self.client.post(reverse('remove_from_cart', kwargs={'item_id': 999999}))
        self.assertEqual(response.status_code, 404)

    def test_cannot_remove_other_users_item(self):
        # CART-E09: items are scoped to cart__user, so another user's item is a 404.
        other = _make_user()
        _complete_recipient(other)
        other_issuer = _activate_issuer(other)
        other_cart = Cart.objects.create(user=other, issuer_profile=other_issuer)
        item = CartItem.objects.create(
            cart=other_cart, item_type=_get_item_type('certificate_emission'),
            certificate=_make_certificate(), certificate_price=Decimal('35.00'), is_deletable=True
        )
        response = self.client.post(reverse('remove_from_cart', kwargs={'item_id': item.id}))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(CartItem.objects.filter(id=item.id).exists())


class AddToCartViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user)
        self.client.force_login(self.user)
        self.act_type = _get_item_type('activation_fee', 'Activation Fee')
        self.cert_type = _get_item_type('certificate_emission', 'Certificate Emission')

    def test_invalid_item_type_returns_404(self):
        # CART-E02: unknown item type slug → 404 (get_object_or_404), not 500.
        response = self.client.get(reverse('add_to_cart', kwargs={'item_type': 'bogus'}))
        self.assertEqual(response.status_code, 404)

    def test_add_activation_fee(self):
        self.client.get(reverse('add_to_cart', kwargs={'item_type': 'activation_fee'}))
        cart = Cart.objects.get(user=self.user)
        self.assertTrue(cart.items.filter(is_activation_fee=True).exists())

    def test_duplicate_activation_fee_not_added_twice(self):
        # CART-E03: adding the activation fee twice keeps exactly one.
        url = reverse('add_to_cart', kwargs={'item_type': 'activation_fee'})
        self.client.get(url)
        self.client.get(url)
        cart = Cart.objects.get(user=self.user)
        self.assertEqual(cart.items.filter(is_activation_fee=True).count(), 1)

    def test_add_certificate_emission(self):
        cert = _make_certificate()
        self.client.get(reverse('add_to_cart_with_id',
                                kwargs={'item_type': 'certificate_emission', 'item_id': cert.id}))
        cart = Cart.objects.get(user=self.user)
        self.assertTrue(cart.items.filter(certificate=cert).exists())

    def test_add_nonexistent_certificate_returns_404(self):
        # CART-E05.
        response = self.client.get(reverse('add_to_cart_with_id',
                                   kwargs={'item_type': 'certificate_emission', 'item_id': 999999}))
        self.assertEqual(response.status_code, 404)


class ClearCartViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user)
        self.cart = Cart.objects.create(user=self.user, issuer_profile=self.issuer)
        self.client.force_login(self.user)

    def test_clear_preserves_non_deletable(self):
        # CART-E13: clearing removes deletable items but keeps the activation fee.
        CartItem.objects.create(
            cart=self.cart, item_type=_get_item_type('activation_fee'),
            is_activation_fee=True, is_deletable=False, activation_price=Decimal('499.00')
        )
        CartItem.objects.create(
            cart=self.cart, item_type=_get_item_type('certificate_emission'),
            certificate=_make_certificate(), certificate_price=Decimal('35.00'), is_deletable=True
        )
        self.client.post(reverse('clear_cart'))
        self.assertEqual(self.cart.items.filter(is_deletable=False).count(), 1)
        self.assertEqual(self.cart.items.filter(is_deletable=True).count(), 0)

    def test_clear_no_cart_does_not_crash(self):
        # CART-E11: a user with no cart row still gets a clean redirect.
        other = _make_user()
        _complete_recipient(other)
        _activate_issuer(other)
        self.client.force_login(other)
        response = self.client.post(reverse('clear_cart'))
        self.assertEqual(response.status_code, 302)
