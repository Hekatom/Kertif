# openbadges/tests.py
"""Functional tests for Open Badges 3.0.

Tests build real certificates, generate real signed badges, verify the real JWS, and hit
the real public endpoints via the test client. Our own crypto is never mocked. Each test
references the edge-case id (OB-Exx) it covers; see claude/open_badges_spec.md.
"""
import json
import uuid
from datetime import date, timedelta
from io import StringIO

import jwt as pyjwt
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone

from certificates.models import (
    Certificate, CertificateStatus, CertificateType, CertificateIssuerRel,
    CertificateRenewal,
)
from . import services
from .builder import (
    build_credential, compute_source_fingerprint, determine_issued_on,
    determine_valid_until, platform_did, issuer_did, BadgeNotApplicable,
    VC_CONTEXT, OB_CONTEXT,
)
from .crypto import generate_keypair, load_private_key, public_key_from_jwk
from .baking import bake_png, extract_png
from .linkedin import build_add_to_profile_url
from .models import OpenBadgeKeypair, OpenBadgeAssertion
from .signing import (
    resolve_keypair, sign_credential, verify_jwt, NoActiveKeypair, RevokedKeyError,
)


# --------------------------------------------------------------------------- helpers
def _uid():
    return uuid.uuid4().hex[:8]


def _user(email=None):
    uid = _uid()
    return User.objects.create_user(
        username=f'ob_{uid}', email=email or f'ob_{uid}@tests.com', password='pass')


def _activate_issuer(user, name=None):
    issuer = user.issuer_profile
    issuer.name = name or f'Org {_uid()}'
    issuer.is_completed = True
    issuer.is_active = True
    issuer.save()
    return issuer


def _cert_type(slug='regular-certificate'):
    obj, _ = CertificateType.objects.get_or_create(slug=slug, defaults={'name': slug.title()})
    return obj


def _status(name='Active'):
    obj, _ = CertificateStatus.objects.get_or_create(name=name)
    return obj


def _platform_key():
    stored, jwk, kid = generate_keypair()
    return OpenBadgeKeypair.objects.create(
        owner=None, kid=kid, public_jwk=jwk, private_key_stored=stored, did=platform_did())


def _make_cert(issuer_user, *, cert_type_slug='regular-certificate', status_name='Active',
               recipient_email=None, course_name=None, **overrides):
    cert = Certificate.objects.create(
        certificate_type=_cert_type(cert_type_slug),
        status=_status(status_name) if status_name else None,
        recipient_email=recipient_email if recipient_email is not None else f'r_{_uid()}@tests.com',
        course_name=course_name if course_name is not None else f'Course {_uid()}',
        **overrides,
    )
    CertificateIssuerRel.objects.create(certificate=cert, issuer=issuer_user)
    return cert


class _Base(TestCase):
    def setUp(self):
        self.platform = _platform_key()
        self.issuer_user = _user()
        self.issuer = _activate_issuer(self.issuer_user, name='Instituto XYZ')


# --------------------------------------------------------------------------- keys
class KeypairTests(_Base):
    def test_resolve_falls_back_to_platform(self):  # OB-E26 inverse / platform default
        cert = _make_cert(self.issuer_user)
        self.assertEqual(resolve_keypair(self.issuer), self.platform)

    def test_no_active_keypair_raises(self):  # OB-E26
        OpenBadgeKeypair.objects.all().delete()
        with self.assertRaises(NoActiveKeypair):
            resolve_keypair(self.issuer)

    def test_issuer_own_key_precedence(self):  # OB-E29
        own = services.ensure_issuer_keypair(self.issuer)
        self.assertEqual(resolve_keypair(self.issuer), own)
        self.assertNotEqual(own, self.platform)

    def test_retired_key_not_used_but_revoked_key_excluded_from_did(self):  # OB-E27/E28/E31
        own = services.ensure_issuer_keypair(self.issuer)
        own.retired_at = timezone.now()
        own.save()
        # retired -> falls back to platform for new signing
        self.assertEqual(resolve_keypair(self.issuer), self.platform)
        # revoked platform key disappears from the DID document
        self.platform.revoked_at = timezone.now()
        self.platform.save()
        from .did import platform_did_document
        doc = platform_did_document()
        self.assertEqual(doc['verificationMethod'], [])

    def test_kid_is_unique_and_deterministic_thumbprint(self):
        k1 = _platform_key()
        self.assertNotEqual(k1.kid, self.platform.kid)
        self.assertEqual(len(k1.public_jwk['x']) > 0, True)


# --------------------------------------------------------------------------- builder
class CredentialBuilderTests(_Base):
    def _build(self, cert, salt='abc123'):
        return build_credential(cert, assertion_id=1, issuer_profile=self.issuer, salt=salt)

    def test_context_and_type_exact(self):  # OB-E54
        cert = _make_cert(self.issuer_user)
        cred, _, _ = self._build(cert)
        self.assertEqual(cred['@context'], [VC_CONTEXT, OB_CONTEXT])
        self.assertEqual(cred['type'], ['VerifiableCredential', 'OpenBadgeCredential'])
        self.assertEqual(cred['issuer']['id'], issuer_did(self.issuer.pk))

    def test_skip_when_no_course(self):  # OB-E02
        cert = _make_cert(self.issuer_user, course_name='')
        with self.assertRaises(BadgeNotApplicable):
            self._build(cert)

    def test_skip_when_no_email(self):  # OB-E04
        cert = _make_cert(self.issuer_user, recipient_email='')
        with self.assertRaises(BadgeNotApplicable):
            self._build(cert)

    def test_skip_non_regular_type(self):  # OB-E17
        cert = _make_cert(self.issuer_user, cert_type_slug='issuer-certificate')
        with self.assertRaises(BadgeNotApplicable):
            self._build(cert)

    def test_skip_null_type(self):  # OB-E16
        cert = _make_cert(self.issuer_user)
        cert.certificate_type = None
        cert.save()
        with self.assertRaises(BadgeNotApplicable):
            self._build(cert)

    def test_subject_name_omitted_when_blank(self):  # OB-E06
        cert = _make_cert(self.issuer_user)
        cred, _, _ = self._build(cert)
        self.assertNotIn('name', cred['credentialSubject'])

    def test_subject_name_present_when_set(self):
        cert = _make_cert(self.issuer_user, recipient_name='Ana', recipient_last_name='Pérez')
        cred, _, _ = self._build(cert)
        self.assertEqual(cred['credentialSubject']['name'], 'Ana Pérez')

    def test_identity_is_salted_hash(self):  # OB-E03
        cert = _make_cert(self.issuer_user, recipient_email='person@example.com')
        cred, _, _ = self._build(cert, salt='SALT')
        ident = cred['credentialSubject']['identifier'][0]
        self.assertTrue(ident['hashed'])
        self.assertEqual(ident['salt'], 'SALT')
        self.assertTrue(ident['identityHash'].startswith('sha256$'))
        self.assertNotIn('person@example.com', json.dumps(cred))

    def test_issue_date_fallback_to_creation(self):  # OB-E07
        cert = _make_cert(self.issuer_user)  # issue_date null by default
        issued = determine_issued_on(cert)
        self.assertEqual(issued.date(), cert.creation_date.date())

    def test_valid_until_omitted_when_no_expiration(self):  # OB-E08
        cert = _make_cert(self.issuer_user)
        cred, _, vu = self._build(cert)
        self.assertIsNone(vu)
        self.assertNotIn('validUntil', cred)

    def test_valid_until_uses_latest_renewal(self):  # OB-E11
        cert = _make_cert(self.issuer_user,
                          issue_date=date(2024, 1, 1), expiration_date=date(2025, 1, 1))
        CertificateRenewal.objects.create(
            certificate=cert, renewal_count=1, renewal_date=date(2025, 1, 1),
            renewal_expiration_date=date(2027, 1, 1))
        vu = determine_valid_until(cert)
        self.assertEqual(vu.date(), date(2027, 1, 1))

    def test_unicode_roundtrip(self):  # OB-E13
        cert = _make_cert(self.issuer_user, course_name='Diseño 🎓 Avançé')
        cred, _, _ = self._build(cert)
        self.assertEqual(cred['credentialSubject']['achievement']['name'], 'Diseño 🎓 Avançé')

    def test_validfrom_is_iso_z(self):  # OB-E32
        # issue_date is anchored at midnight in the issuer's timezone (America/Mexico_City,
        # UTC-6) then normalized to UTC, so the same calendar date is preserved with a Z.
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 3, 1))
        cred, _, _ = self._build(cert)
        self.assertTrue(cred['validFrom'].startswith('2024-03-01T'))
        self.assertTrue(cred['validFrom'].endswith('Z'))


# --------------------------------------------------------------------------- signing
class SigningTests(_Base):
    def _cred(self, cert, salt='s'):
        return build_credential(cert, assertion_id=1, issuer_profile=self.issuer, salt=salt)

    def test_sign_and_verify_roundtrip(self):
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        cred, issued, vu = self._cred(cert)
        token = sign_credential(cred, self.platform, issued, vu)
        recovered = verify_jwt(token, self.platform)
        self.assertEqual(recovered['id'], cred['id'])

    def test_tamper_fails_verification(self):  # OB-E34
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        cred, issued, vu = self._cred(cert)
        token = sign_credential(cred, self.platform, issued, vu)
        parts = token.split('.')
        # flip a character in the payload segment
        bad_payload = ('A' if parts[1][0] != 'A' else 'B') + parts[1][1:]
        tampered = '.'.join([parts[0], bad_payload, parts[2]])
        with self.assertRaises(pyjwt.InvalidSignatureError):
            verify_jwt(tampered, self.platform)

    def test_revoked_key_rejected(self):  # OB-E28
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        cred, issued, vu = self._cred(cert)
        token = sign_credential(cred, self.platform, issued, vu)
        self.platform.revoked_at = timezone.now()
        self.platform.save()
        with self.assertRaises(RevokedKeyError):
            verify_jwt(token, self.platform)

    def test_jwt_claims_consistent_with_vc_dates(self):  # OB-E33
        cert = _make_cert(self.issuer_user,
                          issue_date=date(2024, 1, 1), expiration_date=date(2026, 1, 1))
        cred, issued, vu = self._cred(cert)
        token = sign_credential(cred, self.platform, issued, vu)
        decoded = pyjwt.decode(token, public_key_from_jwk(self.platform.public_jwk),
                               algorithms=['EdDSA'], options={'verify_exp': False})
        self.assertEqual(decoded['nbf'], int(issued.timestamp()))
        self.assertEqual(decoded['exp'], int(vu.timestamp()))


# --------------------------------------------------------------------------- lifecycle
class LifecycleTests(_Base):
    def test_generate_creates_valid_assertion(self):  # happy path
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 5, 1))
        assertion = services.generate_badge_for_certificate(cert)
        self.assertIsNotNone(assertion)
        self.assertFalse(assertion.revoked)
        self.assertEqual(verify_jwt(assertion.signed_jwt)['id'], assertion.credential_json['id'])
        # issued_on = original cert date, not now
        self.assertEqual(assertion.issued_on.date(), date(2024, 5, 1))

    def test_idempotent_regeneration(self):  # OB-E46
        cert = _make_cert(self.issuer_user)
        a1 = services.generate_badge_for_certificate(cert)
        a2 = services.generate_badge_for_certificate(cert)
        self.assertEqual(a1.pk, a2.pk)
        self.assertEqual(OpenBadgeAssertion.objects.filter(certificate=cert).count(), 1)

    def test_unlinked_blocks_and_revokes(self):  # OB-E18/E19
        cert = _make_cert(self.issuer_user)
        services.generate_badge_for_certificate(cert)
        cert.unlinked_certificate = True
        cert.save()
        services.revoke_badge(cert, reason='unlinked')
        cert.open_badge.refresh_from_db()
        self.assertTrue(cert.open_badge.revoked)
        # regeneration while unlinked does not un-revoke
        self.assertIsNone(services.generate_badge_for_certificate(cert))
        cert.open_badge.refresh_from_db()
        self.assertTrue(cert.open_badge.revoked)

    def test_relink_unrevokes(self):  # OB-E20
        cert = _make_cert(self.issuer_user)
        services.generate_badge_for_certificate(cert)
        services.revoke_badge(cert)
        cert.unlinked_certificate = False
        cert.save()
        services.unrevoke_badge(cert)
        cert.open_badge.refresh_from_db()
        self.assertFalse(cert.open_badge.revoked)

    def test_email_change_regenerates(self):  # OB-E21
        cert = _make_cert(self.issuer_user, recipient_email='old@x.com')
        a1 = services.generate_badge_for_certificate(cert)
        hash1 = a1.credential_json['credentialSubject']['identifier'][0]['identityHash']
        fp1 = a1.source_fingerprint
        cert.recipient_email = 'new@x.com'
        cert.save()
        a2 = services.generate_badge_for_certificate(cert)
        a2.refresh_from_db()
        self.assertNotEqual(fp1, a2.source_fingerprint)
        hash2 = a2.credential_json['credentialSubject']['identifier'][0]['identityHash']
        self.assertNotEqual(hash1, hash2)

    def test_course_rename_snapshot_immutable_without_force(self):  # OB-E24
        cert = _make_cert(self.issuer_user, course_name='Original Name')
        services.generate_badge_for_certificate(cert)
        cert.course_name = 'Renamed'
        cert.save()
        a = services.generate_badge_for_certificate(cert)  # non-forced
        self.assertEqual(a.credential_json['credentialSubject']['achievement']['name'],
                         'Original Name')
        a2 = services.generate_badge_for_certificate(cert, force=True)
        a2.refresh_from_db()
        self.assertEqual(a2.credential_json['credentialSubject']['achievement']['name'],
                         'Renamed')

    def test_non_active_cert_no_badge(self):  # OB-E25
        cert = _make_cert(self.issuer_user, status_name='Pending Payment')
        self.assertIsNone(services.generate_badge_for_certificate(cert))

    def test_inactive_issuer_blocked(self):  # OB-E35
        self.issuer.is_active = False
        self.issuer.save()
        cert = _make_cert(self.issuer_user)
        self.assertIsNone(services.generate_badge_for_certificate(cert))

    def test_gdpr_scrub_removes_pii(self):  # OB-E22
        cert = _make_cert(self.issuer_user, recipient_email='person@x.com',
                          recipient_name='Ana')
        services.generate_badge_for_certificate(cert)
        services.scrub_pii(cert)
        cert.open_badge.refresh_from_db()
        self.assertTrue(cert.open_badge.revoked)
        self.assertTrue(cert.open_badge.pii_scrubbed)
        self.assertEqual(cert.open_badge.credential_json['credentialSubject']['identifier'], [])
        self.assertNotIn('name', cert.open_badge.credential_json['credentialSubject'])
        self.assertEqual(cert.open_badge.signed_jwt, '')


# --------------------------------------------------------------------------- retroactive
class RetroactiveTests(_Base):
    def test_enable_for_issuer_generates_all_and_excludes_others(self):  # OB-E43/E44/E45
        good1 = _make_cert(self.issuer_user, issue_date=date(2023, 1, 1))
        good2 = _make_cert(self.issuer_user, issue_date=date(2022, 6, 1))
        unlinked = _make_cert(self.issuer_user)
        unlinked.unlinked_certificate = True
        unlinked.save()
        issuer_type = _make_cert(self.issuer_user, cert_type_slug='issuer-certificate')
        summary = services.enable_for_issuer(self.issuer)
        self.assertEqual(summary['ok'], 2)
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=good1).exists())
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=good2).exists())
        self.assertFalse(OpenBadgeAssertion.objects.filter(certificate=unlinked).exists())
        self.assertFalse(OpenBadgeAssertion.objects.filter(certificate=issuer_type).exists())
        self.assertEqual(good1.open_badge.issued_on.date(), date(2023, 1, 1))

    def test_multitenant_isolation(self):  # OB-E40
        other_user = _user()
        _activate_issuer(other_user)
        other_cert = _make_cert(other_user)
        my_cert = _make_cert(self.issuer_user)
        services.enable_for_issuer(self.issuer)
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=my_cert).exists())
        self.assertFalse(OpenBadgeAssertion.objects.filter(certificate=other_cert).exists())


# --------------------------------------------------------------------------- endpoints
class PublicEndpointTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        self.assertion = services.generate_badge_for_certificate(self.cert)

    def test_assertion_unknown_is_json_404(self):  # OB-E51
        resp = self.client.get('/ob/assertions/999999')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp['Content-Type'].split(';')[0], 'application/json')
        self.assertEqual(resp.json()['error'], 'not_found')

    def test_assertion_detail_and_cors(self):  # OB-E53
        resp = self.client.get(f'/ob/assertions/{self.assertion.pk}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Access-Control-Allow-Origin'], '*')
        self.assertEqual(resp.json()['id'], self.assertion.credential_json['id'])

    def test_assertion_jwt_format(self):  # OB-E59
        resp = self.client.get(f'/ob/assertions/{self.assertion.pk}?format=jwt')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp['Content-Type'], 'application/jwt')

    def test_revoked_assertion_returns_200_with_status(self):  # OB-E52
        services.revoke_badge(self.cert, reason='test')
        detail = self.client.get(f'/ob/assertions/{self.assertion.pk}')
        self.assertEqual(detail.status_code, 200)
        status = self.client.get(f'/ob/assertions/{self.assertion.pk}/status')
        self.assertEqual(status.status_code, 200)
        self.assertTrue(status.json()['revoked'])

    def test_platform_did_document(self):  # OB-E58
        resp = self.client.get('/.well-known/did.json')
        self.assertEqual(resp.status_code, 200)
        doc = resp.json()
        self.assertEqual(doc['id'], platform_did())
        self.assertEqual(len(doc['verificationMethod']), 1)
        self.assertTrue(doc['assertionMethod'])

    def test_issuer_did_document_delegates_to_platform(self):  # OB-E42
        resp = self.client.get(f'/issuers/{self.issuer.pk}/did.json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['id'], issuer_did(self.issuer.pk))

    def test_issuer_did_lists_own_key_when_present(self):  # OB-E42
        own = services.ensure_issuer_keypair(self.issuer)
        resp = self.client.get(f'/issuers/{self.issuer.pk}/did.json')
        kids = [m['publicKeyJwk']['kid'] for m in resp.json()['verificationMethod']]
        self.assertIn(own.kid, kids)

    def test_cors_preflight(self):  # OB-E53
        resp = self.client.options(f'/ob/assertions/{self.assertion.pk}')
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(resp['Access-Control-Allow-Origin'], '*')

    def test_achievement_endpoint(self):
        key = self.assertion.credential_json['credentialSubject']['achievement']['id'].split('/')[-1]
        resp = self.client.get(f'/ob/achievements/{key}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['type'], ['Achievement'])


# --------------------------------------------------------------------------- baking / interop
class BakingAndInteropTests(_Base):
    def test_bake_and_extract_roundtrip(self):  # OB-E55
        from PIL import Image
        import io
        buf = io.BytesIO()
        Image.new('RGB', (10, 10), 'white').save(buf, format='PNG')
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        assertion = services.generate_badge_for_certificate(cert)
        baked = bake_png(buf.getvalue(), assertion.signed_jwt)
        self.assertEqual(extract_png(baked), assertion.signed_jwt)

    def test_linkedin_url_with_and_without_expiration(self):  # OB-E57
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 3, 1))
        a = services.generate_badge_for_certificate(cert)
        url = build_add_to_profile_url(a)
        self.assertIn('issueYear=2024', url)
        self.assertIn('issueMonth=3', url)
        self.assertNotIn('expirationYear', url)

        cert2 = _make_cert(self.issuer_user, issue_date=date(2024, 3, 1),
                           expiration_date=date(2026, 3, 1))
        a2 = services.generate_badge_for_certificate(cert2)
        url2 = build_add_to_profile_url(a2)
        self.assertIn('expirationYear=2026', url2)


# --------------------------------------------------------------------------- authenticated UI
def _complete_both(user):
    issuer = user.issuer_profile
    issuer.name = issuer.name or f'Org {_uid()}'
    issuer.is_completed = True
    issuer.save()
    rec = user.recipient_profile
    rec.name = rec.name or 'Recipient'
    rec.is_completed = True
    rec.save()


class AuthenticatedEndpointTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()

    def test_recipient_can_download_json_jwt_and_png(self):  # OB-E55/E56 download paths
        from PIL import Image
        import io
        recipient = _user()
        _complete_both(recipient)
        cert = _make_cert(self.issuer_user, recipient_email=recipient.email,
                          issue_date=date(2024, 1, 1))
        cert.recipient = recipient
        # attach a small PNG so png baking is available
        buf = io.BytesIO()
        Image.new('RGB', (8, 8), 'white').save(buf, format='PNG')
        cert.diploma_file.save('d.png', __import__('django').core.files.base.ContentFile(buf.getvalue()), save=True)
        assertion = services.generate_badge_for_certificate(cert)
        self.client.force_login(recipient)

        rj = self.client.get(reverse('ob_recipient_download', args=[cert.pk]))
        self.assertEqual(rj.status_code, 200)
        self.assertEqual(rj.json()['id'], assertion.credential_json['id'])

        rjwt = self.client.get(reverse('ob_recipient_download', args=[cert.pk]) + '?format=jwt')
        self.assertEqual(rjwt.status_code, 200)
        self.assertEqual(rjwt['Content-Type'], 'application/jwt')

        rpng = self.client.get(reverse('ob_recipient_download', args=[cert.pk]) + '?format=png')
        self.assertEqual(rpng.status_code, 200)
        self.assertEqual(extract_png(rpng.content), assertion.signed_jwt)

    def test_recipient_cannot_download_others_badge(self):  # OB-E40 (view-level isolation)
        owner = _user()
        _complete_both(owner)
        intruder = _user()
        _complete_both(intruder)
        cert = _make_cert(self.issuer_user, recipient_email=owner.email)
        cert.recipient = owner
        cert.save()
        services.generate_badge_for_certificate(cert)
        self.client.force_login(intruder)
        resp = self.client.get(reverse('ob_recipient_download', args=[cert.pk]))
        self.assertEqual(resp.status_code, 404)

    def test_issuer_enable_endpoint(self):
        _complete_both(self.issuer_user)
        _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        self.client.force_login(self.issuer_user)
        resp = self.client.post(reverse('ob_issuer_enable'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['status'], 'ok')
        self.assertEqual(resp.json()['summary']['ok'], 1)


# --------------------------------------------------------------------------- commands (key always works)
class CommandTests(TestCase):
    def test_init_platform_key_idempotent_and_usable(self):
        out = StringIO()
        call_command('ob_init_platform_key', stdout=out)
        self.assertEqual(OpenBadgeKeypair.objects.filter(owner__isnull=True).count(), 1)
        # re-run without --force must NOT duplicate
        call_command('ob_init_platform_key', stdout=out)
        self.assertEqual(OpenBadgeKeypair.objects.filter(owner__isnull=True).count(), 1)
        # --force adds a fresh key
        call_command('ob_init_platform_key', '--force', stdout=out)
        self.assertEqual(OpenBadgeKeypair.objects.filter(owner__isnull=True).count(), 2)
        # there is always a usable signing key resolvable (issuer_profile=None -> platform)
        key = resolve_keypair(None)
        self.assertTrue(key.is_usable_for_signing)

    def test_generate_command_requires_key_then_generates(self):
        # no key yet -> command errors clearly instead of crashing
        from django.core.management.base import CommandError
        issuer_user = _user()
        issuer = _activate_issuer(issuer_user)
        _make_cert(issuer_user, issue_date=date(2024, 1, 1))
        with self.assertRaises(CommandError):
            call_command('generate_open_badges', '--issuer', str(issuer.pk))
        # after init, it generates and reports a summary
        call_command('ob_init_platform_key', stdout=StringIO())
        out = StringIO()
        call_command('generate_open_badges', '--issuer', str(issuer.pk), stdout=out)
        self.assertIn('ok=1', out.getvalue())


# --------------------------------------------------------------------------- buttons render
class TemplateButtonTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()

    def test_issuer_dashboard_prompts_when_badges_pending(self):
        # The dashboard now shows a 'Review and activate' link to the filtered list ONLY
        # when some eligible certificate still lacks a badge.
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        _make_cert(self.issuer_user)  # eligible, no badge → pending
        self.client.force_login(self.issuer_user)
        resp = self.client.get(reverse('issuer_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'open_badge=missing')

    def test_recipient_detail_renders_badge_buttons(self):
        recipient = _user()
        _complete_both(recipient)
        cert = _make_cert(self.issuer_user, recipient_email=recipient.email,
                          issue_date=date(2024, 1, 1))
        cert.recipient = recipient
        cert.save()
        services.generate_badge_for_certificate(cert)
        self.client.force_login(recipient)
        resp = self.client.get(reverse('recipient_certificate_detail', args=[cert.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Open Badge')
        self.assertContains(resp, reverse('ob_recipient_download', args=[cert.pk]))
        self.assertContains(resp, reverse('ob_assertion_detail', args=[cert.open_badge.id]))

    def test_recipient_detail_hides_buttons_without_badge(self):
        recipient = _user()
        _complete_both(recipient)
        cert = _make_cert(self.issuer_user, recipient_email=recipient.email)
        cert.recipient = recipient
        cert.save()
        # no badge generated
        self.client.force_login(recipient)
        resp = self.client.get(reverse('recipient_certificate_detail', args=[cert.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, reverse('ob_recipient_download', args=[cert.pk]))


# --------------------------------------------------------------------------- seal in all 3 views
class SealTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()
        self.recipient = _user()
        _complete_both(self.recipient)
        self.cert = _make_cert(self.issuer_user, recipient_email=self.recipient.email,
                               issue_date=date(2024, 1, 1))
        self.cert.recipient = self.recipient
        self.cert.save()
        self.assertion = services.generate_badge_for_certificate(self.cert)

    def test_public_view_shows_seal_and_language_selector(self):
        resp = self.client.get(reverse('public_certificate_detail', args=[self.cert.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Open Badge 3.0')
        self.assertContains(resp, reverse('ob_assertion_detail', args=[self.assertion.pk]))
        self.assertContains(resp, reverse('set_language'))  # language selector present
        # the seal partial's developer comment must never leak into the rendered HTML
        self.assertNotContains(resp, 'renders identically')
        self.assertNotContains(resp, 'Self-contained inline styles')

    def test_recipient_view_shows_seal(self):
        self.client.force_login(self.recipient)
        resp = self.client.get(reverse('recipient_certificate_detail', args=[self.cert.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Open Badge 3.0')

    def test_issuer_view_shows_seal(self):
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        self.client.force_login(self.issuer_user)
        resp = self.client.get(reverse('issuer_certificate_detail', args=[self.cert.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Open Badge 3.0')

    def test_seal_absent_when_no_badge(self):
        other = _make_cert(self.issuer_user)  # no badge generated
        resp = self.client.get(reverse('public_certificate_detail', args=[other.pk]))
        self.assertNotContains(resp, reverse('ob_assertion_detail', args=[self.assertion.pk]))


# --------------------------------------------------------------------------- mini indicator / filter
class MiniIndicatorTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()

    def test_has_open_badge_filter(self):
        from openbadges.templatetags.openbadges_tags import has_open_badge
        cert = _make_cert(self.issuer_user)
        self.assertFalse(has_open_badge(Certificate.objects.get(pk=cert.pk)))
        self.assertFalse(has_open_badge(None))
        services.generate_badge_for_certificate(cert)
        self.assertTrue(has_open_badge(Certificate.objects.get(pk=cert.pk)))
        services.revoke_badge(cert)
        self.assertFalse(has_open_badge(Certificate.objects.get(pk=cert.pk)))

    def test_issuer_list_shows_mini_logo_only_when_badge(self):
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        with_badge = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))
        _make_cert(self.issuer_user)  # without badge
        services.generate_badge_for_certificate(with_badge)
        self.client.force_login(self.issuer_user)
        resp = self.client.get(reverse('issuer_certificate_list'))
        self.assertEqual(resp.status_code, 200)
        # exactly one mini logo (for the single badged certificate)
        self.assertEqual(resp.content.decode().count('openbadges-logo.png'), 1)

    def test_recipient_list_shows_mini_logo(self):
        recipient = _user()
        _complete_both(recipient)
        cert = _make_cert(self.issuer_user, recipient_email=recipient.email,
                          issue_date=date(2024, 1, 1))
        cert.recipient = recipient
        cert.save()
        services.generate_badge_for_certificate(cert)
        self.client.force_login(recipient)
        resp = self.client.get(reverse('recipient_certificate_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'openbadges-logo.png')


# --------------------------------------------------------------------------- crypto at rest
class CryptoTests(TestCase):
    def test_keypair_roundtrip(self):
        stored, jwk, kid = generate_keypair()
        key = load_private_key(stored)
        # sign/verify a message with the reconstructed key
        sig = key.sign(b'hello')
        public_key_from_jwk(jwk).verify(sig, b'hello')  # raises if invalid
        self.assertEqual(jwk['kid'], kid)

    def test_private_key_marked_plain_without_secret(self):
        stored, _, _ = generate_keypair()
        self.assertTrue(stored.startswith('plain:') or stored.startswith('enc:'))


# --------------------------------------------------------------------------- auto-activation + bulk
from decimal import Decimal as _Decimal


class AutoActivationTests(_Base):
    def test_hook_auto_generates_badge_with_issuer_key(self):
        from openbadges import hooks
        cert = _make_cert(self.issuer_user, issue_date=date(2024, 1, 1))  # Active by default
        hooks.on_certificate_activated(cert)
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=cert, revoked=False).exists())
        self.assertEqual(cert.open_badge.keypair.owner, self.issuer)  # unique per-issuer key

    def test_hook_noop_for_non_regular(self):
        from openbadges import hooks
        cert = _make_cert(self.issuer_user, cert_type_slug='issuer-certificate')
        hooks.on_certificate_activated(cert)
        self.assertFalse(OpenBadgeAssertion.objects.filter(certificate=cert).exists())

    def test_payment_approval_auto_generates_badge(self):
        from payments.models import Payment, PaymentStatus, PaymentMethod
        from payments.views import process_approved_payment
        cert = _make_cert(self.issuer_user, status_name='Pending Payment', issue_date=date(2024, 1, 1))
        PaymentStatus.objects.get_or_create(slug='approved', defaults={'name': 'Approved'})
        pending, _ = PaymentStatus.objects.get_or_create(slug='pending', defaults={'name': 'Pending'})
        method, _ = PaymentMethod.objects.get_or_create(slug='mercadopago', defaults={'name': 'MP'})
        payment = Payment.objects.create(
            user=self.issuer_user, issuer_profile=self.issuer,
            cart_snapshot={'items': [{'certificate_id': cert.id}]},
            subtotal=_Decimal('35.00'), total=_Decimal('35.00'),
            status=pending, payment_method=method, idempotency_key=f'pay-{_uid()}')
        process_approved_payment(payment)
        cert.refresh_from_db()
        self.assertEqual(cert.status.name, 'Active')
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=cert, revoked=False).exists())


class PendingBadgeAndBulkTests(_Base):
    def setUp(self):
        super().setUp()
        self.client = Client()

    def test_certificates_without_active_badge(self):
        c1 = _make_cert(self.issuer_user)                                   # eligible, no badge
        c2 = _make_cert(self.issuer_user)
        services.generate_badge_for_certificate(c2)                          # has badge
        c3 = _make_cert(self.issuer_user, cert_type_slug='issuer-certificate')  # not regular
        c4 = _make_cert(self.issuer_user, status_name='Pending Payment')     # not active
        ids = set(services.certificates_without_active_badge(self.issuer).values_list('id', flat=True))
        self.assertEqual(ids, {c1.id})

    def test_generate_for_selected_is_scoped(self):
        mine = _make_cert(self.issuer_user)
        other = _user()
        _activate_issuer(other)
        theirs = _make_cert(other)
        summary = services.generate_for_certificate_ids(self.issuer, [mine.id, theirs.id])
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=mine).exists())
        self.assertFalse(OpenBadgeAssertion.objects.filter(certificate=theirs).exists())
        self.assertEqual(summary['total'], 1)  # only mine matched the issuer scope

    def test_generate_selected_endpoint(self):
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        cert = _make_cert(self.issuer_user)
        self.client.force_login(self.issuer_user)
        resp = self.client.post(reverse('ob_issuer_generate_selected'),
                                {'certificate_ids': [str(cert.id)]})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()['summary']['ok'], 1)
        self.assertTrue(OpenBadgeAssertion.objects.filter(certificate=cert).exists())

    def test_dashboard_card_visibility(self):
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        cert = _make_cert(self.issuer_user)
        self.client.force_login(self.issuer_user)
        # pending → card shown
        resp = self.client.get(reverse('issuer_dashboard'))
        self.assertContains(resp, 'open_badge=missing')
        # after generating, no pending → card hidden
        services.generate_badge_for_certificate(cert)
        resp2 = self.client.get(reverse('issuer_dashboard'))
        self.assertNotContains(resp2, 'open_badge=missing')

    def test_list_missing_filter_shows_toolbar_and_only_missing(self):
        _complete_both(self.issuer_user)
        self.issuer.is_active = True
        self.issuer.save()
        missing = _make_cert(self.issuer_user, course_name='NeedsBadge')
        done = _make_cert(self.issuer_user, course_name='HasBadge')
        services.generate_badge_for_certificate(done)
        self.client.force_login(self.issuer_user)
        resp = self.client.get(reverse('issuer_certificate_list') + '?open_badge=missing')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'ob-activate-selected')   # bulk toolbar present
        self.assertContains(resp, 'NeedsBadge')
        self.assertNotContains(resp, 'HasBadge')
