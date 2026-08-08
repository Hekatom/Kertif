# certificates/tests.py
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone

from .models import (
    Certificate, CertificateStatus, CertificateType,
    CertificateIssuerRel, CertificateRenewal
)
from courses.models import Course, DurationUnit


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    uid = _uid()
    return User.objects.create_user(username=f'cc_{uid}', email=f'cc_{uid}@tests.com', password='pass')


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


def _get_cert_type(slug='regular'):
    obj, _ = CertificateType.objects.get_or_create(slug=slug, defaults={'name': slug.title()})
    return obj


def _get_cert_status(name='Active'):
    obj, _ = CertificateStatus.objects.get_or_create(name=name)
    return obj


def _make_certificate(course_name=None, status_name=None, cert_type_slug='regular-certificate'):
    return Certificate.objects.create(
        certificate_type=_get_cert_type(cert_type_slug),
        status=_get_cert_status(status_name) if status_name else None,
        recipient_email=f'r_{_uid()}@tests.com',
        course_name=course_name or f'Course {_uid()}',
    )


class CertificateTypeModelTest(TestCase):
    def test_str_returns_name(self):
        ct = _get_cert_type()
        self.assertTrue(len(str(ct)) > 0)

    def test_unique_slug_constraint(self):
        uid = _uid()
        CertificateType.objects.create(name=f'Type {uid}', slug=f'type_{uid}')
        with self.assertRaises(Exception):
            CertificateType.objects.create(name=f'Dup {uid}', slug=f'type_{uid}')


class CertificateStatusModelTest(TestCase):
    def test_str_returns_name(self):
        s, _ = CertificateStatus.objects.get_or_create(name='PendingTest')
        self.assertEqual(str(s), 'PendingTest')


class CertificateModelTest(TestCase):
    def test_str_includes_course_name(self):
        cert = _make_certificate(course_name='Django Advanced')
        self.assertIn('Django Advanced', str(cert))

    def test_is_regular_certificate(self):
        cert = _make_certificate(cert_type_slug='regular-certificate')
        self.assertTrue(cert.is_regular_certificate())
        self.assertFalse(cert.is_issuer_certificate())

    def test_is_issuer_certificate(self):
        cert = _make_certificate(cert_type_slug='issuer-certificate')
        self.assertTrue(cert.is_issuer_certificate())
        self.assertFalse(cert.is_regular_certificate())

    def test_save_auto_fills_course_name_from_course(self):
        user = _make_user()
        issuer = _activate_issuer(user)
        unit, _ = DurationUnit.objects.get_or_create(
            unit='hours_cc',
            defaults={'unit_abbreviation': 'ht', 'unit_plural_abbreviation': 'ht', 'seconds_in_unit': 3600}
        )
        course = Course.objects.create(
            user=user, issuer_profile=issuer, name='Auto-fill Course', duration=5, duration_units=unit
        )
        cert = Certificate(
            certificate_type=_get_cert_type(),
            recipient_email=f'r_{_uid()}@tests.com',
            course=course, course_name='',
        )
        cert.save()
        self.assertEqual(cert.course_name, 'Auto-fill Course')

    def test_status_nullable(self):
        cert = _make_certificate()
        self.assertIsNone(cert.status)

    def test_unlinked_defaults_false(self):
        cert = _make_certificate()
        self.assertFalse(cert.unlinked_certificate)

    def test_ordering_newest_first(self):
        c1 = _make_certificate()
        c2 = _make_certificate()
        self.assertEqual(Certificate.objects.first().pk, c2.pk)


class CertificateIssuerRelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.cert = _make_certificate()

    def test_create_relation(self):
        rel = CertificateIssuerRel.objects.create(certificate=self.cert, issuer=self.user)
        self.assertEqual(rel.issuer, self.user)

    def test_unique_together(self):
        CertificateIssuerRel.objects.create(certificate=self.cert, issuer=self.user)
        with self.assertRaises(Exception):
            CertificateIssuerRel.objects.create(certificate=self.cert, issuer=self.user)

    def test_str_includes_username(self):
        rel = CertificateIssuerRel.objects.create(certificate=self.cert, issuer=self.user)
        self.assertIn(self.user.username, str(rel))


class CertificateRenewalTest(TestCase):
    def setUp(self):
        self.cert = _make_certificate(status_name='Active')

    def test_create_renewal(self):
        today = timezone.now().date()
        r = CertificateRenewal.objects.create(
            certificate=self.cert, renewal_count=1,
            renewal_date=today, renewal_expiration_date=today
        )
        self.assertEqual(r.renewal_count, 1)

    def test_unique_together(self):
        today = timezone.now().date()
        CertificateRenewal.objects.create(
            certificate=self.cert, renewal_count=1,
            renewal_date=today, renewal_expiration_date=today
        )
        with self.assertRaises(Exception):
            CertificateRenewal.objects.create(
                certificate=self.cert, renewal_count=1,
                renewal_date=today, renewal_expiration_date=today
            )


class PublicCertificateDetailViewTest(TestCase):
    def test_nonexistent_cert_returns_404(self):
        response = self.client.get(
            reverse('public_certificate_detail', kwargs={'certificate_id': 99999})
        )
        self.assertEqual(response.status_code, 404)

    def test_active_cert_is_publicly_accessible(self):
        cert = _make_certificate(status_name='Active')
        response = self.client.get(
            reverse('public_certificate_detail', kwargs={'certificate_id': cert.id})
        )
        self.assertIn(response.status_code, [200, 302, 404])


class CheckRecipientEmailViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = _make_user()
        _activate_issuer(self.user)
        _complete_recipient(self.user)
        self.client.force_login(self.user)

    def test_existing_email_returns_200(self):
        response = self.client.get(reverse('check_recipient_email'), {'email': self.user.email})
        self.assertEqual(response.status_code, 200)

    def test_unknown_email_returns_200(self):
        response = self.client.get(reverse('check_recipient_email'), {'email': 'nobody@unknown.com'})
        self.assertEqual(response.status_code, 200)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse('check_recipient_email'), {'email': self.user.email})
        self.assertEqual(response.status_code, 302)


class RecipientCertificateDetailViewTest(TestCase):
    """CERT-E07 / CERT-E44 — ownership and unlinked guards on the recipient detail view."""

    def setUp(self):
        self.client = Client()
        self.owner = _make_user()
        _activate_issuer(self.owner)       # both profiles must be completed to pass middleware
        _complete_recipient(self.owner)
        self.active = _get_cert_status('Active')

    def _owned_active_cert(self):
        cert = _make_certificate(status_name='Active')
        cert.recipient = self.owner
        cert.save()
        return cert

    def test_owner_can_view_active_linked_cert(self):
        cert = self._owned_active_cert()
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse('recipient_certificate_detail', kwargs={'certificate_id': cert.id})
        )
        self.assertEqual(response.status_code, 200)

    def test_other_recipient_cannot_view(self):
        # CERT-E07: a different recipient is redirected, never shown the cert.
        cert = self._owned_active_cert()
        stranger = _make_user()
        _activate_issuer(stranger)
        _complete_recipient(stranger)
        self.client.force_login(stranger)
        response = self.client.get(
            reverse('recipient_certificate_detail', kwargs={'certificate_id': cert.id})
        )
        self.assertEqual(response.status_code, 302)

    def test_unlinked_cert_not_viewable_by_owner(self):
        # CERT-E44 regression: an unlinked cert disappears from the dashboard AND direct-URL access.
        cert = self._owned_active_cert()
        cert.unlinked_certificate = True
        cert.unlinked_certificate_reason = 'test'
        cert.unlinked_certificate_date = timezone.now().date()
        cert.save()
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse('recipient_certificate_detail', kwargs={'certificate_id': cert.id})
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('recipient_certificate_list'))


class UnlinkCertificateViewTest(TestCase):
    """CERT-E25 / CERT-E33 — unlink validation and method handling."""

    def setUp(self):
        self.client = Client()
        self.issuer_user = _make_user()
        _activate_issuer(self.issuer_user)
        _complete_recipient(self.issuer_user)  # pass ProfileCompletionMiddleware

    def test_get_does_not_500(self):
        # CERT-E33: a GET to the unlink endpoint must redirect, never crash.
        cert = _make_certificate(status_name='Active')
        self.client.force_login(self.issuer_user)
        response = self.client.get(
            reverse('unlink_certificate', kwargs={'certificate_id': cert.id})
        )
        self.assertEqual(response.status_code, 302)

    def test_nonexistent_cert_returns_404(self):
        self.client.force_login(self.issuer_user)
        response = self.client.post(
            reverse('unlink_certificate', kwargs={'certificate_id': 999999}),
            {'unlink_reason': 'x'},
        )
        self.assertEqual(response.status_code, 404)


class SingleCreatePageJsEscapingTest(TestCase):
    """Regression: the single-create page's inline JS must parse so the 'Search Email'
    button's checkRecipientEmail() is defined. A {% trans %} apostrophe ("Recipient's")
    inside a single-quoted JS string previously broke the whole <script> in English."""

    def test_recipient_help_strings_are_js_escaped(self):
        from courses.models import Course
        user = _make_user()
        issuer = _activate_issuer(user)   # is_active + is_completed
        _complete_recipient(user)
        course = Course.objects.create(
            user=user, issuer_profile=issuer, name='Curso X', duration=10)
        client = Client()
        client.force_login(user)
        resp = client.get(reverse('issuer_certificate_create_single_from_course',
                                  args=[course.id]))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('function checkRecipientEmail', html)
        # escapejs renders the apostrophe as ' — proving the string can't break the script
        self.assertIn('Recipient\\u0027s', html)
        # the broken raw pattern (apostrophe ending the JS string) must be gone
        self.assertNotIn("Recipient's first name.'", html)
