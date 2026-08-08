"""did:web DID document construction.

A DID document is the public "identity card" verifiers fetch to confirm a badge's
signature. It lists the non-revoked verification methods (keys). Retired keys STAY listed
so old badges keep verifying (OB-E27); a revoked key is ABSENT so its badges are rejected
(OB-E31).
"""
from .models import OpenBadgeKeypair

DID_CONTEXT = [
    'https://www.w3.org/ns/did/v1',
    'https://w3id.org/security/suites/jws-2020/v1',
]


def _verification_method(keypair, controller):
    return {
        'id': f'{controller}#{keypair.kid}',
        'type': 'JsonWebKey2020',
        'controller': controller,
        'publicKeyJwk': keypair.public_jwk,
    }


def _build(did_id, keypairs, controller=None):
    controller = controller or did_id
    methods = [_verification_method(k, controller) for k in keypairs]
    return {
        '@context': DID_CONTEXT,
        'id': did_id,
        'verificationMethod': methods,
        'assertionMethod': [m['id'] for m in methods],
    }


def _non_revoked_platform_keys():
    return list(OpenBadgeKeypair.objects.filter(
        owner__isnull=True, revoked_at__isnull=True).order_by('created_at'))


def platform_did_document():
    from .builder import platform_did
    did = platform_did()
    return _build(did, _non_revoked_platform_keys(), controller=did)


def issuer_did_document(issuer_profile):
    """Per-issuer DID doc. Lists the issuer's own non-revoked keys; if it has none it
    delegates to the platform key (OB-E42)."""
    from .builder import issuer_did, platform_did
    did = issuer_did(issuer_profile.pk)
    own = list(OpenBadgeKeypair.objects.filter(
        owner=issuer_profile, revoked_at__isnull=True).order_by('created_at'))
    if own:
        return _build(did, own, controller=did)
    # Delegate: reference the platform keys under their platform controller.
    platform = _non_revoked_platform_keys()
    doc = _build(did, platform, controller=platform_did())
    return doc
