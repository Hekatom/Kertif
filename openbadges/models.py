"""Open Badges 3.0 data model.

Two models keep the feature self-contained:
  - OpenBadgeKeypair: an Ed25519 signing key. owner=NULL is the Kertif platform master
    key; owner=IssuerProfile is that issuer's own key (per-issuer unique signature).
  - OpenBadgeAssertion: one signed badge per certificate (OneToOne -> regeneration is
    idempotent). Stores both the unsigned credential JSON and the signed VC-JWT so a
    second proof format (Data Integrity) can be added later without re-architecting.
"""
from django.db import models
from django.utils import timezone

from profiles.models import IssuerProfile


class OpenBadgeKeypair(models.Model):
    """An Ed25519 keypair used to sign Open Badges.

    Lifecycle states:
      - active (is_active=True, not retired, not revoked): signs new badges.
      - retired (retired_at set): no new signing, but its public key STAYS in the DID
        document so previously issued badges keep verifying.
      - revoked (revoked_at set): compromised; removed from the DID document so every
        badge it signed is rejected by verifiers.
    """
    owner = models.ForeignKey(
        IssuerProfile, null=True, blank=True, on_delete=models.CASCADE,
        related_name='ob_keypairs',
        help_text='NULL = Kertif platform master key. Set = issuer-owned key (Model C).'
    )
    kid = models.CharField(max_length=128, unique=True)
    algorithm = models.CharField(max_length=20, default='EdDSA')
    public_jwk = models.JSONField()
    private_key_stored = models.TextField()  # encrypted at rest when a secret is configured
    did = models.CharField(max_length=255)   # did:web base this key belongs to
    is_active = models.BooleanField(default=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    retired_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = 'Open Badge Keypair'
        verbose_name_plural = 'Open Badge Keypairs'
        ordering = ['-created_at']

    def __str__(self):
        scope = self.owner.name if self.owner else 'PLATFORM'
        return f'OB key {self.kid} ({scope})'

    @property
    def is_revoked(self):
        return self.revoked_at is not None

    @property
    def is_retired(self):
        return self.retired_at is not None

    @property
    def is_usable_for_signing(self):
        return self.is_active and not self.is_revoked and not self.is_retired

    @property
    def verification_method_id(self):
        return f'{self.did}#{self.kid}'


class OpenBadgeAssertion(models.Model):
    """One signed Open Badge 3.0 credential for one certificate."""
    certificate = models.OneToOneField(
        'certificates.Certificate', on_delete=models.CASCADE, related_name='open_badge'
    )
    keypair = models.ForeignKey(
        OpenBadgeKeypair, on_delete=models.PROTECT, related_name='assertions'
    )
    credential_json = models.JSONField()  # unsigned OB 3.0 VC (for re-signing / DI proof later)
    signed_jwt = models.TextField()        # compact VC-JWT (EdDSA)
    badge_version = models.CharField(max_length=10, default='3.0')

    # Salt used for the recipient e-mail IdentityObject hash. Stored so reads are stable
    # and so an e-mail change can deterministically produce a new salt+hash.
    identity_salt = models.CharField(max_length=64)

    # Badge issuance date = certificate's ORIGINAL date, never generation time.
    issued_on = models.DateTimeField()
    generated_at = models.DateTimeField(default=timezone.now)

    # Hosted revocation (source of truth for the status endpoint).
    revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(null=True, blank=True)

    # sha256 of the certificate fields that feed the badge; lets the retroactive command
    # detect "source changed since last generation" and re-sign only what changed.
    source_fingerprint = models.CharField(max_length=64)

    # Set once the credential has been scrubbed of PII (GDPR / LFPDPPP cancellation).
    pii_scrubbed = models.BooleanField(default=False)

    class Meta:
        verbose_name = 'Open Badge Assertion'
        verbose_name_plural = 'Open Badge Assertions'
        ordering = ['-generated_at']

    def __str__(self):
        state = 'revoked' if self.revoked else 'valid'
        return f'OpenBadge for Certificate #{self.certificate_id} ({state})'
