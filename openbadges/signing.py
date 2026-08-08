"""Signer abstraction for Open Badges.

v1 ships VC-JWT (compact JWS, EdDSA/Ed25519): simple, deterministic, and accepted by
common Verifiable Credentials importers. The interface (resolve_keypair / sign_credential
/ verify_jwt) is deliberately small so a Data Integrity cryptosuite (eddsa-rdfc-2022),
which the 1EdTech certification program requires, can be added later without touching
callers — the unsigned credential JSON is always stored on the assertion.
"""
import jwt as pyjwt
from django.utils import timezone

from .crypto import load_private_key, public_key_from_jwk
from .models import OpenBadgeKeypair


class NoActiveKeypair(Exception):
    """Raised when no usable signing key exists for the requested scope."""


class RevokedKeyError(Exception):
    """Raised when verifying a JWT signed by a revoked key."""


def resolve_keypair(issuer_profile) -> OpenBadgeKeypair:
    """Model C precedence: the issuer's own usable key, else the platform master key.

    A key is usable only if active and neither retired nor revoked.
    """
    if issuer_profile is not None:
        own = (OpenBadgeKeypair.objects
               .filter(owner=issuer_profile, is_active=True,
                       revoked_at__isnull=True, retired_at__isnull=True)
               .order_by('-created_at').first())
        if own:
            return own
    platform = (OpenBadgeKeypair.objects
                .filter(owner__isnull=True, is_active=True,
                        revoked_at__isnull=True, retired_at__isnull=True)
                .order_by('-created_at').first())
    if platform:
        return platform
    raise NoActiveKeypair(
        'No active Open Badges signing key. Run "manage.py ob_init_platform_key" first.'
    )


def _jwt_datetime(value):
    """Return an integer POSIX timestamp from a timezone-aware datetime.

    Naive datetimes are rejected so we never emit an ambiguous claim (OB-E32).
    """
    if timezone.is_naive(value):
        raise ValueError('Refusing to sign a naive datetime claim.')
    return int(value.timestamp())


def sign_credential(credential_json: dict, keypair: OpenBadgeKeypair,
                    issued_on, valid_until=None) -> str:
    """Return a compact VC-JWT (EdDSA) for the given unsigned credential.

    Registered claims mirror the VC dates so a JOSE verifier and a VC-aware verifier
    never disagree (OB-E33).
    """
    private_key = load_private_key(keypair.private_key_stored)
    payload = {
        'iss': credential_json['issuer']['id'],
        'sub': credential_json['credentialSubject'].get('id', credential_json['issuer']['id']),
        'jti': credential_json['id'],
        'nbf': _jwt_datetime(issued_on),
        'iat': _jwt_datetime(timezone.now()),
        'vc': credential_json,
    }
    if valid_until is not None:
        payload['exp'] = _jwt_datetime(valid_until)
    headers = {'kid': keypair.verification_method_id, 'typ': 'JWT'}
    return pyjwt.encode(payload, private_key, algorithm='EdDSA', headers=headers)


def verify_jwt(signed_jwt: str, keypair: OpenBadgeKeypair = None) -> dict:
    """Verify the signature and return the embedded credential.

    Resolves the key from the JWT 'kid' header when not supplied. Expiry is NOT enforced
    here (an expired-but-authentic badge is historically valid; the verifier flags expiry
    separately, OB-E09). Tampering -> InvalidSignatureError. A revoked key -> RevokedKeyError.
    """
    if keypair is None:
        header = pyjwt.get_unverified_header(signed_jwt)
        kid = (header.get('kid') or '').split('#')[-1]
        keypair = OpenBadgeKeypair.objects.filter(kid=kid).first()
        if keypair is None:
            raise NoActiveKeypair('Unknown signing key id in JWT header.')
    if keypair.is_revoked:
        raise RevokedKeyError('Badge was signed by a revoked key.')
    public_key = public_key_from_jwk(keypair.public_jwk)
    decoded = pyjwt.decode(
        signed_jwt, public_key, algorithms=['EdDSA'],
        options={'verify_exp': False, 'verify_aud': False},
    )
    return decoded['vc']
