"""Build the unsigned Open Badges 3.0 credential (a W3C Verifiable Credential) from a
Kertif Certificate, handling every data-completeness edge case in the spec.

Validated against the live standard (June 2026):
  - @context: W3C VC v2 + Open Badges v3p0 context-3.0.3.json
  - credential type: ["VerifiableCredential", "OpenBadgeCredential"]
    (OpenBadgeCredential is the canonical type; AchievementCredential is its alias)
"""
import hashlib
from datetime import datetime, time, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone
from urllib.parse import urlparse

VC_CONTEXT = 'https://www.w3.org/ns/credentials/v2'
OB_CONTEXT = 'https://purl.imsglobal.org/spec/ob/v3p0/context-3.0.3.json'

REGULAR_SLUG = 'regular-certificate'


class BadgeNotApplicable(Exception):
    """The certificate cannot/should not get a public Open Badge. Carries a reason code."""
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def site_url() -> str:
    return getattr(settings, 'SITE_URL', 'https://kertif.com').rstrip('/')


def _host() -> str:
    """did:web host portion derived from SITE_URL (no scheme, no trailing slash)."""
    netloc = urlparse(site_url()).netloc or 'kertif.com'
    # did:web encodes a ':' port as %3A; keep it simple and stable for our single host.
    return netloc.replace(':', '%3A')


def platform_did() -> str:
    return f'did:web:{_host()}'


def issuer_did(issuer_id: int) -> str:
    return f'did:web:{_host()}:issuers:{issuer_id}'


def absolute_website(url: str) -> str:
    """Return a fully-qualified URL or None. Never emit an empty/invalid href (OB-E37)."""
    if not url:
        return None
    if not urlparse(url).scheme:
        return f'https://{url}'
    return url


def _file_url(filefield):
    """Absolute media URL for a FileField, or None if the field is empty or the file is
    missing on disk (OB-E15 — never emit a URL that 404s)."""
    if not filefield:
        return None
    try:
        if not filefield.storage.exists(filefield.name):
            return None
        url = filefield.url
    except Exception:
        return None
    if url.startswith('http'):
        return url
    return f'{site_url()}{url}'


def iso_z(dt: datetime) -> str:
    """RFC-3339 / ISO-8601 UTC with a trailing Z (OB-E32)."""
    return dt.astimezone(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _as_aware(dt: datetime) -> datetime:
    return dt if timezone.is_aware(dt) else timezone.make_aware(dt)


def determine_issued_on(certificate) -> datetime:
    """Badge issuance date = certificate's ORIGINAL date: issue_date, else creation_date
    (which always has a default). Returned as an aware datetime (OB-E07)."""
    if certificate.issue_date:
        naive = datetime.combine(certificate.issue_date, time.min)
        return timezone.make_aware(naive, timezone.get_current_timezone())
    return _as_aware(certificate.creation_date)


def determine_valid_until(certificate):
    """validUntil uses the latest renewal expiration if any, else expiration_date; None
    means omit (OB-E08/E11). Past dates are still emitted (OB-E09)."""
    latest_renewal = certificate.renewals.order_by('-renewal_expiration_date').first()
    exp = latest_renewal.renewal_expiration_date if latest_renewal else certificate.expiration_date
    if exp is None:
        return None
    naive = datetime.combine(exp, time.min)
    return timezone.make_aware(naive, timezone.get_current_timezone())


def identity_object(email: str, salt: str) -> dict:
    """Salted-hash IdentityObject for the recipient e-mail (privacy-preserving, OB-E03)."""
    digest = hashlib.sha256((salt + email).encode('utf-8')).hexdigest()
    return {
        'type': 'IdentityObject',
        'identityType': 'emailAddress',
        'hashed': True,
        'salt': salt,
        'identityHash': f'sha256${digest}',
    }


def compute_source_fingerprint(certificate, issuer_profile) -> str:
    """sha256 over the IDENTITY- and VALIDITY-critical fields only.

    A change here means a non-forced regeneration run will re-sign this badge:
      - recipient e-mail changed -> identity hash must update (OB-E21).
      - validity window changed (expiration / renewal) -> validUntil must update.
    Cosmetic fields (course name/description, recipient display name, issuer name/logo)
    are deliberately EXCLUDED so a later edit keeps the signed snapshot the badge was
    issued with, unless an operator explicitly re-signs with --force (OB-E24).
    """
    latest_renewal = certificate.renewals.order_by('-renewal_expiration_date').first()
    parts = [
        str(certificate.pk),
        (certificate.recipient_email or '').strip().lower(),
        str(certificate.issue_date or ''),
        str(certificate.expiration_date or ''),
        str(latest_renewal.renewal_expiration_date if latest_renewal else ''),
        certificate.certificate_type.slug if certificate.certificate_type else '',
        str(issuer_profile.pk) if issuer_profile else '',
    ]
    return hashlib.sha256('||'.join(parts).encode('utf-8')).hexdigest()


def assert_applicable(certificate):
    """Raise BadgeNotApplicable for certificates that must never get a public badge."""
    if certificate.certificate_type is None:
        raise BadgeNotApplicable('no_certificate_type')          # OB-E16
    if certificate.certificate_type.slug != REGULAR_SLUG:
        raise BadgeNotApplicable('not_regular_certificate')      # OB-E17
    if not (certificate.recipient_email or '').strip():
        raise BadgeNotApplicable('no_recipient_email')           # OB-E04
    if not (certificate.course_name or '').strip() and not certificate.course:
        raise BadgeNotApplicable('no_course')                    # OB-E02


def build_credential(certificate, *, assertion_id: int, issuer_profile, salt: str):
    """Return (credential_dict, issued_on, valid_until). Caller is responsible for the
    lifecycle checks (unlinked / not-active); this builds from certificate data only."""
    assert_applicable(certificate)

    base = site_url()
    issuer_id = issuer_profile.pk
    did = issuer_did(issuer_id)
    issued_on = determine_issued_on(certificate)
    valid_until = determine_valid_until(certificate)

    # ---- issuer (Profile) ----
    issuer_obj = {'id': did, 'type': ['Profile'], 'name': issuer_profile.name}
    website = absolute_website(issuer_profile.website)
    if website:
        issuer_obj['url'] = website                              # else omit (OB-E37)
    issuer_image = _file_url(issuer_profile.profile_picture)
    if issuer_image:
        issuer_obj['image'] = {'id': issuer_image, 'type': 'Image'}  # else omit (OB-E38)

    # ---- achievement ----
    if certificate.course:
        achievement_key = f'course-{certificate.course_id}'
    else:
        achievement_key = f'cert-{certificate.pk}'
    course_name = certificate.course_name or (
        certificate.course.name if certificate.course else '')   # OB-E01 snapshot fallback
    description = (
        (certificate.course.description if certificate.course else None)
        or certificate.description
        or f'Certificate of completion for {course_name}.'       # OB-E12 fallback
    )
    achievement = {
        'id': f'{base}/ob/achievements/{achievement_key}',
        'type': ['Achievement'],
        'name': course_name,
        'description': description,
        'criteria': {'narrative': f'Awarded upon completion of {course_name}.'},
    }
    diploma_image = _file_url(certificate.diploma_file) or _file_url(certificate.issuer_certificate_image)
    if diploma_image:
        achievement['image'] = {'id': diploma_image, 'type': 'Image'}

    # ---- credential subject ----
    subject = {
        'type': ['AchievementSubject'],
        'identifier': [identity_object(certificate.recipient_email, salt)],
        'achievement': achievement,
    }
    full_name = ' '.join(p for p in [certificate.recipient_name,
                                     certificate.recipient_last_name] if p).strip()
    if full_name:
        subject['name'] = full_name                              # else omit (OB-E06)

    credential = {
        '@context': [VC_CONTEXT, OB_CONTEXT],
        'id': f'{base}/ob/assertions/{assertion_id}',
        'type': ['VerifiableCredential', 'OpenBadgeCredential'],
        'issuer': issuer_obj,
        'validFrom': iso_z(issued_on),
        'credentialSubject': subject,
        'credentialStatus': {
            'id': f'{base}/ob/assertions/{assertion_id}/status',
            'type': '1EdTechRevocationList',
        },
    }
    if valid_until is not None:
        credential['validUntil'] = iso_z(valid_until)            # OB-E08 omit when null

    return credential, issued_on, valid_until
