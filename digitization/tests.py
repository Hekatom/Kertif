# digitization/tests.py
import uuid
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile

from .models import DigitizationOrderType, DigitizationPayment, DigitizedCertificate
from profiles.models import IssuerProfile, RecipientProfile
from payments.models import PaymentStatus, PaymentMethod


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    """Creates a User. Signal auto-creates IssuerProfile and RecipientProfile (is_completed=False)."""
    uid = _uid()
    return User.objects.create_user(
        username=f'dg_{uid}', email=f'dg_{uid}@tests.com', password='pass123'
    )


def _activate_issuer(user):
    """Marks the auto-created IssuerProfile as active and completed."""
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = True
    issuer.save()
    return issuer


def _complete_recipient(user):
    """Marks the auto-created RecipientProfile as completed."""
    recipient = user.recipient_profile
    recipient.is_completed = True
    recipient.save()
    return recipient


def _make_order_type(slug='individual', price=Decimal('40.00'), max_items=1):
    obj, _ = DigitizationOrderType.objects.get_or_create(
        slug=slug, defaults={'name': slug.title(), 'price': price, 'max_items': max_items}
    )
    return obj


def _make_status(slug='pending'):
    obj, _ = PaymentStatus.objects.get_or_create(slug=slug, defaults={'name': slug.title()})
    return obj


def _make_method():
    obj, _ = PaymentMethod.objects.get_or_create(slug='mercadopago', defaults={'name': 'MercadoPago'})
    return obj


def _make_dig_payment(user, recipient, order_type, status_slug='pending'):
    return DigitizationPayment.objects.create(
        user=user, recipient_profile=recipient, order_type=order_type,
        cart_snapshot={'total': float(order_type.price)},
        subtotal=order_type.price, total=order_type.price,
        status=_make_status(status_slug),
        payment_method=_make_method(),
        idempotency_key=DigitizationPayment.generate_idempotency_key(user.id),
    )


def _make_cert(user, recipient, title='Test Cert', payment=None, published=False):
    return DigitizedCertificate.objects.create(
        user=user, recipient_profile=recipient, title=title,
        issuer_name='Test University', contact_email=user.email,
        file=SimpleUploadedFile('cert.pdf', b'fake-pdf-content', content_type='application/pdf'),
        is_published=published, payment=payment,
    )


# ─── DigitizationOrderType ────────────────────────────────────────────────────

class DigitizationOrderTypeModelTest(TestCase):
    def test_str_includes_name_and_price(self):
        ot = _make_order_type()
        self.assertIn('Individual', str(ot))
        self.assertIn('40', str(ot))

    def test_individual_max_items_is_1(self):
        ot = _make_order_type()
        self.assertEqual(ot.max_items, 1)

    def test_bundle_price_per_cert_less_than_individual(self):
        individual = _make_order_type()
        bundle = _make_order_type(slug='bundle', price=Decimal('350.00'), max_items=10)
        self.assertGreater(individual.price, bundle.price / bundle.max_items)

    def test_is_active_default_true(self):
        ot = _make_order_type()
        self.assertTrue(ot.is_active)


# ─── DigitizationPayment ─────────────────────────────────────────────────────

class DigitizationPaymentModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)
        self.order_type = _make_order_type()

    def test_str_includes_email_and_total(self):
        p = _make_dig_payment(self.user, self.recipient, self.order_type)
        self.assertIn(self.user.email, str(p))
        self.assertIn('40', str(p))

    def test_generate_idempotency_key_unique(self):
        k1 = DigitizationPayment.generate_idempotency_key(1)
        k2 = DigitizationPayment.generate_idempotency_key(1)
        self.assertNotEqual(k1, k2)
        self.assertTrue(k1.startswith('dig-1'))

    def test_ordering_newest_first(self):
        p1 = _make_dig_payment(self.user, self.recipient, self.order_type)
        u2 = _make_user()
        _activate_issuer(u2)
        r2 = _complete_recipient(u2)
        p2 = _make_dig_payment(u2, r2, self.order_type)
        self.assertEqual(DigitizationPayment.objects.first().pk, p2.pk)

    def test_status_starts_as_pending(self):
        p = _make_dig_payment(self.user, self.recipient, self.order_type)
        self.assertEqual(p.status.slug, 'pending')


# ─── DigitizedCertificate ─────────────────────────────────────────────────────

class DigitizedCertificateModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)

    def test_str_includes_title_and_issuer(self):
        cert = _make_cert(self.user, self.recipient)
        self.assertIn('Test Cert', str(cert))
        self.assertIn('Test University', str(cert))

    def test_default_not_published(self):
        cert = _make_cert(self.user, self.recipient)
        self.assertFalse(cert.is_published)

    def test_default_review_status_pending(self):
        cert = _make_cert(self.user, self.recipient)
        self.assertEqual(cert.review_status, 'pending_review')

    def test_publish_sets_is_published_and_published_at(self):
        cert = _make_cert(self.user, self.recipient)
        cert.publish()
        cert.refresh_from_db()
        self.assertTrue(cert.is_published)
        self.assertIsNotNone(cert.published_at)

    def test_publish_idempotent(self):
        cert = _make_cert(self.user, self.recipient, published=True)
        cert.published_at = timezone.now()
        cert.save()
        first_at = cert.published_at
        cert.publish()
        self.assertEqual(cert.published_at, first_at)

    def test_payment_nullable_by_default(self):
        cert = _make_cert(self.user, self.recipient)
        self.assertIsNone(cert.payment)

    def test_linked_to_payment(self):
        ot = _make_order_type()
        payment = _make_dig_payment(self.user, self.recipient, ot)
        cert = _make_cert(self.user, self.recipient, payment=payment)
        self.assertEqual(cert.payment, payment)
        self.assertIn(cert, payment.certificates.all())

    def test_ordering_newest_first(self):
        c1 = _make_cert(self.user, self.recipient, title='First')
        c2 = _make_cert(self.user, self.recipient, title='Second')
        self.assertEqual(DigitizedCertificate.objects.first().pk, c2.pk)


# ─── Internal approval ────────────────────────────────────────────────────────

class ProcessApprovedDigitizationTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)
        self.order_type = _make_order_type()
        _make_status('approved')

    def _payment_with_cert(self, status='pending'):
        p = _make_dig_payment(self.user, self.recipient, self.order_type, status_slug=status)
        cert = _make_cert(self.user, self.recipient, payment=p)
        return p, cert

    def test_approval_sets_payment_approved(self):
        from digitization.views import _process_approved_digitization
        p, _ = self._payment_with_cert()
        _process_approved_digitization(p)
        p.refresh_from_db()
        self.assertEqual(p.status.slug, 'approved')

    def test_approval_publishes_certs(self):
        from digitization.views import _process_approved_digitization
        p, cert = self._payment_with_cert()
        _process_approved_digitization(p)
        cert.refresh_from_db()
        self.assertTrue(cert.is_published)

    def test_idempotent_skip_when_already_approved(self):
        from digitization.views import _process_approved_digitization
        p, cert = self._payment_with_cert(status='approved')
        cert.is_published = False
        cert.save()
        _process_approved_digitization(p)
        cert.refresh_from_db()
        self.assertFalse(cert.is_published)


# ─── Views ────────────────────────────────────────────────────────────────────

class DigitizationUploadViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user)
        _complete_recipient(self.user)
        _make_order_type(slug='individual', price=Decimal('40.00'), max_items=1)
        _make_order_type(slug='bundle', price=Decimal('350.00'), max_items=10)
        self.client.force_login(self.user)

    def test_upload_individual_page_loads(self):
        response = self.client.get(reverse('digitization_upload_type', kwargs={'order_type_slug': 'individual'}))
        self.assertEqual(response.status_code, 200)

    def test_upload_bundle_page_loads(self):
        response = self.client.get(reverse('digitization_upload_type', kwargs={'order_type_slug': 'bundle'}))
        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_user_redirected(self):
        self.client.logout()
        response = self.client.get(reverse('digitization_upload'))
        self.assertEqual(response.status_code, 302)

    def test_post_individual_creates_cert_and_redirects(self):
        f = SimpleUploadedFile('cert.pdf', b'content', content_type='application/pdf')
        response = self.client.post(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'individual'}),
            {'title': 'My Cert', 'issuer_name': 'Some Uni', 'contact_email': self.user.email, 'file': f},
        )
        self.assertRedirects(response, reverse('digitization_checkout'), fetch_redirect_response=False)
        self.assertEqual(DigitizedCertificate.objects.filter(user=self.user).count(), 1)

    def test_post_bundle_with_wrong_count_rejected(self):
        f = SimpleUploadedFile('cert.pdf', b'content', content_type='application/pdf')
        response = self.client.post(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'bundle'}),
            {'title': ['Only One'], 'issuer_name': ['Uni'], 'contact_email': self.user.email, 'file': [f]},
        )
        self.assertEqual(response.status_code, 200)

    def test_missing_file_shows_form_again(self):
        response = self.client.post(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'individual'}),
            {'title': 'No File', 'issuer_name': 'Uni', 'contact_email': self.user.email},
        )
        self.assertEqual(response.status_code, 200)

    def test_invalid_date_does_not_500(self):
        # DIG-E07 regression: a malformed date string must not crash; it stores as NULL.
        f = SimpleUploadedFile('cert.pdf', b'content', content_type='application/pdf')
        response = self.client.post(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'individual'}),
            {'title': 'Bad Date', 'issuer_name': 'Uni', 'contact_email': self.user.email,
             'issue_date': 'not-a-date', 'file': f},
        )
        self.assertEqual(response.status_code, 302)  # redirects to checkout, not 500
        cert = DigitizedCertificate.objects.filter(user=self.user, title='Bad Date').first()
        self.assertIsNotNone(cert)
        self.assertIsNone(cert.issue_date)

    def test_valid_date_is_stored(self):
        f = SimpleUploadedFile('cert.pdf', b'content', content_type='application/pdf')
        self.client.post(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'individual'}),
            {'title': 'Good Date', 'issuer_name': 'Uni', 'contact_email': self.user.email,
             'issue_date': '2024-03-15', 'file': f},
        )
        cert = DigitizedCertificate.objects.filter(user=self.user, title='Good Date').first()
        self.assertEqual(str(cert.issue_date), '2024-03-15')

    def test_inactive_order_type_returns_404(self):
        # DIG-E25: an unknown/inactive order type slug → 404, not 500.
        response = self.client.get(
            reverse('digitization_upload_type', kwargs={'order_type_slug': 'nonexistent'})
        )
        self.assertEqual(response.status_code, 404)


class DigitizationListViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_list_requires_auth(self):
        self.client.logout()
        response = self.client.get(reverse('digitization_list'))
        self.assertEqual(response.status_code, 302)

    def test_list_shows_only_published_certs(self):
        _make_cert(self.user, self.recipient, title='Published', published=True)
        _make_cert(self.user, self.recipient, title='Unpublished', published=False)
        response = self.client.get(reverse('digitization_list'))
        self.assertEqual(response.status_code, 200)
        for cert in response.context['certs']:
            self.assertTrue(cert.is_published)

    def test_list_excludes_other_users_certs(self):
        u2 = _make_user()
        _activate_issuer(u2)
        r2 = _complete_recipient(u2)
        _make_cert(u2, r2, title='Other User Cert', published=True)
        response = self.client.get(reverse('digitization_list'))
        certs = list(response.context['certs'])
        for cert in certs:
            self.assertEqual(cert.user, self.user)


class DigitizationPublicDetailViewTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)

    def test_published_cert_publicly_accessible(self):
        cert = _make_cert(self.user, self.recipient, published=True)
        response = self.client.get(reverse('digitization_public_detail', kwargs={'cert_id': cert.id}))
        self.assertEqual(response.status_code, 200)

    def test_unpublished_cert_returns_404(self):
        cert = _make_cert(self.user, self.recipient, published=False)
        response = self.client.get(reverse('digitization_public_detail', kwargs={'cert_id': cert.id}))
        self.assertEqual(response.status_code, 404)

    def test_nonexistent_cert_returns_404(self):
        response = self.client.get(reverse('digitization_public_detail', kwargs={'cert_id': 99999}))
        self.assertEqual(response.status_code, 404)
