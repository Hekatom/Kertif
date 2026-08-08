# verifications/tests.py
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone

from .models import VerificationStatus, Verification, VerificationCertificateRel
from certificates.models import Certificate, CertificateType


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    uid = _uid()
    return User.objects.create_user(username=f'vv_{uid}', email=f'vv_{uid}@tests.com', password='pass123')


def _activate_issuer(user, active=False):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = active
    issuer.save()
    return issuer


def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r


def _make_ver_status(slug, name=None):
    obj, _ = VerificationStatus.objects.get_or_create(slug=slug, defaults={'name': name or slug.title()})
    return obj


def _make_verification(user, issuer, status_slug='pending'):
    return Verification.objects.create(
        user=user, issuer_profile=issuer,
        full_name='Test Legal Name',
        identification_document='doc.pdf',
        address_proof='address.pdf',
        privacy_policy_accepted=True,
        privacy_policy_accepted_date=timezone.now(),
        status=_make_ver_status(status_slug),
    )


class VerificationStatusModelTest(TestCase):
    def test_str_returns_name(self):
        s = _make_ver_status(f'stat_{_uid()}', 'Test Status')
        self.assertEqual(str(s), 'Test Status')

    def test_unique_slug(self):
        slug = f'uniq_{_uid()}'
        _make_ver_status(slug)
        with self.assertRaises(Exception):
            VerificationStatus.objects.create(name='Dup', slug=slug)


class VerificationModelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user, active=False)

    def test_str_includes_full_name(self):
        v = _make_verification(self.user, self.issuer)
        self.assertIn('Test Legal Name', str(v))

    def test_is_verified_defaults_false(self):
        v = _make_verification(self.user, self.issuer)
        self.assertFalse(v.is_verified)

    def test_wants_verification_defaults_true(self):
        v = _make_verification(self.user, self.issuer)
        self.assertTrue(v.wants_verification)

    def test_ordering_newest_first(self):
        v1 = _make_verification(self.user, self.issuer)
        u2 = _make_user()
        _complete_recipient(u2)
        i2 = _activate_issuer(u2, active=False)
        v2 = _make_verification(u2, i2)
        self.assertEqual(Verification.objects.first().pk, v2.pk)


class VerificationCertificateRelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _complete_recipient(self.user)
        self.issuer = _activate_issuer(self.user, active=False)
        self.verification = _make_verification(self.user, self.issuer)
        cert_type, _ = CertificateType.objects.get_or_create(
            slug=f'issuer_{_uid()}', defaults={'name': 'Issuer Cred'}
        )
        self.cert = Certificate.objects.create(
            certificate_type=cert_type,
            recipient_email=f'r_{_uid()}@tests.com',
            course_name='Credential',
        )

    def test_create_relation(self):
        rel = VerificationCertificateRel.objects.create(
            verification=self.verification, certificate=self.cert
        )
        self.assertEqual(rel.certificate, self.cert)

    def test_unique_together(self):
        VerificationCertificateRel.objects.create(
            verification=self.verification, certificate=self.cert
        )
        with self.assertRaises(Exception):
            VerificationCertificateRel.objects.create(
                verification=self.verification, certificate=self.cert
            )


class IssuerVerificationViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _complete_recipient(self.user)
        _activate_issuer(self.user, active=False)
        self.client.force_login(self.user)

    def test_page_loads_or_redirects(self):
        response = self.client.get(reverse('issuer_verification'))
        self.assertIn(response.status_code, [200, 302])

    def test_unauthenticated_redirected(self):
        self.client.logout()
        response = self.client.get(reverse('issuer_verification'))
        self.assertEqual(response.status_code, 302)


class IssuerVerificationPostTest(TestCase):
    """POST flows for issuer_verification — success paths and the unseeded-CartItemType edge."""

    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _complete_recipient(self.user)
        _activate_issuer(self.user, active=False)
        self.client.force_login(self.user)

    def _seed_activation_type(self):
        from cart.models import CartItemType
        CartItemType.objects.get_or_create(
            slug='activation_fee', defaults={'name': 'Activation Fee'}
        )

    def test_simple_issuer_no_verification_success(self):
        # wants_verification='no' creates a Verification and adds the activation fee to the cart.
        self._seed_activation_type()
        resp = self.client.post(reverse('issuer_verification'), {'wants_verification': 'no'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Verification.objects.filter(user=self.user, wants_verification=False).exists())

    def test_missing_cart_item_type_does_not_500(self):
        # VER-E14 regression: with the activation_fee type unseeded, the view must NOT 500 —
        # it raises a clean ValueError that is caught and surfaced as a message.
        resp = self.client.post(reverse('issuer_verification'), {'wants_verification': 'no'})
        self.assertIn(resp.status_code, [200, 302])  # never 500
        # The atomic block rolls back, so no half-created verification persists.
        self.assertFalse(Verification.objects.filter(user=self.user).exists())

    def test_verified_request_missing_full_name_errors(self):
        # wants='yes' but no full_name → ValueError caught, nothing persisted.
        self._seed_activation_type()
        resp = self.client.post(reverse('issuer_verification'), {'wants_verification': 'yes'})
        self.assertIn(resp.status_code, [200, 302])
        self.assertFalse(Verification.objects.filter(user=self.user).exists())
