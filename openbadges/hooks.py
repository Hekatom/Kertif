"""Thin lifecycle hooks called from the certificates app. Each is wrapped so an Open
Badges failure can never block the core certificate flow (mirrors notifications.utils).
They only act on certificates that already have a badge, so they are safe to call
unconditionally even before any issuer has enabled Open Badges.
"""
import logging

logger = logging.getLogger('openbadges')


def _has_badge(certificate):
    try:
        from .models import OpenBadgeAssertion
        return OpenBadgeAssertion.objects.filter(certificate=certificate).exists()
    except Exception:
        return False


def on_certificate_unlinked(certificate):
    """Unlink / GDPR-style removal -> revoke the badge (OB-E19)."""
    try:
        if _has_badge(certificate):
            from . import services
            services.revoke_badge(certificate, reason='certificate_unlinked')
    except Exception:
        logger.error('OB unlink hook failed for cert %s', getattr(certificate, 'pk', '?'),
                     exc_info=True)


def on_certificate_relinked(certificate):
    """Relink accepted -> un-revoke / re-sign the badge (OB-E20)."""
    try:
        if _has_badge(certificate):
            from . import services
            services.unrevoke_badge(certificate)
    except Exception:
        logger.error('OB relink hook failed for cert %s', getattr(certificate, 'pk', '?'),
                     exc_info=True)


def on_recipient_email_changed(certificate):
    """Recipient e-mail changed -> regenerate so the identity hash is current (OB-E21)."""
    try:
        if _has_badge(certificate):
            from . import services
            services.generate_badge_for_certificate(certificate, force=True)
    except Exception:
        logger.error('OB email-change hook failed for cert %s', getattr(certificate, 'pk', '?'),
                     exc_info=True)


def on_certificate_activated(certificate):
    """Certificate became Active (payment approved) -> auto-generate its Open Badge.

    This is what makes badges automatic: a paid regular certificate gets its badge the
    moment it is activated, signed with the issuer's own key (created on first use). No-op
    for non-eligible certs (non-regular, no issuer, inactive issuer, missing data) and
    fully fail-safe so it never blocks the payment flow.
    """
    try:
        from . import services
        issuer_profile = services.resolve_issuer_profile(certificate)
        if issuer_profile and issuer_profile.is_active and issuer_profile.is_completed:
            services.ensure_issuer_keypair(issuer_profile)  # unique per-issuer signature
        services.generate_badge_for_certificate(certificate)
    except Exception:
        logger.error('OB activation hook failed for cert %s', getattr(certificate, 'pk', '?'),
                     exc_info=True)
