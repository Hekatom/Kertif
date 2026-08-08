"""Low-level cryptography for Open Badges 3.0 signing.

Ed25519 keypairs. Public key published as a JWK (OKP/Ed25519). Private key stored
PEM-encoded and (in production) encrypted at rest with a Fernet key derived from the
KERTIF_OB_KEY_SECRET environment variable. No private key material is ever exposed in
a view, admin field, API response, or log line.
"""
import base64
import hashlib

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.fernet import Fernet
from django.conf import settings

_ENC_PREFIX = "enc:"      # Fernet-encrypted PEM
_PLAIN_PREFIX = "plain:"  # unencrypted PEM (dev only, no secret configured)


def b64url(data: bytes) -> str:
    """URL-safe base64 without padding (JWK / JWS convention)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _fernet():
    """Return a Fernet instance derived from the configured secret, or None.

    The secret can be any string; we derive a stable 32-byte key from it. If no secret
    is configured (typical in local dev / tests) private keys are stored unencrypted and
    clearly marked so this is auditable.
    """
    secret = getattr(settings, "OB_KEY_ENCRYPTION_SECRET", None)
    if not secret:
        return None
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def generate_keypair():
    """Create a new Ed25519 keypair.

    Returns (stored_private, public_jwk, kid):
      - stored_private: the string to persist (encrypted if a secret is configured).
      - public_jwk: dict, safe to publish.
      - kid: deterministic key id (RFC 7638-style thumbprint), used in JWT header + DID.
    """
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    public_raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    x = b64url(public_raw)
    # RFC 7638 thumbprint for OKP keys uses the members crv, kty, x in lexicographic order.
    thumb_input = '{"crv":"Ed25519","kty":"OKP","x":"%s"}' % x
    kid = b64url(hashlib.sha256(thumb_input.encode("utf-8")).digest())[:24]
    public_jwk = {"kty": "OKP", "crv": "Ed25519", "x": x, "kid": kid, "alg": "EdDSA"}

    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")

    f = _fernet()
    if f:
        stored_private = _ENC_PREFIX + f.encrypt(pem.encode("utf-8")).decode("ascii")
    else:
        stored_private = _PLAIN_PREFIX + pem
    return stored_private, public_jwk, kid


def load_private_key(stored_private: str) -> Ed25519PrivateKey:
    """Reconstruct the Ed25519 private key from its stored representation."""
    if stored_private.startswith(_ENC_PREFIX):
        f = _fernet()
        if not f:
            raise ValueError(
                "Private key is encrypted but KERTIF_OB_KEY_SECRET is not configured."
            )
        pem = f.decrypt(stored_private[len(_ENC_PREFIX):].encode("utf-8")).decode("utf-8")
    elif stored_private.startswith(_PLAIN_PREFIX):
        pem = stored_private[len(_PLAIN_PREFIX):]
    else:  # legacy / raw PEM
        pem = stored_private
    return serialization.load_pem_private_key(pem.encode("utf-8"), password=None)


def public_key_from_jwk(jwk: dict) -> Ed25519PublicKey:
    """Reconstruct the Ed25519 public key from a published JWK."""
    return Ed25519PublicKey.from_public_bytes(b64url_decode(jwk["x"]))
