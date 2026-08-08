"""Orchestration for Open Badge assertions: generation, revocation, regeneration, PII
scrubbing, and per-issuer enablement. All state changes are atomic and lock the source
certificate row so concurrent generation can never create two badges (OB-E62/E63).
"""
import logging
import secrets

from django.db import transaction
from django.utils import timezone

from certificates.models import Certificate, CertificateIssuerRel
from .builder import (
    BadgeNotApplicable, build_credential, compute_source_fingerprint,
)
from .crypto import generate_keypair
from .models import OpenBadgeAssertion, OpenBadgeKeypair
from .signing import resolve_keypair, sign_credential, NoActiveKeypair

logger = logging.getLogger('openbadges')

ACTIVE_STATUS_NAME = 'Active'


def resolve_issuer_profile(certificate):
    """The issuer that owns this certificate, via CertificateIssuerRel, or None."""
    rel = (CertificateIssuerRel.objects
           .filter(certificate=certificate)
           .select_related('issuer__issuer_profile').first())
    if rel is None:
        return None
    return getattr(rel.issuer, 'issuer_profile', None)


def ensure_issuer_keypair(issuer_profile) -> OpenBadgeKeypair:
    """Return the issuer's usable key, creating a per-issuer key if none exists.

    This gives every issuer a cryptographically unique signature, all hosted under
    kertif.com (Model C, custodial). The platform key remains the fallback.
    """
    from .builder import issuer_did
    existing = (OpenBadgeKeypair.objects
                .filter(owner=issuer_profile, is_active=True,
                        revoked_at__isnull=True, retired_at__isnull=True).first())
    if existing:
        return existing
    stored, public_jwk, kid = generate_keypair()
    return OpenBadgeKeypair.objects.create(
        owner=issuer_profile, kid=kid, public_jwk=public_jwk,
        private_key_stored=stored, did=issuer_did(issuer_profile.pk),
    )


def _is_unlinked(certificate) -> bool:
    return bool(certificate.unlinked_certificate)


def _is_active(certificate) -> bool:
    return bool(certificate.status and certificate.status.name == ACTIVE_STATUS_NAME)


@transaction.atomic
def generate_badge_for_certificate(certificate, *, force=False):
    """Create or refresh the signed Open Badge for one certificate.

    Returns the OpenBadgeAssertion, or None when the certificate is skipped (not
    applicable / not active / unlinked). Raises NoActiveKeypair if no signing key exists.
    """
    # Lock the certificate row so two callers can't race (OB-E62).
    certificate = Certificate.objects.select_for_update().get(pk=certificate.pk)
    existing = (OpenBadgeAssertion.objects
                .select_for_update().filter(certificate=certificate).first())

    issuer_profile = resolve_issuer_profile(certificate)
    if issuer_profile is None:
        logger.warning('OB skip cert %s: no issuer profile', certificate.pk)
        return None
    if not (issuer_profile.is_active and issuer_profile.is_completed):
        logger.warning('OB skip cert %s: issuer not active/completed', certificate.pk)  # OB-E35
        return None

    # Unlinked -> never issue; revoke any pre-existing badge (OB-E18).
    if _is_unlinked(certificate):
        if existing and not existing.revoked:
            _apply_revocation(existing, 'certificate_unlinked')
        return None

    # Only Active certificates get a badge (OB-E25).
    if not _is_active(certificate):
        logger.info('OB skip cert %s: status not Active', certificate.pk)
        return None

    try:
        # Validate applicability early (raises BadgeNotApplicable) so we don't allocate a key.
        from .builder import assert_applicable
        assert_applicable(certificate)
    except BadgeNotApplicable as exc:
        logger.info('OB skip cert %s: %s', certificate.pk, exc.reason)
        return None

    fingerprint = compute_source_fingerprint(certificate, issuer_profile)

    # Idempotent: an up-to-date, valid badge is left untouched unless forced (OB-E46).
    if existing and not force and existing.source_fingerprint == fingerprint \
            and not existing.revoked and not existing.pii_scrubbed:
        return existing

    keypair = resolve_keypair(issuer_profile)  # OB-E26/E29/E30

    salt = existing.identity_salt if existing else secrets.token_hex(16)
    if existing is None:
        # Persist a stub first so the credential 'id' can reference a stable assertion pk.
        existing = OpenBadgeAssertion.objects.create(
            certificate=certificate, keypair=keypair, credential_json={}, signed_jwt='',
            identity_salt=salt, issued_on=timezone.now(), source_fingerprint='',
        )

    credential, issued_on, valid_until = build_credential(
        certificate, assertion_id=existing.pk, issuer_profile=issuer_profile, salt=salt,
    )
    signed = sign_credential(credential, keypair, issued_on, valid_until)

    existing.keypair = keypair
    existing.credential_json = credential
    existing.signed_jwt = signed
    existing.identity_salt = salt
    existing.issued_on = issued_on
    existing.source_fingerprint = fingerprint
    existing.generated_at = timezone.now()
    existing.revoked = False
    existing.revoked_at = None
    existing.revocation_reason = None
    existing.pii_scrubbed = False
    existing.save()
    return existing


def _apply_revocation(assertion, reason):
    assertion.revoked = True
    assertion.revoked_at = timezone.now()
    assertion.revocation_reason = reason
    assertion.save(update_fields=['revoked', 'revoked_at', 'revocation_reason'])


@transaction.atomic
def revoke_badge(certificate, reason='revoked'):
    """Flip an existing badge to revoked (OB-E19). No-op if there is no badge."""
    assertion = OpenBadgeAssertion.objects.select_for_update().filter(
        certificate=certificate).first()
    if assertion and not assertion.revoked:
        _apply_revocation(assertion, reason)
    return assertion


def unrevoke_badge(certificate):
    """Re-validate a badge after relink (OB-E20): regenerate, which clears revocation."""
    if not OpenBadgeAssertion.objects.filter(certificate=certificate).exists():
        return None
    return generate_badge_for_certificate(certificate, force=True)


@transaction.atomic
def scrub_pii(certificate, reason='gdpr_deletion'):
    """Revoke and strip PII from the stored credential (OB-E22). The public endpoint then
    serves a scrubbed, revoked credential and no JWT."""
    assertion = OpenBadgeAssertion.objects.select_for_update().filter(
        certificate=certificate).first()
    if assertion is None:
        return None
    cred = dict(assertion.credential_json or {})
    subject = dict(cred.get('credentialSubject', {}))
    subject['identifier'] = []
    subject.pop('name', None)
    cred['credentialSubject'] = subject
    assertion.credential_json = cred
    assertion.signed_jwt = ''  # the old JWS still embeds PII; drop it
    assertion.revoked = True
    assertion.revoked_at = timezone.now()
    assertion.revocation_reason = reason
    assertion.pii_scrubbed = True
    assertion.save()
    return assertion


def enable_for_issuer(issuer_profile, *, force=False):
    """Ensure the issuer has a signing key, then (re)generate badges for ALL of their
    historical regular certificates. Retroactive by design (OB-E43)."""
    ensure_issuer_keypair(issuer_profile)
    qs = (Certificate.objects
          .filter(issuer_relationships__issuer=issuer_profile.user,
                  certificate_type__slug='regular-certificate')
          .distinct())
    summary = {'ok': 0, 'skipped': 0, 'failed': 0, 'total': qs.count()}
    for cert in qs.iterator():
        try:
            result = generate_badge_for_certificate(cert, force=force)
            summary['ok' if result else 'skipped'] += 1
        except Exception:
            logger.error('OB generation failed for cert %s', cert.pk, exc_info=True)  # OB-E48
            summary['failed'] += 1
    return summary


def certificates_without_active_badge(issuer_profile):
    """Eligible certificates of this issuer (regular, Active, linked, not unlinked) that do
    NOT have a non-revoked Open Badge yet. Used by the dashboard prompt and the list filter."""
    eligible = (Certificate.objects
                .filter(issuer_relationships__issuer=issuer_profile.user,
                        certificate_type__slug='regular-certificate',
                        status__name=ACTIVE_STATUS_NAME,
                        unlinked_certificate=False)
                .distinct())
    badged_ids = list(OpenBadgeAssertion.objects
                      .filter(certificate__in=eligible, revoked=False)
                      .values_list('certificate_id', flat=True))
    return eligible.exclude(id__in=badged_ids)


def generate_for_certificate_ids(issuer_profile, cert_ids, *, force=False):
    """Generate badges for the given certificate ids, scoped to this issuer (multi-tenant
    safe — never touches another issuer's certs). Ensures the issuer has a signing key."""
    ensure_issuer_keypair(issuer_profile)
    qs = (Certificate.objects
          .filter(id__in=list(cert_ids), issuer_relationships__issuer=issuer_profile.user)
          .distinct())
    summary = {'ok': 0, 'skipped': 0, 'failed': 0, 'total': qs.count()}
    for cert in qs.iterator():
        try:
            result = generate_badge_for_certificate(cert, force=force)
            summary['ok' if result else 'skipped'] += 1
        except Exception:
            logger.error('OB generation failed for cert %s', cert.pk, exc_info=True)
            summary['failed'] += 1
    return summary
