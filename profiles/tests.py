# profiles/tests.py
import uuid
import base64
import tempfile
from io import BytesIO
from PIL import Image
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.contrib.auth.models import User

from .models import IssuerProfile, RecipientProfile, ProfileLanguageRel
from base.models import Language, Country


def _uid():
    return uuid.uuid4().hex[:8]


def _make_user():
    """Signal auto-creates IssuerProfile and RecipientProfile (is_completed=False)."""
    uid = _uid()
    return User.objects.create_user(username=f'pr_{uid}', email=f'pr_{uid}@tests.com', password='pass123')


def _activate_issuer(user, completed=True, active=True):
    issuer = user.issuer_profile
    issuer.is_completed = completed
    issuer.is_active = active
    issuer.save()
    return issuer


def _complete_recipient(user, completed=True):
    r = user.recipient_profile
    r.is_completed = completed
    r.save()
    return r


class IssuerProfileModelTest(TestCase):
    def test_str_contains_issuer_label(self):
        user = _make_user()
        self.assertIn('Issuer', str(user.issuer_profile))

    def test_is_active_defaults_false(self):
        user = _make_user()
        self.assertFalse(user.issuer_profile.is_active)

    def test_reverse_accessor(self):
        user = _make_user()
        self.assertIsNotNone(user.issuer_profile)

    def test_is_completed_defaults_false(self):
        user = _make_user()
        self.assertFalse(user.issuer_profile.is_completed)

    def test_ordering_newest_first(self):
        u1 = _make_user()
        u2 = _make_user()
        i1 = u1.issuer_profile
        i2 = u2.issuer_profile
        self.assertEqual(IssuerProfile.objects.first().pk, i2.pk)


class RecipientProfileModelTest(TestCase):
    def test_str_contains_recipient_label(self):
        user = _make_user()
        self.assertIn('Recipient', str(user.recipient_profile))

    def test_is_completed_defaults_false(self):
        user = _make_user()
        self.assertFalse(user.recipient_profile.is_completed)

    def test_reverse_accessor(self):
        user = _make_user()
        self.assertIsNotNone(user.recipient_profile)


class ProfileLanguageRelTest(TestCase):
    def setUp(self):
        self.user = _make_user()
        self.issuer = _activate_issuer(self.user)
        self.recipient = _complete_recipient(self.user)
        uid = _uid()
        self.lang = Language.objects.create(name=f'Lang {uid}', name_iso_639_1=uid[:2])

    def test_create_for_issuer(self):
        rel = ProfileLanguageRel.objects.create(issuer_profile=self.issuer, language=self.lang)
        self.assertIsNone(rel.recipient_profile)

    def test_create_for_recipient(self):
        rel = ProfileLanguageRel.objects.create(recipient_profile=self.recipient, language=self.lang)
        self.assertIsNone(rel.issuer_profile)

    def test_both_profiles_raises(self):
        from django.core.exceptions import ValidationError
        rel = ProfileLanguageRel(
            issuer_profile=self.issuer, recipient_profile=self.recipient, language=self.lang
        )
        with self.assertRaises(ValidationError):
            rel.clean()

    def test_no_profile_raises(self):
        from django.core.exceptions import ValidationError
        rel = ProfileLanguageRel(language=self.lang)
        with self.assertRaises(ValidationError):
            rel.clean()


class ProfileCompletionMiddlewareTest(TestCase):
    def test_unauthenticated_accesses_home(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)

    def test_user_with_incomplete_profiles_redirected(self):
        user = _make_user()
        # Profiles created by signal are incomplete by default
        self.client.force_login(user)
        response = self.client.get(reverse('issuer_dashboard'))
        self.assertRedirects(response, reverse('profile_completion'), fetch_redirect_response=False)

    def test_user_with_complete_profiles_accesses_dashboard(self):
        user = _make_user()
        _activate_issuer(user, completed=True, active=True)
        _complete_recipient(user)
        self.client.force_login(user)
        response = self.client.get(reverse('issuer_dashboard'))
        self.assertEqual(response.status_code, 200)


class IssuerActivationMiddlewareTest(TestCase):
    def test_inactive_issuer_cannot_access_cert_list(self):
        user = _make_user()
        _activate_issuer(user, completed=True, active=False)
        _complete_recipient(user)
        self.client.force_login(user)
        response = self.client.get(reverse('issuer_certificate_list'))
        self.assertEqual(response.status_code, 302)

    def test_active_issuer_accesses_cert_list(self):
        user = _make_user()
        _activate_issuer(user, completed=True, active=True)
        _complete_recipient(user)
        self.client.force_login(user)
        response = self.client.get(reverse('issuer_certificate_list'))
        self.assertEqual(response.status_code, 200)


def _b64_png(color='red'):
    """A tiny valid PNG encoded as a data-URI, mimicking the frontend's cropped output."""
    buf = BytesIO()
    Image.new('RGB', (10, 10), color).save(buf, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ProfileCompletionPostTest(TestCase):
    """Functional tests for the profile_completion POST — empty-data and FK edge cases."""

    def setUp(self):
        self.client = Client()
        self.user = _make_user()  # both profiles exist but incomplete
        self.client.force_login(self.user)
        uid = _uid()
        self.country = Country.objects.create(name=f'C{uid}', code=uid[:2].upper(), phone_code='+52')
        self.lang = Language.objects.create(name=f'L{uid}', name_iso_639_1=uid[:2])

    def _valid_payload(self, **overrides):
        data = {
            'name': 'Acme Corp',
            'country_code': str(self.country.id),
            'phone_number': '5512345678',
            'languages': [str(self.lang.id)],
            'same_data': 'yes',
        }
        data.update(overrides)
        return data

    def test_valid_completion_marks_both_profiles_completed(self):
        self.client.post(reverse('profile_completion'), self._valid_payload())
        self.user.issuer_profile.refresh_from_db()
        self.user.recipient_profile.refresh_from_db()
        self.assertTrue(self.user.issuer_profile.is_completed)
        self.assertTrue(self.user.recipient_profile.is_completed)

    def test_missing_required_fields_does_not_complete(self):
        # PROF-E01: empty name → friendly redirect, profiles stay incomplete.
        resp = self.client.post(reverse('profile_completion'), self._valid_payload(name=''))
        self.assertEqual(resp.status_code, 302)
        self.user.issuer_profile.refresh_from_db()
        self.assertFalse(self.user.issuer_profile.is_completed)

    def test_invalid_country_does_not_500(self):
        # PROF-E04 regression: a non-existent country id is a friendly error, never a raw 500.
        resp = self.client.post(reverse('profile_completion'),
                                self._valid_payload(country_code='999999'))
        self.assertEqual(resp.status_code, 302)
        self.user.issuer_profile.refresh_from_db()
        self.assertFalse(self.user.issuer_profile.is_completed)

    def test_nonnumeric_country_does_not_500(self):
        resp = self.client.post(reverse('profile_completion'),
                                self._valid_payload(country_code='abc'))
        self.assertEqual(resp.status_code, 302)

    def test_invalid_language_does_not_500(self):
        # PROF-E05 regression.
        resp = self.client.post(reverse('profile_completion'),
                                self._valid_payload(languages=['999999']))
        self.assertEqual(resp.status_code, 302)
        self.user.issuer_profile.refresh_from_db()
        self.assertFalse(self.user.issuer_profile.is_completed)

    def test_same_data_image_reuse_is_not_blank(self):
        # PROF-E09 regression: reusing the issuer's cropped image for the recipient must NOT
        # save a zero-byte (blank) file — the file pointer was being consumed before.
        payload = self._valid_payload(profile_picture_cropped=_b64_png())
        self.client.post(reverse('profile_completion'), payload)
        self.user.recipient_profile.refresh_from_db()
        self.assertTrue(self.user.recipient_profile.profile_picture)
        self.assertGreater(self.user.recipient_profile.profile_picture.size, 0)


class InstantLogoutViewTest(TestCase):
    def test_logout_redirects_to_home(self):
        user = _make_user()
        self.client.force_login(user)
        # instant_logout is @require_POST
        response = self.client.post(reverse('instant_logout'))
        self.assertRedirects(response, reverse('home'), fetch_redirect_response=False)

    def test_get_request_returns_405(self):
        user = _make_user()
        self.client.force_login(user)
        response = self.client.get(reverse('instant_logout'))
        self.assertEqual(response.status_code, 405)

    def test_after_logout_dashboard_protected(self):
        user = _make_user()
        self.client.force_login(user)
        self.client.post(reverse('instant_logout'))
        response = self.client.get(reverse('issuer_dashboard'))
        self.assertEqual(response.status_code, 302)
