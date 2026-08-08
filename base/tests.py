# base/tests.py
import json
import uuid
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth.models import User
from .models import Language, Country, PhoneNumber, ContactRequest


class LanguageModelTest(TestCase):
    def setUp(self):
        self.lang = Language.objects.create(name='Español', english_name='Spanish', name_iso_639_1='es')

    def test_str(self):
        self.assertIn('Español', str(self.lang))
        self.assertIn('es', str(self.lang))

    def test_unique_iso_code_raises(self):
        with self.assertRaises(Exception):
            Language.objects.create(name='Otro', name_iso_639_1='es')

    def test_ordering_alphabetical(self):
        Language.objects.create(name='Árabe', name_iso_639_1='ar')
        names = list(Language.objects.values_list('name', flat=True))
        self.assertEqual(names, sorted(names))


class CountryModelTest(TestCase):
    def setUp(self):
        self.country = Country.objects.create(
            name='México', english_name='Mexico', code='MX', phone_code='+52'
        )

    def test_str_contains_name_and_code(self):
        self.assertIn('México', str(self.country))
        self.assertIn('MX', str(self.country))

    def test_phone_code_with_plus_unchanged(self):
        self.assertEqual(self.country.get_phone_code_display(), '+52')

    def test_phone_code_without_plus_gets_prepended(self):
        c = Country.objects.create(name='USA', code='US', phone_code='1')
        self.assertEqual(c.get_phone_code_display(), '+1')

    def test_unique_code_constraint(self):
        with self.assertRaises(Exception):
            Country.objects.create(name='Otro', code='MX', phone_code='+52')


class PhoneNumberModelTest(TestCase):
    def setUp(self):
        self.country = Country.objects.create(name='México', code='MX', phone_code='+52')
        self.phone = PhoneNumber.objects.create(country=self.country, phone_number='5512345678')

    def test_str_includes_number(self):
        self.assertIn('5512345678', str(self.phone))

    def test_get_formatted_number(self):
        formatted = self.phone.get_formatted_number()
        self.assertIn('+52', formatted)
        self.assertIn('5512345678', formatted)

    def test_get_country_code(self):
        self.assertEqual(self.phone.get_country_code(), '+52')


class ContactRequestModelTest(TestCase):
    def _make_contact(self, **kwargs):
        defaults = {
            'name': 'Juan Pérez', 'email': 'juan@example.com',
            'request_type': 'custom_pricing', 'message': 'Quiero información.',
        }
        defaults.update(kwargs)
        return ContactRequest.objects.create(**defaults)

    def test_str(self):
        c = self._make_contact()
        self.assertIn('Juan Pérez', str(c))
        self.assertIn('juan@example.com', str(c))

    def test_default_is_read_false(self):
        c = self._make_contact()
        self.assertFalse(c.is_read)
        self.assertIsNone(c.read_at)

    def test_mark_as_read_sets_flags(self):
        c = self._make_contact()
        c.mark_as_read()
        c.refresh_from_db()
        self.assertTrue(c.is_read)
        self.assertIsNotNone(c.read_at)

    def test_mark_as_read_idempotent(self):
        c = self._make_contact()
        c.mark_as_read()
        first_read_at = c.read_at
        c.mark_as_read()
        self.assertEqual(c.read_at, first_read_at)

    def test_ordering_newest_first(self):
        c1 = self._make_contact(name='First')
        c2 = self._make_contact(name='Second')
        first_in_qs = ContactRequest.objects.first()
        self.assertEqual(first_in_qs.pk, c2.pk)

    def test_valid_request_types(self):
        valid = [c[0] for c in ContactRequest.REQUEST_TYPE_CHOICES]
        for t in ('custom_pricing', 'digitization', 'general', 'other'):
            self.assertIn(t, valid)


class IndexViewTest(TestCase):
    def test_loads_200(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)

    def test_uses_correct_template(self):
        response = self.client.get(reverse('home'))
        self.assertTemplateUsed(response, 'base/index.html')

    def test_context_contains_landing_coupons(self):
        response = self.client.get(reverse('home'))
        self.assertIn('landing_coupons', response.context)

    def test_landing_coupons_is_list(self):
        response = self.client.get(reverse('home'))
        self.assertIsInstance(response.context['landing_coupons'], list)


class ContactRequestCreateViewTest(TestCase):
    def setUp(self):
        self.url = reverse('contact_request_create')
        self.valid_data = {
            'name': 'Test User',
            'email': 'test@example.com',
            'request_type': 'custom_pricing',
            'message': 'Necesito información sobre precios.',
        }

    def test_get_returns_405(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_valid_post_returns_200_json(self):
        response = self.client.post(self.url, self.valid_data)
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)
        self.assertTrue(body['success'])

    def test_valid_post_creates_db_record(self):
        self.client.post(self.url, self.valid_data)
        self.assertEqual(ContactRequest.objects.count(), 1)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.name, 'Test User')
        self.assertFalse(saved.is_read)

    def test_missing_name_returns_400(self):
        data = {**self.valid_data}
        del data['name']
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(json.loads(response.content)['success'])

    def test_missing_email_returns_400(self):
        data = {**self.valid_data}
        del data['email']
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)

    def test_missing_message_returns_400(self):
        data = {**self.valid_data}
        del data['message']
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)

    def test_invalid_request_type_defaults_to_general(self):
        data = {**self.valid_data, 'request_type': 'invalid_type'}
        self.client.post(self.url, data)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.request_type, 'general')

    def test_optional_company_and_phone_saved(self):
        data = {
            **self.valid_data,
            'company': 'ACME Corp',
            'phone_country_code': '+52',
            'phone_number': '5512345678',
        }
        self.client.post(self.url, data)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.company, 'ACME Corp')
        self.assertEqual(saved.phone, '+52 5512345678')

    def test_phone_stored_as_code_plus_number(self):
        data = {**self.valid_data, 'phone_country_code': '+1', 'phone_number': '2025551234'}
        self.client.post(self.url, data)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.phone, '+1 2025551234')

    def test_phone_only_code_no_number_stored_as_code(self):
        data = {**self.valid_data, 'phone_country_code': '+52', 'phone_number': ''}
        self.client.post(self.url, data)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.phone, '+52')

    def test_phone_empty_stored_blank(self):
        data = {**self.valid_data, 'phone_country_code': '', 'phone_number': ''}
        self.client.post(self.url, data)
        saved = ContactRequest.objects.first()
        self.assertEqual(saved.phone, '')

    def test_whitespace_only_name_returns_400(self):
        # BASE-E04: a name of only spaces is empty after strip → rejected, nothing saved.
        data = {**self.valid_data, 'name': '   '}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ContactRequest.objects.count(), 0)

    def test_whitespace_only_message_returns_400(self):
        data = {**self.valid_data, 'message': '   '}
        response = self.client.post(self.url, data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ContactRequest.objects.count(), 0)


class IssuerDashboardViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        uid = uuid.uuid4().hex[:8]
        self.user = User.objects.create_user(
            username=f'bd_{uid}', email=f'bd_{uid}@tests.com', password='pass123'
        )
        issuer = self.user.issuer_profile
        issuer.is_completed = True
        issuer.is_active = True
        issuer.save()
        r = self.user.recipient_profile
        r.is_completed = True
        r.save()
        self.client.force_login(self.user)

    def test_dashboard_renders_with_no_data(self):
        # BASE-E10: a brand-new issuer with no certs/courses still renders cleanly.
        response = self.client.get(reverse('issuer_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_certificates'], 0)
        self.assertEqual(response.context['total_courses'], 0)


# The form-based language switcher (and its inline variants on the landing/management pages) always
# renders a POST input named "language". That string is the reliable cross-page marker.
LANGUAGE_SWITCHER_MARKER = b'name="language"'


class LanguageSwitcherCrawlerTest(TestCase):
    """Crawls every authenticated, user-facing page and asserts the language switcher is present
    on each one. This is the regression guard for 'the switcher must appear on every page'
    (it was missing on /profiles/complete/)."""

    # URL names that render a full page for a logged-in, fully-onboarded user and must show the
    # switcher. None of these require object ids.
    AUTHENTICATED_PAGES = [
        'issuer_dashboard',
        'issuer_certificate_list',
        'issuer_course_list',
        'recipient_certificate_list',
        'cart',
        'payment_history',
        'issuer_notifications',
        'recipient_notifications',
        'issuer_profile',
        'recipient_profile',
        'account_settings',
    ]

    def setUp(self):
        self.client = Client()
        uid = uuid.uuid4().hex[:8]
        self.user = User.objects.create_user(
            username=f'cr_{uid}', email=f'cr_{uid}@tests.com', password='pass123'
        )
        issuer = self.user.issuer_profile
        issuer.is_completed = True
        issuer.is_active = True
        issuer.save()
        r = self.user.recipient_profile
        r.is_completed = True
        r.save()
        self.client.force_login(self.user)

    def test_switcher_present_on_landing_page(self):
        # Anonymous landing page has its own inline switcher.
        response = Client().get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(LANGUAGE_SWITCHER_MARKER, response.content)

    def test_switcher_present_on_every_authenticated_page(self):
        missing = []
        for name in self.AUTHENTICATED_PAGES:
            response = self.client.get(reverse(name))
            if response.status_code != 200:
                missing.append(f'{name} (HTTP {response.status_code})')
            elif LANGUAGE_SWITCHER_MARKER not in response.content:
                missing.append(f'{name} (no switcher)')
        self.assertEqual(missing, [], f'Language switcher missing on: {missing}')

    def test_switcher_present_on_profile_completion(self):
        # Regression for the reported bug: /profiles/complete/ lacked the switcher.
        incomplete = User.objects.create_user(
            username=f'ic_{uuid.uuid4().hex[:8]}',
            email=f'ic_{uuid.uuid4().hex[:8]}@tests.com', password='pass123',
        )
        self.client.force_login(incomplete)
        response = self.client.get(reverse('profile_completion'))
        self.assertEqual(response.status_code, 200)
        self.assertIn(LANGUAGE_SWITCHER_MARKER, response.content)


class ProfileCompletionLogoutTest(TestCase):
    """The user must always be able to sign out from /profiles/complete/."""

    def setUp(self):
        self.client = Client()
        uid = uuid.uuid4().hex[:8]
        self.user = User.objects.create_user(
            username=f'lo_{uid}', email=f'lo_{uid}@tests.com', password='pass123'
        )
        # profiles left incomplete so profile_completion renders instead of redirecting
        self.client.force_login(self.user)

    def test_logout_option_present_on_profile_completion(self):
        response = self.client.get(reverse('profile_completion'))
        self.assertEqual(response.status_code, 200)
        # The sign-out form posts to instant_logout — its path must appear on the page.
        self.assertIn(reverse('instant_logout').encode(), response.content)

    def test_logout_actually_logs_out(self):
        # Following the sign-out form ends the session.
        self.client.post(reverse('instant_logout'))
        response = self.client.get(reverse('issuer_dashboard'))
        self.assertEqual(response.status_code, 302)  # redirected to login
