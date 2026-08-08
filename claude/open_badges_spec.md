# Kertif — Open Badges 3.0 Specification, Edge Cases & Test Plan

Status: **IMPLEMENTED IN LOCAL — not yet deployed to production.** Built in the isolated
`openbadges` app with 49 functional tests (full project suite 322 green). This document remains the
source of truth; §11 (Validation against the live standard) and §12 (Implementation map) record what
shipped and how it differs from the original design. Deploy to prod only after local QA.

Owner: Patrick. Author: Claude. Last updated: 2026-06-15.

---

## 0. Goal & non-negotiable principles

Export Kertif certificates as **Open Badges 3.0** credentials so they interoperate with LinkedIn,
Credly, Canvas LMS, and any W3C Verifiable Credentials (VC) verifier.

Hard requirements from Patrick:
1. **Retroactive**: an issuer can turn Open Badges on and have it applied to ALL their existing
   certificates automatically, with the badge's issuance date = the certificate's original date.
2. **Every edge case must work** — empty data, unlinked certs, email changes, deletions, key rotation.
3. **Future-compatible with multi-tenant / white-label**: an issuer may bring their own cryptographic
   key and (later) their own domain. The data model must support this from day one even if the UI for
   it ships later.
4. Follow all existing project rules (`project_context.md`): no `forms.py`, FBV only, English code,
   i18n UI, slug lookups, no hardcoded IDs.

Cost: **$0.** Open Badges 3.0 is an open 1EdTech/W3C standard. Signing uses Ed25519 via the
`cryptography` library (or `PyJWT[crypto]`). No paid service is required. Optional automated push to
LinkedIn's API needs the LinkedIn Partner Program; we will instead use the free manual "Add to
profile" URL flow.

---

## 1. Standard & format decisions

### 1.1 Spec version
- **Open Badges 3.0** (1EdTech), which is a profile of **W3C Verifiable Credentials Data Model 2.0**.
- The credential type is `["VerifiableCredential", "OpenBadgeCredential"]`.

### 1.2 Proof format — decision: **VC-JWT (EdDSA / Ed25519)** for v1
Two proof mechanisms exist in OB 3.0:
- **Data Integrity Proof** (`eddsa-rdfc-2022`): requires RDF canonicalization (URDNA2015) → needs
  `pyld` + a JSON-LD processor. Heavy, fragile, hard to test deterministically.
- **VC-JWT** (`jwt_vc_json` / JOSE): the credential is serialized and signed as a compact JWS using
  EdDSA. Simple, deterministic, fully supported by `PyJWT`, and accepted by LinkedIn/Credly importers.

**Decision: ship VC-JWT first.** Keep the unsigned credential JSON stored so we can also emit a Data
Integrity Proof later without re-architecting. The signing layer is abstracted behind a `signer`
interface so a second cryptosuite can be added.

### 1.3 Issuer identity — decision: **`did:web`**
- Platform DID: `did:web:kertif.com` → resolves to `https://kertif.com/.well-known/did.json`.
- Per-issuer DID (multi-tenant ready): `did:web:kertif.com:issuers:{issuer_id}` →
  `https://kertif.com/issuers/{issuer_id}/did.json`.
- White-label (future): `did:web:{custom_domain}` once the domain is DNS+TLS verified.
- The DID document lists every **non-revoked** verification method (current + retired keys) so old
  badges keep verifying after key rotation.

### 1.4 Issuer-vs-Kertif identity — decision: **Model B (org name, Kertif-signed)**
The badge's `issuer` shows the **organization's** name/url/image (the `IssuerProfile`). The
cryptographic signature is made with **Kertif's platform master key** by default. LinkedIn shows
`Org Name`, verification chains to Kertif's DID. This is the Badgr/Canvas model.

The schema also supports **Model C (issuer's own key)** from day one: if the issuer has an active
`OpenBadgeKeypair`, that key signs instead, and the issuer's DID is used. UI to opt into Model C may
ship later; the data model and signer resolution already handle it.

---

## 2. Data model (proposed)

New app: `openbadges` (keeps OB concerns isolated; mirrors the `digitization`/`notifications` pattern).

```python
# openbadges/models.py  (FBV project — models only, no forms)

class OpenBadgeKeypair(models.Model):
    """An Ed25519 keypair used to sign badges.
    owner = NULL  -> Kertif platform master key.
    owner = IssuerProfile -> that issuer's own key (Model C / white-label)."""
    owner = models.ForeignKey(IssuerProfile, null=True, blank=True,
                              on_delete=models.CASCADE, related_name='ob_keypairs')
    kid = models.CharField(max_length=128, unique=True)      # key id used in JWT header + DID
    algorithm = models.CharField(max_length=20, default='EdDSA')
    public_jwk = models.JSONField()                          # public key, safe to expose
    private_key_pem = models.TextField()                     # encrypted at rest in prod (see §9)
    did = models.CharField(max_length=255)                   # did:web base this key belongs to
    is_active = models.BooleanField(default=True)            # only one active per owner at a time
    revoked_at = models.DateTimeField(null=True, blank=True) # revoked = badges signed by it are INVALID
    retired_at = models.DateTimeField(null=True, blank=True) # retired = no new signing, old still valid
    created_at = models.DateTimeField(default=timezone.now)

class OpenBadgeAssertion(models.Model):
    """One signed Open Badge per certificate. OneToOne so regeneration is idempotent."""
    certificate = models.OneToOneField('certificates.Certificate', on_delete=models.CASCADE,
                                       related_name='open_badge')
    keypair = models.ForeignKey(OpenBadgeKeypair, on_delete=models.PROTECT, related_name='assertions')
    credential_json = models.JSONField()      # the unsigned OB 3.0 VC (for re-signing / DI proof later)
    signed_jwt = models.TextField()           # the compact JWS (VC-JWT)
    badge_version = models.CharField(max_length=10, default='3.0')
    # issuance date of the BADGE = certificate's original date, NOT generation time:
    issued_on = models.DateTimeField()        # mirrors certificate.issue_date / creation_date
    generated_at = models.DateTimeField(default=timezone.now)  # when we actually built it
    # revocation (OB hosted-revocation semantics):
    revoked = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(null=True, blank=True)
    # integrity: detect when source cert changed and badge is stale
    source_fingerprint = models.CharField(max_length=64)  # sha256 of the cert fields that feed the badge
```

Notes:
- `OneToOneField(certificate)` guarantees no duplicate badges and makes regeneration a `get_or_create`.
- `keypair = PROTECT` so we never orphan an assertion's signing key record.
- `source_fingerprint` lets the retroactive command detect "cert changed since last generation" and
  re-sign only what changed.

---

## 3. The credential shape (OB 3.0 VC)

```jsonc
{
  "@context": [
    "https://www.w3.org/ns/credentials/v2",
    "https://purl.imsglobal.org/spec/ob/v3p0/context-3.0.3.json"
  ],
  "id": "https://kertif.com/ob/assertions/{assertion_id}",
  "type": ["VerifiableCredential", "OpenBadgeCredential"],
  "issuer": {
    "id": "did:web:kertif.com:issuers:{issuer_id}",
    "type": ["Profile"],
    "name": "Instituto XYZ",            // IssuerProfile.name (snapshot at issuance)
    "url": "https://instituto-xyz.com", // omitted if IssuerProfile.website is null
    "image": { "id": "https://kertif.com/media/.../logo.png", "type": "Image" } // omitted if none
  },
  "validFrom": "2024-03-01T00:00:00Z",  // certificate.issue_date (NOT generation time)
  "validUntil": "2026-03-01T00:00:00Z", // certificate.expiration_date (omitted if null)
  "credentialSubject": {
    "type": ["AchievementSubject"],
    // recipient identity: if recipient is a Kertif user with a stable id we can use a URL;
    // otherwise we hash the email per OB IdentityObject rules (salted sha256):
    "identifier": [{
      "type": "IdentityObject",
      "identityType": "emailAddress",
      "hashed": true,
      "salt": "{random_salt}",
      "identityHash": "sha256$<hex>"
    }],
    "achievement": {
      "id": "https://kertif.com/ob/achievements/{course_or_cert_key}",
      "type": ["Achievement"],
      "name": "Curso de Django Avanzado",   // course_name snapshot
      "description": "…",                    // course.description or fallback
      "criteria": { "narrative": "…" },
      "image": { "id": "https://kertif.com/media/.../diploma.png", "type": "Image" } // optional
    }
  },
  "credentialStatus": {                       // revocation pointer (see §6)
    "id": "https://kertif.com/ob/assertions/{assertion_id}/status",
    "type": "1EdTechRevocationList"
  },
  "proof": { … }   // present only in the JSON-LD/DI variant; VC-JWT carries the proof in the JWS
}
```

### Public endpoints (FBV, JsonResponse with `application/json` + CORS `*`)
- `GET /.well-known/did.json` → platform DID document (lists active+retired platform keys).
- `GET /issuers/{issuer_id}/did.json` → per-issuer DID document.
- `GET /ob/issuers/{issuer_id}` → issuer Profile JSON-LD.
- `GET /ob/achievements/{key}` → Achievement definition JSON-LD.
- `GET /ob/assertions/{assertion_id}` → the credential (JSON or `?format=jwt` for the JWS).
- `GET /ob/assertions/{assertion_id}/status` → revocation status object.
- Recipient-facing download (authenticated): `GET /certificates/<id>/badge.json` and `…/badge.png` (baked).

---

## 4. EDGE CASES — exhaustive

Each edge case has an ID (`OB-Exx`). Every one maps to a test in §7.

### A. Certificate data completeness
- **OB-E01** Cert has no `course` FK (course soft-deleted, SET_NULL) → use `course_name` snapshot.
- **OB-E02** Cert has neither `course` nor `course_name` → cannot build Achievement → **skip + log**, no crash.
- **OB-E03** `recipient` User is null, only `recipient_email` set → subject identity via salted email hash.
- **OB-E04** `recipient_email` is empty/blank (legacy rows despite `null=False`) → **skip + log** (no subject id).
- **OB-E05** `recipient_email` malformed → still hashable, but log a warning; do not block.
- **OB-E06** `recipient_name` and `recipient_last_name` both null → omit subject `name` (OB allows), badge still valid.
- **OB-E07** `issue_date` null → fall back to `creation_date.date()`. (`creation_date` always has a default.)
- **OB-E08** `expiration_date` null → omit `validUntil`.
- **OB-E09** `expiration_date` already in the past at generation → still emit; badge is historically valid, `validUntil` set correctly (verifier marks expired).
- **OB-E10** `expiration_date` < `issue_date` (data error) → emit but log warning; do not silently swallow.
- **OB-E11** Cert has `CertificateRenewal` rows with a later expiration → `validUntil` uses the latest renewal's `renewal_expiration_date`, not the original.
- **OB-E12** `course.description` null → Achievement.description falls back to a generic string built from course_name.
- **OB-E13** Unicode / emoji in name/course → UTF-8 preserved through JSON + JWT; round-trips byte-for-byte.
- **OB-E14** Very long course_name (255) / description (TextField) → JWT builds; no truncation.
- **OB-E15** `issuer_certificate_image` / `diploma_file` referenced but file missing on disk → omit `image` (do not emit a URL that 404s); log.
- **OB-E16** Cert `certificate_type` is null → cannot classify → **skip + log**.
- **OB-E17** Cert type is `issuer-certificate` or `kertif-issued-certificate` → **excluded** from badging (only `regular-certificate` gets a public Open Badge).

### B. Lifecycle / unlink / relink / mutation
- **OB-E18** Cert `unlinked_certificate=True` at generation time → do **not** issue; if a badge already exists, **revoke** it.
- **OB-E19** Cert unlinked AFTER a badge exists → assertion flips `revoked=True`, status endpoint returns revoked, JSON shows `credentialStatus` revoked.
- **OB-E20** Cert re-linked (relink accepted) after being unlinked → assertion `revoked` flips back to False (un-revoke / re-sign), status endpoint reflects valid again.
- **OB-E21** Recipient email changed via `issuer_update_recipient_email` → identityHash is stale → assertion auto-regenerates (new salt+hash), `source_fingerprint` mismatch triggers re-sign.
- **OB-E22** GDPR deletion / anonymization (`recipient='[ELIMINADO]'`) → assertion **revoked** AND `credential_json` scrubbed of PII (name/email hash removed or replaced), public endpoint no longer serves the PII.
- **OB-E23** Recipient User deleted but cert shell retained → badge revoked; subject becomes anonymous shell.
- **OB-E24** Course renamed after badge issued → badge keeps the `course_name` snapshot it was signed with (signed data is immutable); regeneration would pick up the new name only on explicit `--force`.
- **OB-E25** Cert status is not Active (still pending payment) → no badge (badges only for Active/issued certs).

### C. Cryptography & keys
- **OB-E26** No active keypair exists when generation is requested → fail with a clear error, never crash; surface actionable message.
- **OB-E27** Key rotation: platform master key retired and a new one activated → **old badges still verify** (retired key remains in DID doc); new badges use new key.
- **OB-E28** Key **revoked** (compromise) vs **retired**: badges signed by a *revoked* key must be reported invalid; badges signed by a *retired* key remain valid.
- **OB-E29** Both an issuer-own active key and the platform key exist → signer resolution picks the issuer's own key (Model C precedence).
- **OB-E30** Issuer's own key exists but issuer is `is_active=False` → existing badges remain valid; new generation blocked.
- **OB-E31** DID document must contain exactly the non-revoked verification methods; a revoked key must be **absent** so verifiers reject its badges.
- **OB-E32** `validFrom`/`validUntil` must be timezone-aware ISO-8601 with `Z`; a naive datetime must be rejected/normalized (no naive-datetime bug).
- **OB-E33** JWT `iat`/`nbf`/`exp` must be consistent with VC `validFrom`/`validUntil` (no contradiction that makes verifiers reject).
- **OB-E34** Tampering: flipping any byte of the payload must make signature verification fail (round-trip verify test).

### D. Issuer identity / multi-tenant / white-label
- **OB-E35** IssuerProfile not `is_completed` or not `is_active` → cannot generate badges (no verified identity) → block + clear message.
- **OB-E36** IssuerProfile `name`/`website`/`image` changed after issuance → the live issuer endpoint serves current values; the signed JWT keeps the snapshot it was signed with. Documented trade-off; both must be internally consistent.
- **OB-E37** IssuerProfile `website` null → issuer JSON omits `url` (never emit empty/invalid URL).
- **OB-E38** IssuerProfile `profile_picture` null → issuer JSON omits `image`.
- **OB-E39** Two issuers badge the same recipient email → two independent assertions, distinct `issuer.id`; no collision.
- **OB-E40** Multi-tenant isolation: issuer A can never generate, sign, revoke, or read issuer B's badges. Every generation/retroactive op is scoped to the authenticated issuer.
- **OB-E41** White-label custom domain not yet verified → DID falls back to `did:web:kertif.com:issuers:{id}` (never emit an unverified custom-domain DID).
- **OB-E42** Per-issuer DID document (`/issuers/{id}/did.json`) lists only that issuer's own keys; if the issuer has none, it lists the platform key it delegates to.

### E. Retroactivity
- **OB-E43** Issuer enables OB → generate for ALL their historical `regular-certificate`s; `validFrom` = each cert's original `issue_date`/`creation_date`.
- **OB-E44** Retroactive run skips unlinked certs and revokes any pre-existing badge for them.
- **OB-E45** Retroactive run excludes issuer-type / kertif-issued certs.
- **OB-E46** Re-running the retroactive command is **idempotent**: existing valid assertions are skipped (or updated only if `source_fingerprint` changed); no duplicates (OneToOne enforces this).
- **OB-E47** Large volume (e.g. 5,000 certs) → batched, per-cert transaction, does not time out, resumable after interruption.
- **OB-E48** Partial failure mid-batch (one cert raises) → that cert is logged and skipped; the rest still complete; command reports a summary of ok/skipped/failed.
- **OB-E49** `--force` regenerates/re-signs even unchanged assertions (used after key rotation); `issued_on` stays = original cert date.
- **OB-E50** Cert issued before the issuer completed their profile → uses the issuer's current (only available) identity at generation time.

### F. Public endpoints / verification / interop
- **OB-E51** `GET /ob/assertions/{id}` for non-existent id → **404 as JSON**, not an HTML error page.
- **OB-E52** Assertion for a revoked/unlinked cert → endpoint returns the credential with revoked status (HTTP 200 + `revoked:true`), NOT 404 (verifiers must be able to read revocation).
- **OB-E53** Correct `Content-Type` (`application/json`; DID/JSON-LD as `application/ld+json` where appropriate) and CORS `Access-Control-Allow-Origin: *` on all OB endpoints (cross-origin verifiers).
- **OB-E54** `@context` array contains the exact OB 3.0 + VC 2.0 context URLs; a malformed context must fail our own validation test.
- **OB-E55** Baked badge PNG: credential embedded in an `iTXt` chunk keyed `openbadgecredential`; re-extracting yields the identical JWS.
- **OB-E56** Cert has no image to bake → PNG baking unavailable → JSON/JWT download still offered; UI degrades gracefully.
- **OB-E57** LinkedIn "Add to profile" URL is built with the correct params (name, issue year/month, expiration, cert id, cert url); missing optional fields (e.g. no expiration) are simply omitted.
- **OB-E58** DID document JSON validates against did:web expectations (id, verificationMethod[], assertionMethod[]).
- **OB-E59** VC-JWT `?format=jwt` returns the compact JWS with `Content-Type: application/jwt`; default returns the JSON credential.

### G. i18n / UI
- **OB-E60** Badge string values (course_name/description) are stored as-issued (no translation of signed data); the *download page* UI strings are i18n-wrapped (`{% trans %}`).
- **OB-E61** Recipient download page and issuer "enable Open Badges" UI render in both EN and ES-MX.

### H. Concurrency / integrity
- **OB-E62** Two simultaneous generation requests for the same cert → `select_for_update` + OneToOne → exactly one assertion, no IntegrityError leak to the user.
- **OB-E63** Regeneration while a verifier fetches → reader always sees a complete last-good assertion (atomic swap, no half-written JSON).

---

## 5. Signer abstraction (so DI-proof / own-keys slot in later)

```python
# openbadges/signing.py
def resolve_keypair(issuer_profile) -> OpenBadgeKeypair:
    """Model C precedence: issuer's own active key, else platform master active key.
    Raises NoActiveKeypair if neither exists (OB-E26)."""

def sign_credential(credential_json: dict, keypair: OpenBadgeKeypair) -> str:
    """Return compact VC-JWT (EdDSA). Timezone-aware claims (OB-E32/E33)."""

def verify_jwt(signed_jwt: str) -> dict:
    """Verify against the keypair's public JWK; raise on tamper (OB-E34) or revoked key (OB-E28)."""
```

---

## 6. Revocation model

- Hosted revocation: `GET /ob/assertions/{id}/status` returns whether the assertion is revoked.
- `OpenBadgeAssertion.revoked` is the source of truth; flipped by:
  - unlink (OB-E19), GDPR deletion (OB-E22), recipient deletion (OB-E23), manual issuer revoke.
- Un-revoke on relink (OB-E20).
- A badge signed by a **revoked key** (OB-E28) is invalid regardless of `assertion.revoked`.

---

## 7. AUTOMATED TEST PLAN (Open Badges)

Test module: `openbadges/tests.py`. Group by class. Each `OB-Exx` above MUST be covered. Tests are
**functional** (build a real cert via helpers, generate a real badge, verify the real JWS, hit the real
endpoints via the test client). No mocking of our own crypto.

### 7.1 `OpenBadgeKeypairTests`
- creates a platform master key; exactly one active platform key invariant.
- issuer-own key creation; `resolve_keypair` precedence (OB-E29, OB-E30).
- rotation: retire old + activate new; old key still in DID doc, signs nothing new (OB-E27).
- revocation: revoked key removed from DID doc; its badges fail verify (OB-E28, OB-E31).
- `NoActiveKeypair` raised cleanly when none active (OB-E26).

### 7.2 `CredentialBuilderTests` (pure builder, no signing)
- OB-E01/02 course fallback + skip-no-course.
- OB-E03/04/05 subject identity from email hash; skip on empty email.
- OB-E06 omit name when both null.
- OB-E07 issue_date fallback to creation_date.
- OB-E08/09/10/11 validUntil rules incl. renewals + past + inverted dates.
- OB-E12 description fallback.
- OB-E13 unicode round-trip.
- OB-E14 long strings.
- OB-E15 missing image file → no image key.
- OB-E16/17 null type / issuer-type exclusion.
- OB-E37/E38 issuer url/image omission.
- OB-E54 `@context` exactness.

### 7.3 `SigningAndVerifyTests`
- sign → verify round-trip succeeds.
- OB-E34 tamper a byte → verify fails.
- OB-E32 naive datetime rejected/normalized; claims are tz-aware `Z`.
- OB-E33 iat/exp consistent with validFrom/validUntil.
- OB-E28 badge signed by later-revoked key fails verify.

### 7.4 `LifecycleTests`
- OB-E18 unlinked at gen → no badge / revoke existing.
- OB-E19 unlink after gen → revoked flips, status endpoint revoked.
- OB-E20 relink → un-revoke.
- OB-E21 email change → regenerate (fingerprint mismatch).
- OB-E22 GDPR anonymize → revoke + PII scrubbed from credential_json + endpoint.
- OB-E23 recipient delete → revoke.
- OB-E24 course rename → snapshot immutable unless --force.
- OB-E25 non-active cert → no badge.

### 7.5 `RetroactiveCommandTests` (`manage.py generate_open_badges --issuer <id>`)
- OB-E43 generates for all historical regular certs; validFrom = original date.
- OB-E44 skips/revokes unlinked.
- OB-E45 excludes issuer-type.
- OB-E46 idempotent re-run (no dupes; OneToOne).
- OB-E47 volume batch (parametrize ~200 certs in test, assert all + no timeout).
- OB-E48 partial failure → summary ok/skipped/failed, others succeed.
- OB-E49 `--force` re-signs unchanged; issued_on preserved.
- OB-E50 cert predating profile completion uses current identity.
- OB-E40 isolation: command scoped to one issuer never touches another's certs.

### 7.6 `PublicEndpointTests` (Django test client)
- OB-E51 unknown assertion → 404 JSON.
- OB-E52 revoked assertion → 200 + revoked status (not 404).
- OB-E53 Content-Type + CORS headers on every OB endpoint.
- OB-E58 DID document shape (platform + per-issuer).
- OB-E59 `?format=jwt` → `application/jwt`; default → JSON.
- OB-E42 per-issuer DID lists only that issuer's keys / delegates to platform.

### 7.7 `BakedBadgeTests`
- OB-E55 bake PNG → extract → identical JWS.
- OB-E56 no image → baking unavailable, JSON still downloadable.

### 7.8 `InteropTests`
- OB-E57 LinkedIn add-to-profile URL params (with and without expiration).
- OB-E54 context validity asserted against a stored copy of the OB 3.0 context.

### 7.9 `MultiTenantTests`
- OB-E39 two issuers, same recipient → two assertions, distinct issuer.id.
- OB-E40 cross-issuer access denied (view-level + command-level).
- OB-E41 unverified custom domain → falls back to kertif subpath DID.
- OB-E35 incomplete/inactive issuer → generation blocked.

### 7.10 `ConcurrencyTests`
- OB-E62 simultaneous generation → exactly one assertion (use `transaction` + threading or `select_for_update` assertion).
- OB-E63 atomic swap on regeneration.

### 7.11 `I18nTests`
- OB-E60/E61 download + enable pages render EN and ES-MX; signed data untranslated.

---

## 8. Dependencies
- `PyJWT[crypto]` (brings `cryptography`) — Ed25519 signing/verification. Pure-python, free.
- `Pillow` (already present, used for hero/image work) — PNG baking (iTXt chunk).
- No `pyld` for v1 (only needed if/when we add Data Integrity proofs).

---

## 9. Security / production notes
- **Private keys**: `private_key_pem` must be encrypted at rest in production (Fernet via a
  `KERTIF_OB_KEY_SECRET` env var, or KMS). Never commit a private key. Never expose it in any view,
  admin readonly field, log line, or API.
- Master key generation is a one-time `manage.py ob_init_platform_key` command; store the secret in
  the server `.env` (already git-ignored).
- Public endpoints are unauthenticated by design (verifiers are anonymous) but must never leak PII
  beyond what the recipient consented to publish (the public certificate page already governs this).
- Reuse the existing GDPR/LFPDPPP deletion protocol (`project_context.md` §24): deletion must also
  revoke + scrub the badge (OB-E22).

---

## 10. Rollout sequence (when approved)
1. `openbadges` app + models + migration.
2. Platform key init command + DID document endpoints.
3. Credential builder (all §4.A edge cases) + signer + verifier.
4. Public assertion/issuer/achievement/status endpoints (+ CORS).
5. Retroactive management command.
6. Lifecycle hooks (unlink/relink/email-change/GDPR) wired to revoke/regenerate.
7. Recipient download UI + issuer "enable Open Badges" toggle (i18n).
8. Baked PNG + LinkedIn add-to-profile URL.
9. Full `openbadges/tests.py` green (every OB-Exx).
10. Deploy + production QA.

**Estimated effort: 3–4 focused sessions.** Nothing here is built yet.

---

## 11. Validation against the live standard (verified 2026-06-15)

Checked the design against the authoritative 1EdTech / W3C sources before building:

| Item | Original design | Live standard | Action taken |
|---|---|---|---|
| `@context` | v2 + `context-3.0.3.json` | identical (3.0.3 current) | kept |
| Credential `type` | `["VerifiableCredential","OpenBadgeCredential"]` | `OpenBadgeCredential` is canonical; `AchievementCredential` is its alias in the 3.0.3 context | kept |
| **Proof format** | VC-JWT / EdDSA only | **Cert guide §3.1.1 requires issuers to use a Data Integrity proof (`eddsa-rdfc-2022` or `ecdsa-sd-2023`) for 1EdTech _certification_.** VC-JWT is a valid W3C securing mechanism and interoperates, but is NOT on the certification list. | **Shipped VC-JWT first** (simple, deterministic, $0, interoperable) behind a signer abstraction. Data Integrity is a future milestone needing `pyld` (URDNA2015). The unsigned `credential_json` is stored so we can add the DI proof and re-sign via `--force` without re-architecture. |
| `credentialStatus` type | `1EdTechRevocationList` | term is not in the 3.0.3 context; W3C `BitstringStatusList` is the current mechanism | kept `1EdTechRevocationList` for the hosted-status v1 (matches Badgr/Canvas real-world usage); migrating to `BitstringStatusList` is a documented follow-up. Revocation truth lives in `OpenBadgeAssertion.revoked` + the status endpoint, independent of the credential body. |
| Identity model | Model B (Kertif master key signs) | — | **Shipped Model C as the default** per Patrick's request: each issuer gets a unique custodial key under `did:web:kertif.com:issuers:{id}`; platform master key is the fallback. |
| 1EdTech membership/cert | — | implementing/issuing is **free, no registration**; the ~$5,000/yr membership only buys the optional "Certified" trademark + directory listing | documented; not required for valid, verifiable badges. |

### New design refinement made during implementation
- **`source_fingerprint` = identity/validity fields only** (recipient e-mail, issue/expiration/renewal
  dates, cert type, issuer id) — NOT cosmetic fields. This cleanly separates OB-E21 (e-mail change →
  auto-regenerate) from OB-E24 (course rename → signed snapshot stays unless `--force`), which were in
  tension in the original spec.

## 12. Implementation map (what shipped)

New app `openbadges/` (zero new dependencies — `cryptography`, `PyJWT`, `Pillow` already present):

| File | Responsibility |
|---|---|
| `crypto.py` | Ed25519 keygen, JWK, RFC-7638 `kid`, Fernet encryption-at-rest (`KERTIF_OB_KEY_SECRET`). |
| `models.py` | `OpenBadgeKeypair` (platform/issuer, active/retired/revoked), `OpenBadgeAssertion` (OneToOne cert, stores unsigned JSON + signed JWT + fingerprint + revocation + scrub flag). |
| `builder.py` | Unsigned OB 3.0 credential from a cert; all §4.A data edge cases; `did:web` helpers; fingerprint. |
| `signing.py` | `resolve_keypair` (Model C precedence), `sign_credential` (VC-JWT/EdDSA), `verify_jwt` (tamper + revoked-key checks). |
| `did.py` | Platform & per-issuer DID documents (retired keys kept, revoked keys absent). |
| `services.py` | generate / revoke / unrevoke / `scrub_pii` / `enable_for_issuer` — atomic, row-locked. |
| `hooks.py` | Thin lifecycle hooks called from `certificates/views.py` (unlink/relink/email-change), fail-safe. |
| `baking.py` | PNG iTXt bake/extract (`openbadgecredential`). |
| `linkedin.py` | Free "Add to profile" URL. |
| `views.py` + `urls.py` | Public CORS endpoints (DID/assertion/status/issuer/achievement) + authenticated download/enable. |
| `management/commands/` | `ob_init_platform_key`, `generate_open_badges --issuer <id> [--force]`. |
| `tests.py` | 49 functional tests across keys, builder, signing, lifecycle, retroactive, endpoints, baking, interop, crypto-at-rest, authenticated UI. |

Wired: `INSTALLED_APPS += 'openbadges'`; `OB_KEY_ENCRYPTION_SECRET` setting; root URLs for `/.well-known/did.json`, `/issuers/<id>/did.json`, `/ob/`; lifecycle hook calls in `certificates/views.py`.

### Remaining before production deploy
1. Run `manage.py ob_init_platform_key` on the server; set `KERTIF_OB_KEY_SECRET` in the server `.env`.
2. Recipient/issuer template buttons (download badge, "Add to LinkedIn", "Enable Open Badges") + i18n `.po` strings — backend endpoints are done and tested.
3. (Optional, for certification) Data Integrity `eddsa-rdfc-2022` proof + `BitstringStatusList`.
