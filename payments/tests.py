# payments/tests.py
import json
import uuid
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone

from .models import (
    PaymentStatus, PaymentMethod, Coupon, Payment, IssuerPricing, Transaction
)
from profiles.models import IssuerProfile, RecipientProfile


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    """Signal auto-creates IssuerProfile and RecipientProfile (is_completed=False)."""
    uid = _uid()
    return User.objects.create_user(username=f'pu_{uid}', email=f'pu_{uid}@tests.com', password='pass')


def _activate_issuer(user, is_active=True):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = is_active
    issuer.save()
    return issuer


def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r


def _make_status(slug, name=None):
    obj, _ = PaymentStatus.objects.get_or_create(slug=slug, defaults={'name': name or slug.title()})
    return obj


def _make_method(slug='mercadopago'):
    obj, _ = PaymentMethod.objects.get_or_create(slug=slug, defaults={'name': 'MercadoPago'})
    return obj


# ─── Coupon Model ─────────────────────────────────────────────────────────────

class CouponModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        self.coupon = Coupon.objects.create(
            code=f'TST{_uid().upper()}',
            discount_type='fixed',
            discount_value=Decimal('10.00'),
        )

    def test_code_auto_uppercased_on_save(self):
        code = f'lower{_uid()}'
        c = Coupon.objects.create(
            code=code, discount_type='fixed', discount_value=Decimal('5.00')
        )
        self.assertEqual(c.code, code.upper())

    def test_str_includes_code(self):
        self.assertIn(self.coupon.code, str(self.coupon))

    def test_is_valid_active(self):
        valid, err = self.coupon.is_valid()
        self.assertTrue(valid)
        self.assertEqual(err, '')

    def test_is_valid_inactive(self):
        self.coupon.is_active = False
        self.coupon.save()
        valid, _ = self.coupon.is_valid()
        self.assertFalse(valid)

    def test_is_valid_expired(self):
        self.coupon.valid_until = timezone.now() - timezone.timedelta(days=1)
        self.coupon.save()
        valid, err = self.coupon.is_valid()
        self.assertFalse(valid)
        self.assertIn('expirado', err)

    def test_is_valid_not_yet_started(self):
        self.coupon.valid_from = timezone.now() + timezone.timedelta(days=10)
        self.coupon.save()
        valid, _ = self.coupon.is_valid()
        self.assertFalse(valid)

    def test_is_valid_max_uses_reached(self):
        self.coupon.max_uses = 5
        self.coupon.times_used = 5
        self.coupon.save()
        valid, err = self.coupon.is_valid()
        self.assertFalse(valid)
        self.assertIn('límite', err)

    def test_is_valid_issuer_not_in_allowed_profiles(self):
        other_user = _make_user()
        other_issuer = _activate_issuer(other_user)
        self.coupon.allowed_profiles.add(other_issuer)
        valid, _ = self.coupon.is_valid(issuer_profile=self.issuer)
        self.assertFalse(valid)

    def test_is_valid_issuer_in_allowed_profiles(self):
        self.coupon.allowed_profiles.add(self.issuer)
        valid, _ = self.coupon.is_valid(issuer_profile=self.issuer)
        self.assertTrue(valid)

    def test_calculate_discount_fixed(self):
        discount = self.coupon.calculate_discount(Decimal('100.00'))
        self.assertEqual(discount, Decimal('10.00'))

    def test_calculate_discount_fixed_capped_at_subtotal(self):
        self.coupon.discount_value = Decimal('200.00')
        discount = self.coupon.calculate_discount(Decimal('50.00'))
        self.assertEqual(discount, Decimal('50.00'))

    def test_calculate_discount_percentage(self):
        c = Coupon.objects.create(
            code=f'PCT{_uid().upper()}', discount_type='percentage', discount_value=Decimal('20.00')
        )
        self.assertEqual(c.calculate_discount(Decimal('100.00')), Decimal('20.00'))

    def test_uses_remaining_unlimited(self):
        self.assertIsNone(self.coupon.uses_remaining())

    def test_uses_remaining_with_limit(self):
        self.coupon.max_uses = 10
        self.coupon.times_used = 4
        self.assertEqual(self.coupon.uses_remaining(), 6)

    def test_uses_remaining_never_negative(self):
        self.coupon.max_uses = 3
        self.coupon.times_used = 5
        self.assertEqual(self.coupon.uses_remaining(), 0)

    def test_get_discount_display_fixed(self):
        self.assertIn('MXN', self.coupon.get_discount_display())

    def test_get_discount_display_percentage(self):
        c = Coupon.objects.create(
            code=f'P20{_uid().upper()}', discount_type='percentage', discount_value=Decimal('20')
        )
        self.assertIn('%', c.get_discount_display())

    def test_get_validity_string_no_expiry(self):
        s = self.coupon.get_validity_string()
        self.assertIn('expiración', s.lower())

    def test_get_validity_string_future_expiry(self):
        self.coupon.valid_until = timezone.now() + timezone.timedelta(days=30)
        self.coupon.save()
        self.assertIn('días', self.coupon.get_validity_string())


# ─── Payment Model ────────────────────────────────────────────────────────────

class PaymentModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        self.pending = _make_status('pending')
        self.approved = _make_status('approved')
        self.method = _make_method()

    def _make_payment(self, total=Decimal('499.00')):
        return Payment.objects.create(
            user=self.user, issuer_profile=self.issuer,
            cart_snapshot={'items': [], 'total': float(total)},
            subtotal=total, total=total,
            status=self.pending, payment_method=self.method,
            idempotency_key=f'pm-{_uid()}',
        )

    def test_str_includes_username(self):
        p = self._make_payment()
        self.assertIn(self.user.username, str(p))

    def test_mark_as_paid_changes_status(self):
        p = self._make_payment()
        p.mark_as_paid()
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'approved')
        self.assertIsNotNone(p.paid_date)

    def test_mark_as_paid_idempotent(self):
        p = self._make_payment()
        p.status = self.approved
        p.paid_date = timezone.now()
        p.save()
        original = p.paid_date
        p.mark_as_paid()
        p.refresh_from_db()
        self.assertEqual(p.paid_date, original)

    def test_generate_idempotency_key_is_unique(self):
        p = self._make_payment()
        k1 = p.generate_idempotency_key()
        k2 = p.generate_idempotency_key()
        self.assertNotEqual(k1, k2)


# ─── IssuerPricing ────────────────────────────────────────────────────────────

class IssuerPricingModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)

    def test_get_certificate_price_returns_default_when_null(self):
        pricing = IssuerPricing.objects.create(issuer_profile=self.issuer)
        from django.conf import settings
        self.assertEqual(
            pricing.get_certificate_price(),
            getattr(settings, 'CERTIFICATE_EMISSION_FEE', Decimal('35.00'))
        )

    def test_get_certificate_price_returns_custom_value(self):
        pricing = IssuerPricing.objects.create(
            issuer_profile=self.issuer, certificate_price=Decimal('20.00')
        )
        self.assertEqual(pricing.get_certificate_price(), Decimal('20.00'))

    def test_str_includes_issuer_name(self):
        pricing = IssuerPricing.objects.create(
            issuer_profile=self.issuer, certificate_price=Decimal('20.00')
        )
        self.assertIn(self.issuer.name, str(pricing))

    def test_str_shows_default_when_no_price(self):
        pricing = IssuerPricing.objects.create(issuer_profile=self.issuer)
        self.assertIn('default', str(pricing))

    def test_one_pricing_per_issuer_only(self):
        IssuerPricing.objects.create(issuer_profile=self.issuer)
        with self.assertRaises(Exception):
            IssuerPricing.objects.create(issuer_profile=self.issuer)


# ─── process_approved_payment ─────────────────────────────────────────────────

class ProcessApprovedPaymentTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user, is_active=False)
        _complete_recipient(self.user)
        self.pending = _make_status('pending')
        self.approved = _make_status('approved')
        self.method = _make_method()
        from cart.models import CartItemType, Cart
        CartItemType.objects.get_or_create(slug='activation_fee', defaults={'name': 'Activation Fee'})
        CartItemType.objects.get_or_create(slug='certificate_emission', defaults={'name': 'Cert Emission'})
        self.cart, _ = Cart.objects.get_or_create(user=self.user, issuer_profile=self.issuer)

    def _make_payment(self, includes_activation=False):
        total = Decimal('499.00')
        return Payment.objects.create(
            user=self.user, issuer_profile=self.issuer,
            cart_snapshot={'items': [], 'total': float(total)},
            subtotal=total, total=total,
            status=self.pending, payment_method=self.method,
            idempotency_key=f'ap-{_uid()}',
            includes_activation_fee=includes_activation,
        )

    def test_approval_sets_status(self):
        from payments.views import process_approved_payment
        p = self._make_payment()
        process_approved_payment(p)
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'approved')
        self.assertIsNotNone(p.paid_date)

    def test_activation_fee_activates_issuer(self):
        from payments.views import process_approved_payment
        p = self._make_payment(includes_activation=True)
        process_approved_payment(p)
        self.issuer.refresh_from_db()
        self.assertTrue(self.issuer.is_active)

    def test_no_activation_fee_does_not_activate_issuer(self):
        from payments.views import process_approved_payment
        p = self._make_payment(includes_activation=False)
        process_approved_payment(p)
        self.issuer.refresh_from_db()
        self.assertFalse(self.issuer.is_active)

    def test_idempotent_already_approved(self):
        from payments.views import process_approved_payment
        p = self._make_payment(includes_activation=True)
        process_approved_payment(p)
        self.issuer.refresh_from_db()
        self.assertTrue(self.issuer.is_active)
        self.issuer.is_active = False
        self.issuer.save()
        p.refresh_from_db()
        process_approved_payment(p)
        self.issuer.refresh_from_db()
        self.assertFalse(self.issuer.is_active)

    def test_coupon_times_used_incremented(self):
        from payments.views import process_approved_payment
        coupon = Coupon.objects.create(
            code=f'CPN{_uid().upper()}', discount_type='fixed', discount_value=Decimal('50.00')
        )
        p = self._make_payment()
        p.coupon = coupon
        p.coupon_code = coupon.code
        p.save()
        process_approved_payment(p)
        coupon.refresh_from_db()
        self.assertEqual(coupon.times_used, 1)

    def test_cart_cleared_after_approval(self):
        from payments.views import process_approved_payment
        from cart.models import CartItem, CartItemType
        from django.conf import settings
        item_type = CartItemType.objects.get(slug='activation_fee')
        CartItem.objects.create(
            cart=self.cart, item_type=item_type,
            is_activation_fee=True, is_deletable=False,
            activation_price=settings.ACTIVATION_FEE
        )
        p = self._make_payment(includes_activation=True)
        process_approved_payment(p)
        self.assertEqual(self.cart.get_items_count(), 0)


# ─── Checkout view ────────────────────────────────────────────────────────────

class CheckoutViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user, is_active=True)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_checkout_redirects_when_no_cart(self):
        response = self.client.get(reverse('checkout'))
        self.assertRedirects(response, reverse('cart'))

    def test_checkout_redirects_when_cart_empty(self):
        from cart.models import Cart
        Cart.objects.get_or_create(user=self.user, issuer_profile=self.issuer)
        response = self.client.get(reverse('checkout'))
        self.assertRedirects(response, reverse('cart'))

    def test_checkout_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('checkout'))
        self.assertEqual(response.status_code, 302)


# ─── Coupon AJAX views ────────────────────────────────────────────────────────

class ApplyCouponViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.client.force_login(self.user)
        self.coupon = Coupon.objects.create(
            code=f'AP{_uid().upper()}', discount_type='fixed', discount_value=Decimal('20.00')
        )

    def test_apply_valid_coupon_returns_valid_true(self):
        response = self.client.post(
            reverse('apply_coupon'),
            data=json.dumps({'code': self.coupon.code}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertTrue(body['valid'])

    def test_apply_nonexistent_coupon_returns_valid_false(self):
        response = self.client.post(
            reverse('apply_coupon'),
            data=json.dumps({'code': 'DOESNOTEXISTXXX'}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertFalse(body['valid'])

    def test_remove_coupon_from_session(self):
        session = self.client.session
        session['applied_coupon_code'] = self.coupon.code
        session.save()
        response = self.client.post(reverse('remove_coupon'))
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertTrue(body['removed'])

    def test_apply_empty_code_rejected(self):
        # PAY-E15: a blank coupon code is rejected gracefully (200 + valid=False), not a crash.
        response = self.client.post(
            reverse('apply_coupon'),
            data=json.dumps({'code': '   '}),
            content_type='application/json'
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(json.loads(response.content)['valid'])


class SupersedeDuplicatePaymentsTest(TestCase):
    """Approving a payment supersedes other pending payments for the same activation."""

    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user, is_active=False)
        _complete_recipient(self.user)
        self.pending = _make_status('pending')
        _make_status('approved')
        _make_status('superseded', 'Reemplazado')
        self.method = _make_method()
        from cart.models import CartItemType, Cart
        CartItemType.objects.get_or_create(slug='activation_fee', defaults={'name': 'Activation Fee'})
        Cart.objects.get_or_create(user=self.user, issuer_profile=self.issuer)

    def _pending_activation_payment(self):
        total = Decimal('499.00')
        return Payment.objects.create(
            user=self.user, issuer_profile=self.issuer,
            cart_snapshot={'items': [], 'total': float(total)},
            subtotal=total, total=total, status=self.pending, payment_method=self.method,
            idempotency_key=f'sp-{_uid()}', includes_activation_fee=True,
        )

    def test_duplicate_activation_payment_is_superseded(self):
        from payments.views import process_approved_payment
        p1 = self._pending_activation_payment()
        p2 = self._pending_activation_payment()  # duplicate, still pending
        process_approved_payment(p1)
        p2.refresh_from_db()
        self.assertEqual(p2.status.slug, 'superseded')
        self.assertEqual(p2.superseded_by_id, p1.id)


class ProcessFreeOrderViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user, is_active=False)
        _complete_recipient(self.user)
        self.pending = _make_status('pending')
        _make_status('approved')
        self.method = _make_method()
        from cart.models import CartItemType, Cart
        CartItemType.objects.get_or_create(slug='activation_fee', defaults={'name': 'Activation Fee'})
        Cart.objects.get_or_create(user=self.user, issuer_profile=self.issuer)
        self.client.force_login(self.user)

    def _make_payment(self, total):
        return Payment.objects.create(
            user=self.user, issuer_profile=self.issuer,
            cart_snapshot={'items': [], 'total': float(total)},
            subtotal=total, total=total, status=self.pending, payment_method=self.method,
            idempotency_key=f'fo-{_uid()}', includes_activation_fee=True,
        )

    def test_missing_payment_id_redirects(self):
        # PAY-E09.
        response = self.client.post(reverse('process_free_order'), {})
        self.assertEqual(response.status_code, 302)

    def test_non_zero_total_rejected(self):
        # PAY-E10: a paid order can't be processed as free.
        p = self._make_payment(Decimal('499.00'))
        response = self.client.post(reverse('process_free_order'), {'payment_id': str(p.id)})
        self.assertEqual(response.status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'pending')  # untouched

    def test_zero_total_approves_and_activates(self):
        p = self._make_payment(Decimal('0.00'))
        self.client.post(reverse('process_free_order'), {'payment_id': str(p.id)})
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'approved')
        self.issuer.refresh_from_db()
        self.assertTrue(self.issuer.is_active)


# ═══════════════════════════════════════════════════════════════════════════════
# MercadoPago test-card outcomes, error mapping, banner UX, and the K-01/K-02 fixes
# ═══════════════════════════════════════════════════════════════════════════════
import os
from unittest.mock import patch
from django.contrib.auth.models import User as _User
from payments import mp_errors


def _order_response(payment_status, status_detail, http=201, amount='35.00'):
    """Simulate a MercadoPago Orders API (/v1/orders) response body."""
    order_status = 'processed' if payment_status in mp_errors.SUCCESS_STATUSES else (
        'failed' if payment_status in mp_errors.REJECTED_STATUSES else 'processing')
    return {'status': http, 'response': {
        'id': f'ORD-{_uid()}',
        'status': order_status,
        'status_detail': order_status,
        'transactions': {'payments': [{
            'id': f'PAY-{_uid()}', 'amount': amount,
            'status': payment_status, 'status_detail': status_detail,
        }]},
    }}


class MpErrorMappingTest(TestCase):
    def test_classify(self):
        self.assertEqual(mp_errors.classify('processed'), 'approved')
        self.assertEqual(mp_errors.classify('accredited'), 'approved')
        self.assertEqual(mp_errors.classify('failed'), 'rejected')
        self.assertEqual(mp_errors.classify('rejected'), 'rejected')
        self.assertEqual(mp_errors.classify('in_process'), 'pending')
        self.assertEqual(mp_errors.classify(None), 'pending')

    def test_extract_prefers_payment_level(self):
        order_info = {
            'status': 'failed', 'status_detail': 'failed',
            'transactions': {'payments': [{'status': 'failed', 'status_detail': 'insufficient_amount'}]},
        }
        self.assertEqual(mp_errors.extract_payment_result(order_info),
                         ('failed', 'insufficient_amount'))

    def test_extract_falls_back_to_order_level(self):
        order_info = {'status': 'processing', 'status_detail': 'pending', 'transactions': {}}
        self.assertEqual(mp_errors.extract_payment_result(order_info), ('processing', 'pending'))

    def test_friendly_message_known_codes(self):
        self.assertIn('insufficient funds', mp_errors.friendly_message('insufficient_amount'))
        self.assertIn('insufficient funds', mp_errors.friendly_message('cc_rejected_insufficient_amount'))
        self.assertIn('security code', mp_errors.friendly_message('cc_rejected_bad_filled_security_code'))
        self.assertIn('expiration date', mp_errors.friendly_message('cc_rejected_bad_filled_date'))
        self.assertIn('authorize', mp_errors.friendly_message('required_call_for_authorize'))

    def test_friendly_message_unknown_falls_back_to_generic(self):
        self.assertIn('could not be processed', mp_errors.friendly_message('totally_unknown_code'))
        self.assertIn('could not be processed', mp_errors.friendly_message(None))

    def test_extract_error_detail_from_bodies(self):
        self.assertEqual(
            mp_errors.extract_error_detail(
                {'transactions': {'payments': [{'status_detail': 'insufficient_amount'}]}}),
            'insufficient_amount')
        self.assertEqual(mp_errors.extract_error_detail({'status_detail': 'high_risk'}), 'high_risk')
        self.assertEqual(
            mp_errors.extract_error_detail({'errors': [{'code': 'bad_filled_card_data'}]}),
            'bad_filled_card_data')
        self.assertIsNone(mp_errors.extract_error_detail({}))
        self.assertIsNone(mp_errors.extract_error_detail(None))

    def test_extract_prefers_specific_over_failed_rollup(self):
        # Real 402 shape: order-level status_detail='failed' but the specific reason is
        # nested at the payment level. Must return the specific one, not 'failed'.
        body = {
            'id': 'ORD1', 'status': 'failed', 'status_detail': 'failed',
            'transactions': {'payments': [
                {'status': 'failed', 'status_detail': 'insufficient_amount'}]},
        }
        self.assertEqual(mp_errors.extract_error_detail(body), 'insufficient_amount')

    def test_extract_returns_rollup_when_only_generic_present(self):
        self.assertEqual(
            mp_errors.extract_error_detail({'status': 'failed', 'status_detail': 'failed'}),
            'failed')


class ProcessOrderOutcomeTest(TestCase):
    """Each MX sandbox cardholder code → correct outcome from process_order (MP mocked)."""

    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        self.pending = _make_status('pending')
        _make_status('approved', 'Approved')  # needed by process_approved_payment
        self.method = _make_method()

    def _make_payment(self, total='35.00'):
        return Payment.objects.create(
            user=self.user, issuer_profile=self.issuer,
            cart_snapshot={'items': [], 'total': total},
            subtotal=Decimal(total), total=Decimal(total),
            status=self.pending, payment_method=self.method,
            idempotency_key=f'po-{_uid()}',
            metadata={'user_email': self.user.email, 'issuer_name': self.issuer.name},
        )

    def _post(self, payment, mp_response):
        body = {
            'external_reference': str(payment.id),
            'total_amount': str(payment.total),
            'payer': {'email': 'buyer@testuser.com'},
            'transactions': {'payments': [{}]},
            'type': 'online', 'processing_mode': 'automatic',
        }
        with patch('payments.views.MercadoPagoService') as MockSvc:
            MockSvc.return_value.create_order.return_value = mp_response
            return self.client.post(
                reverse('process_order'), data=json.dumps(body),
                content_type='application/json')

    def test_APRO_approved(self):
        p = self._make_payment()
        resp = self._post(p, _order_response('processed', 'accredited'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['payment_status'], 'approved')
        self.assertIn('/success/', data['redirect_url'])
        self.assertIn('debug', data)
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'approved')

    def test_CONT_pending(self):
        p = self._make_payment()
        resp = self._post(p, _order_response('pending', 'pending'))
        data = resp.json()
        self.assertEqual(data['payment_status'], 'pending')
        self.assertIn('/pending/', data['redirect_url'])

    def _assert_rejected(self, code, expect_in_message):
        p = self._make_payment()
        resp = self._post(p, _order_response('failed', code))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['payment_status'], 'rejected')
        self.assertEqual(data['status_detail'], code)
        # UX requirement: NO redirect on rejection → frontend shows a banner instead.
        self.assertNotIn('redirect_url', data)
        self.assertIn(expect_in_message, data['message'])
        self.assertIn('debug', data)
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'rejected')

    def test_FUND_insufficient(self):
        self._assert_rejected('insufficient_amount', 'insufficient funds')

    def test_OTHE_other_reason(self):
        self._assert_rejected('cc_rejected_other_reason', 'declined')

    def test_CALL_call_for_authorize(self):
        self._assert_rejected('required_call_for_authorize', 'authorize')

    def test_SECU_bad_security_code(self):
        self._assert_rejected('cc_rejected_bad_filled_security_code', 'security code')

    def test_EXPI_bad_date(self):
        self._assert_rejected('cc_rejected_bad_filled_date', 'expiration date')

    def test_FORM_bad_other(self):
        self._assert_rejected('cc_rejected_bad_filled_other', 'card details')

    def test_orders_api_collapsed_bad_filled_card_data(self):
        # Orders API may collapse SECU/EXPI/FORM into bad_filled_card_data.
        self._assert_rejected('bad_filled_card_data', 'card details')

    def test_api_http_error_returns_generic_banner(self):
        p = self._make_payment()
        resp = self._post(p, {'status': 400, 'response': {'message': 'bad request'}})
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertIn('could not be processed', data['message'])
        self.assertIn('debug', data)

    def test_4xx_with_reason_surfaces_specific_message(self):
        # A decline returned as 4xx (e.g. 409) with the reason nested in the body must
        # still produce a specific message, not the generic one.
        p = self._make_payment()
        body = {'status': 409, 'response': {
            'transactions': {'payments': [{'status': 'failed', 'status_detail': 'insufficient_amount'}]}}}
        resp = self._post(p, body)
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertEqual(data['status_detail'], 'insufficient_amount')
        self.assertIn('insufficient funds', data['message'])

    def test_fresh_idempotency_key_per_attempt(self):
        # Reusing the payment's key caused MercadoPago 409 on retries; each attempt must
        # send a unique key (still prefixed with the payment id).
        p = self._make_payment()
        keys = []

        def fake_create(order_data):
            keys.append(order_data['idempotency_key'])
            return _order_response('failed', 'insufficient_amount')

        body = json.dumps({
            'external_reference': str(p.id), 'total_amount': str(p.total),
            'payer': {'email': 'buyer@testuser.com'}, 'transactions': {'payments': [{}]},
        })
        with patch('payments.views.MercadoPagoService') as MockSvc:
            MockSvc.return_value.create_order.side_effect = fake_create
            self.client.post(reverse('process_order'), data=body, content_type='application/json')
            self.client.post(reverse('process_order'), data=body, content_type='application/json')

        self.assertEqual(len(keys), 2)
        self.assertNotEqual(keys[0], keys[1])           # unique per attempt
        self.assertNotIn(p.idempotency_key, keys)        # not reusing the stored payment key
        self.assertTrue(all(k.startswith(f'{p.id}-') for k in keys))


class CheckoutBannerTemplateTest(TestCase):
    """Guards the UX requirement: no window.alert(), a banner + console logging instead."""

    def test_template_uses_banner_not_alert(self):
        path = os.path.join(os.path.dirname(__file__), 'templates', 'payments', 'checkout.html')
        with open(path, encoding='utf-8') as fh:
            content = fh.read()
        self.assertIn('payment-banner', content)
        self.assertIn('showPaymentBanner', content)
        self.assertIn('console.', content)
        self.assertNotIn("alert('", content)
        self.assertNotIn('alert("', content)


class NoEmailPromiseTemplateTest(TestCase):
    """Payment/digitization pages must NOT promise emails (none are sent) — they point to
    Payment History / the user's account instead."""

    def _read(self, *parts):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), *parts)
        with open(path, encoding='utf-8') as fh:
            return fh.read()

    def test_success_and_pending_pages_have_no_email_promise(self):
        success = self._read('payments', 'templates', 'payments', 'payment_success.html')
        pending = self._read('payments', 'templates', 'payments', 'payment_pending.html')
        dig_pending = self._read('digitization', 'templates', 'digitization', 'pending.html')
        for content in (success, pending, dig_pending):
            self.assertNotIn('by email', content)
            self.assertNotIn('email notification', content)
            self.assertNotIn('receipt in your email', content)
            self.assertNotIn('confirmation by email', content)
        # they point to Payment History / account instead
        self.assertIn('Payment History', success)


class PaymentUserDeletionTest(TestCase):
    """K-02: deleting a user must NOT delete payment records (10-yr tax retention)."""

    def test_user_delete_sets_payment_user_null_and_keeps_record(self):
        user = _make_user()
        issuer = _activate_issuer(user)
        p = Payment.objects.create(
            user=user, issuer_profile=issuer,
            cart_snapshot={'items': [], 'total': 35.0},
            subtotal=Decimal('35.00'), total=Decimal('35.00'),
            status=_make_status('approved', 'Approved'), payment_method=_make_method(),
            idempotency_key=f'del-{_uid()}',
            metadata={'user_email': user.email, 'issuer_name': issuer.name},
        )
        pid, email = p.id, user.email
        user.delete()
        self.assertTrue(Payment.objects.filter(id=pid).exists())
        p.refresh_from_db()
        self.assertIsNone(p.user_id)            # SET_NULL, not cascade-deleted
        self.assertIsNone(p.issuer_profile_id)  # profile cascaded from user → SET_NULL on payment
        self.assertEqual(p.metadata['user_email'], email)  # audit trail preserved


class BlogOverviewK01Test(TestCase):
    """K-01: management.blog_overview must render (previously NameError on NewsletterSubscriber)."""

    def test_blog_overview_renders_for_staff(self):
        staff = _make_user()
        staff.is_staff = True
        staff.save()
        c = Client()
        c.force_login(staff)
        resp = c.get(reverse('management_blog_overview'))
        self.assertEqual(resp.status_code, 200)
