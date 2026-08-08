# Kertif — Project Context

This file is the permanent source of truth for how Claude should approach every task in this codebase.
Rules here are non-negotiable unless Patrick explicitly overrides them for a specific session.

> **Exhaustive codebase reference:** `claude/codebase_map.md` documents every app (models, every view,
> URLs, templates, flows), the cross-app integration map, the full Open Badges section, recommendations,
> and a known-issues catalog. Read it to understand the code; read this file for the hard rules.

---

## 1. Language Rules

- All code must be written in **English**: variable names, function names, class names, model field names, URL names, template block names, JS identifiers, Python comments.
- User-facing strings are served via Django i18n (`{% trans %}`). English is the source language (msgids). Spanish (MX) translations live in `locale/es_MX/LC_MESSAGES/django.po`.
- Management dashboard (`/management/`) is entirely in **English** — staff-only, internal tool.
- Do NOT mix languages within a single interface layer.
- Default language: `en`. Browser language auto-detected via `LocaleMiddleware`. User preference persisted via `django_language` cookie (`/i18n/setlang/` POST).

---

## 2. Architecture: No forms.py — Ever

`forms.py` files are **strictly forbidden**. Form data is handled exclusively through:
- HTML templates (`<form>` tags + `<input>` fields written directly)
- JavaScript (fetch/AJAX for submission, real-time validation)
- `views.py` reading `request.POST`, `request.FILES`, `request.body` directly
- `models.py` for validation via `clean()`, `save()`, constraints
- `urls.py` / `context_processors.py` / `middleware.py` as needed

---

## 3. Views: Function-Based Only

All views are **function-based views (FBV)**. Never use Class-Based Views.

Common decorators in use:
- `@login_required`, `@require_POST`, `@require_http_methods`, `@csrf_exempt` (webhooks only)
- `@issuer_active_required`, `@issuer_profile_required` (profiles/decorators.py)
- `@staff_required`, `@superuser_required` (management/decorators.py)

Views return `render()`, `redirect()`, `JsonResponse()`, or `FileResponse()`.

---

## 4. Frontend Stack

- **Bootstrap 5** for landing page and management.
- **AdminLTE 4 + jQuery + Select2** for issuer/recipient UI (extends `issuer_base.html` / `recipient_base.html`).
- **Vanilla JS + fetch()** for AJAX on non-AdminLTE pages.
- **No React, Vue, Alpine, or any JS framework** — ever.
- MercadoPago **Card Payment Brick** (JS SDK) for payment UI.
- **jQuery/Select2** available in `{% block extra_js %}` on AdminLTE templates.
- Do NOT add jQuery as a new dependency to landing page or management templates.

---

## 5. Business Logic: Revenue Model — Three Streams

All in MXN via MercadoPago:

| Product | Setting constant | Who pays | Frequency |
|---|---|---|---|
| Issuer Activation Fee | `ACTIVATION_FEE = Decimal('499.00')` | Issuer | One-time |
| Certificate Emission | `CERTIFICATE_EMISSION_FEE = Decimal('35.00')` | Issuer | Per cert (overrideable via IssuerPricing) |
| Digitization — Individual | `DIGITIZATION_INDIVIDUAL_FEE = Decimal('40.00')` | Recipient | Per physical cert |
| Digitization — Bundle (10) | `DIGITIZATION_BUNDLE_FEE = Decimal('350.00')` | Recipient | 10 certs in one transaction |

Prices are **snapshotted** at cart/checkout creation time. Never read live from settings when displaying totals.

---

## 6. User Model & Dual-Profile Pattern — CRITICAL

**Every Kertif user has BOTH profiles, always.**

`profiles/signals.py` registers a `post_save` on `User` that **auto-creates both profiles** (`is_completed=False`, `is_active=False`) the instant a User is created. You cannot create profiles manually in tests — they already exist.

In tests use helper functions that **update** the auto-created profiles:
```python
def _activate_issuer(user):
    issuer = user.issuer_profile
    issuer.is_completed = True
    issuer.is_active = True
    issuer.save()
    return issuer

def _complete_recipient(user):
    r = user.recipient_profile
    r.is_completed = True
    r.save()
    return r
```

Never call `IssuerProfile.objects.create(user=user)` — it will fail with UNIQUE constraint.

**Middleware enforcement:**
- `ProfileCompletionMiddleware` → redirects to `/profiles/complete/` until both profiles `is_completed=True`
- `IssuerActivationMiddleware` → enforces `issuer.is_active=True` for issuer-only paths

---

## 7. Payment Flow Invariants

- `checkout()` **creates the Payment record** in `pending` status — not `process_order()`.
- `process_approved_payment(payment)` is **idempotent** — always guarded: `if payment.status.slug == 'approved': return`.
- `_supersede_duplicate_payments(approved_payment)` is called at the end of `process_approved_payment()` — marks other pending payments for the same certs/activation as `superseded` with `superseded_by=approved_payment`.
- `PaymentCertificateRel` is created at checkout for each cert in the cart — enables the supersede logic.
- Coupon codes stored in `request.session['applied_coupon_code']`.
- `cart_snapshot` JSON on Payment is an **immutable audit record** — never modify after creation.
- `Coupon.times_used` must only be incremented via Django `F()`, atomically.
- MercadoPago webhook endpoint is `@csrf_exempt` — keep it that way.
- **Sandbox testing:** use only MercadoPago test cards (see `kertif_documentation.html` #test-cards). The
  buyer e-mail **must always include `@testuser.com`**. Force outcomes via the cardholder name
  (`APRO`=approved, `CONT`=pending, `OTHE`/`FUND`/`SECU`/`EXPI`/`CALL`/`FORM`=rejected variants).
- **Payment errors:** the Orders API returns the reason in `transactions.payments[].status_detail` (HTTP
  is 201 even on decline — branch on JSON). `payments/mp_errors.py` maps it to a friendly i18n message;
  `process_order` returns `message`+`status_detail`+`debug` and the checkout shows a **banner** (never
  `window.alert()`), staying on the page so the buyer can retry. `Payment.user`/`issuer_profile` are
  `SET_NULL` (tax retention); identity is snapshotted in `Payment.metadata`.

---

## 8. Soft Deletes

- `Course` uses soft delete: `deleted=True` + `deletion_date`. Never hard-delete courses.
- Always filter: `.filter(deleted=False)` in list queries.
- **Bug history:** `issuer_course_delete()` previously used `deleted_date` (wrong) — correct field is `deletion_date`.

---

## 9. Certificate Status Lifecycle & Linking Rules

```
Certificate created by issuer   → status=None, recipient=null, unlinked=False
Payment approved                → status=Active  (via process_approved_payment)
Recipient claims via accept     → recipient=<User>
Unlinked by issuer/recipient    → unlinked_certificate=True  (disappears from both dashboards)
```

**Field names (exact):**
- `unlinked_certificate_reason` (TextField) — NOT `unlink_reason`
- `unlinked_certificate_date` (DateField) — NOT `unlink_date`

**CertificateType canonical slugs** (always use slug, never id):
- `regular-certificate` → Regular Issuer Certificate (issued to recipients)
- `issuer-certificate` → Verified Issuer Certificate (issuer credentials in verification flow)
- `kertif-issued-certificate` → Kertif Issued Certificate
Seed: `python manage.py update_certificate_types` (idempotent)

**Relink flow:**
1. Issuer sees cert in `/certificates/desvinculados/emisor/` → "Solicitar revinculación" → creates `CertificateRelinkRequest(status=pending)` → recipient notified.
2. Recipient in `/certificates/desvinculados/receptor/` → Accept (cert restored, status=accepted) OR Ignore (status=ignored, archived — never deleted).
3. Only one pending request per cert at a time.

---

## 10. Database

- Development: SQLite with WAL mode (configured in settings).
- **WAL mode disabled during tests** (`'test' in sys.argv` → empty OPTIONS to avoid shared in-memory DB incompatibility).
- Production target: PostgreSQL.
- Use `select_related`/`prefetch_related` to avoid N+1.
- Use `select_for_update()` when modifying Certificate/Payment status inside `atomic()`.

---

## 11. URL Naming Conventions

- `snake_case` always.
- Pattern: `{app_prefix}_{action}` e.g. `issuer_course_list`, `management_issuer_detail`.
- Always use `reverse()` / `{% url %}` — never hardcode paths.

---

## 12. Template Conventions

- Templates live in `{app}/templates/{app}/` (Django `APP_DIRS=True`).
- **Issuer-facing**: extend `base/issuer_base.html` (AdminLTE + jQuery + Select2).
- **Recipient-facing**: extend `base/recipient_base.html` (AdminLTE + jQuery + Select2).
- **Management**: extend `management/templates/management/base.html` (custom light theme).
- **Public pages** (no login required, e.g. public certificate detail): standalone Bootstrap HTML.
- Never create standalone Bootstrap pages for authenticated flows.

---

## 13. Auth & Social Login

- django-allauth, email-only (no usernames).
- **Authentication is OAuth-only (Google + LinkedIn via OpenID Connect).** No password-based registration is exposed to end users.
- `CustomSocialAccountAdapter` auto-links social accounts to existing email accounts.
- `LOGIN_REDIRECT_URL = '/profiles/complete/'`.
- `ACCOUNT_USER_DISPLAY = 'profiles.utils.get_user_display_name'` → shows profile name (not username) in messages.
- New allauth API (replaces deprecated settings): `ACCOUNT_LOGIN_METHODS = {'email'}`, `ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']`.
- `ACCOUNT_EMAIL_VERIFICATION = 'none'` — **intentional and permanent**. Email validity is guaranteed by the OAuth provider (Google/LinkedIn). Manual email verification is redundant and adds friction. Do not flag this as a TODO or recommend changing it.
- `SILENCED_SYSTEM_CHECKS = ['ckeditor.W001']` — CKEditor 4 security warning silenced pending migration to CKEditor 5.

---

## 14. Rich Text

- CKEditor (`ckeditor` + `ckeditor_uploader`) for `Blog.Post.content` and `StaticPage.content` only.

---

## 15. Logging

- Logger `payments` → `logger = logging.getLogger('payments')`.
- `logger.info()` for normal flow, `logger.warning()` for unexpected-but-handled, `logger.error(exc_info=True)` for exceptions.

---

## 16. Newsletter — Permanently Removed

`NewsletterSubscriber` and all related functionality removed. Migration: `blog/0002_remove_newslettersubscriber.py`.
**Do not re-add.**

---

## 17. UI Themes

- **Landing page** (`base/templates/base/index.html`): Light Bootstrap. Hero section stays dark. Cards use Bootstrap solid colors (`bg-warning`, `bg-success`, `bg-info`). Blue accent: `#0f2d6e` / `#0a1e4a`.
- **Management**: Light theme (CSS variables in `base.html`). Entirely in English.
- **Issuer/Recipient dashboards**: AdminLTE dark sidebar, light content.
- **Do not revert to dark theme** on landing page or management.

---

## 18. URL Filters Template Tag

`base/templatetags/url_filters.py` — filter `absolute_url`:
```django
{% load url_filters %}
<a href="{{ profile.website|absolute_url }}">...</a>
```
Prepends `https://` to URLs lacking a protocol. Apply to every URLField used as `href`.
**After creating the `base/templatetags/` directory:** dev server requires manual restart (Ctrl+C + relaunch).

---

## 19. Phone Number Fields — Always Split

Every phone input must be two fields:
1. Country `<select>` (with `data-phone-code` attribute)
2. Number `<input type="tel">`

In AdminLTE templates: use `select2-country` CSS class. In standalone pages: plain `<select class="form-select">`.
Auto-fill for authenticated users: query `recipient_profile.phone_number_relations.select_related('phone_number__country').first()`.
Storage as CharField: `f"{country_code} {number}".strip()`.
Reference: `profiles/templates/profiles/profile_completion.html` lines 196–214.

---

## 20. User Display Name (Login Messages)

`ACCOUNT_USER_DISPLAY = 'profiles.utils.get_user_display_name'`
Priority: `issuer_profile.name` (if completed) → `recipient_profile.name last_name` (if completed) → `user.email`.
Never display `user.username` to end users — always use profile names.

---

## 21. Notification System

`notifications/utils.py` — `create_notification(user, type, title, message, cert=None, relink=None)` always in try/except.
Badge count: `unread_notifications_count` injected by both context processors.
Auto-mark as read when the notification list page is opened.

Created automatically for: unlink (both directions), relink request, relink accepted/ignored.

---

## 22. Payment Status Slugs (always reference by slug, not name)

| slug | Display | Color in management |
|---|---|---|
| `pending` | Pendiente / Pending | amber |
| `approved` | Aprobado / Approved | green |
| `rejected` | Rechazado / Rejected | red |
| `superseded` | Reemplazado / Superseded | gray |
| `refunded` | Refunded | — |

`superseded` = payment was pending for items already covered by another approved payment. Set by `_supersede_duplicate_payments()` in `process_approved_payment()`.

---

## 23. Management Commands

| Command | Purpose |
|---|---|
| `python manage.py update_certificate_types` | Seeds/updates CertificateType records (idempotent) |
| `python manage.py backfill_payment_rels` | Creates PaymentCertificateRel from cart_snapshot; supersedes stale pending payments |
| `python manage.py update_certificate_types` | Seeds/updates CertificateType records |

---

## 24. Legal Compliance — Data Treatment & Deletion

### Data categories stored in Kertif and their sensitivity level

| Category | Fields | Sensitivity | Legal basis |
|---|---|---|---|
| Account & profile | email, name, photo, website, linkedin, phone | Normal | Contract (LFPDPPP Art.8 / GDPR Art.6(1)(b)) |
| Certificate recipient data | name, email, phone, gov_id, photo | Normal–Sensitive (gov_id) | Legitimate interest of issuer / contract |
| Verification documents | id_scan, address_proof, full_name | **Very sensitive** (Art.9 GDPR) | Explicit consent |
| Payment records | amounts, status, MP reference IDs | Normal | Contract + legal obligation |
| Digitized certificate files | uploaded PDF/image | Normal | Contract |
| Contact form | name, email, phone, message | Normal | Legitimate interest |

**Government ID (`recipient_government_id`)** — CURP, RFC, INE — is a sensitive datum under LFPDPPP. Requires enhanced protection: encrypted at rest in production, access limited to staff only, never exposed in public views.

**Verification documents** — ID scan and proof of address — are Article 9 GDPR special category equivalent. Must be deleted 12 months after verification decision.

### Data Retention Periods (mandatory — do not delete before these expire)

| Data | Retention | Legal reason |
|---|---|---|
| Payment records | **10 years** | Mexican SAT / CFF Art.30 / LIVA |
| Invoices/receipts | **10 years** | Same |
| Account & profile | Until deletion request + 30 days | Service delivery |
| Certificate shells | **Indefinite** (anonymized on deletion) | Issuer business records |
| Verification documents | Decision date + **12 months** | Internal audit |
| Contact requests | **12 months** | Reasonable commercial follow-up |
| Sessions/cookies | Session end (or 30 days if "remember me") | Technical operation |

### Data Deletion Request Protocol — by Jurisdiction

#### When a user requests deletion:
1. Verify identity: confirm via email to the account's registered address.
2. Determine jurisdiction: ask for country of residence.
3. Apply the stricter rule if jurisdictions overlap.

#### Mexico (LFPDPPP — Derecho de Cancelación)
- **Response deadline: 20 business days** from receipt of valid request.
- Steps:
  1. Block data from further processing (immediately on receipt).
  2. Verify no competing legal obligation (tax records, active legal claim).
  3. Delete or anonymize.
  4. Notify user of completion.
- What to delete: User account, IssuerProfile, RecipientProfile, language rels, phone rels, contact requests, digitized certificate files.
- What to **retain**: Payment records (10 years, SAT obligation). Certificate shells (anonymized — remove name, email, phone, gov_id, photo; keep course, dates, status for issuer records).
- Exception: If user has active legal dispute with Kertif, processing can be blocked but deletion deferred until resolution.

#### European Union (GDPR — Right to Erasure, Art.17)
- **Response deadline: 30 calendar days** (extendable to 90 with notice).
- Right applies when: no longer necessary for original purpose, consent withdrawn, no legitimate interest overrides, data unlawfully processed.
- Right does NOT apply when: legal obligation requires retention (tax records), establishment/exercise/defense of legal claims, public interest.
- Steps: Same as Mexico steps above + provide written confirmation of deletion.
- **Data portability**: If requested alongside or instead of deletion, export user data as JSON/CSV first.

#### United States (FTC/COPPA)
- No statutory deletion deadline for adults. Apply "reasonable time" standard (treat as 30 days).
- **COPPA (under-13)**: Immediate deletion upon discovery, no delay.
- Delete: All personal data not required for tax/legal purposes.

### Practical deletion implementation in Kertif (code reference)

```python
# Deleting a user account — safe procedure
from django.contrib.auth.models import User
from certificates.models import Certificate

# Step 1: Anonymize certificates where user was RECIPIENT
# (keep shell for issuer's records — do not cascade-delete)
Certificate.objects.filter(recipient=user).update(
    recipient=None,
    recipient_name='[ELIMINADO]',
    recipient_last_name='',
    recipient_email='deleted@kertif.com',  # or generate unique placeholder
    recipient_phone_number='',
    recipient_government_id='',
    override_recipient_picture=None,
)

# Step 2: Anonymize certificates where user's email was the target
# (certs never claimed — still in pending state)
Certificate.objects.filter(recipient_email=user.email).update(
    recipient_email='deleted@kertif.com',
    recipient_name='[ELIMINADO]',
    recipient_last_name='',
    recipient_phone_number='',
    recipient_government_id='',
)

# Step 3: For certificates where user was ISSUER — do NOT delete
# Just clear personal info from issuer profile (handled by profile deletion)

# Step 4: Delete verification documents (files on disk too)
from verifications.models import Verification
for v in Verification.objects.filter(user=user):
    v.identification_document.delete(save=False)
    v.address_proof.delete(save=False)
v.delete()

# Step 5: Delete digitized cert files
from digitization.models import DigitizedCertificate
for dc in DigitizedCertificate.objects.filter(user=user):
    dc.file.delete(save=False)
dc.delete()

# Step 6: Delete profiles (cascade deletes language/phone rels)
# Payment records are CASCADE-protected — check before deleting User
# Payments must be RETAINED — null out the user FK or anonymize name in metadata
# (Payment model has user FK CASCADE — this is a design issue to address before production)

# Step 7: Delete the User object last
user.delete()
```

**IMPORTANT — production issue to fix before launch:** `Payment.user` is a CASCADE FK. Deleting the user cascades to payments, which violates the 10-year tax retention requirement. Before production, change `Payment.user` to `on_delete=SET_NULL, null=True` and store anonymized user info in `Payment.metadata`.

### Age Restriction (13+) — Code enforcement points

1. `profiles/templates/profiles/profile_completion.html` — Warning shown before form.
2. `certificates/templates/certificates/issuer_certificate_create_single.html` — Warning before recipient data entry.
3. Privacy policy and Terms — explicitly documented.
4. Footer of landing page — brief mention.

If a user under 13 is discovered: delete account immediately, no reembolso, notify via email to parent/guardian if known.

### Cookie compliance
- Kertif uses **essential cookies only** (session + CSRF token).
- No analytics, no advertising, no third-party tracking cookies.
- Under GDPR: essential cookies do not require prior consent but must be disclosed.
- Cookie banner `base/templates/base/cookie_banner.html` is informational only (not a consent gate).
- If analytics are added in the future, they MUST be behind a consent gate with opt-in.

---

## 25. i18n Architecture

- **Source language**: English. Template text is written in English and wrapped in `{% trans "..." %}`. English is the msgid.
- **Translations**: `locale/es_MX/LC_MESSAGES/django.po` (1,354+ entries). Compiled to `django.mo` via `polib`.
- **No gettext CLI on Windows**: always use `polib` to compile `.po` → `.mo`:
  ```python
  import polib
  po = polib.pofile('locale/es_MX/LC_MESSAGES/django.po', encoding='utf-8')
  po.save_as_mofile('locale/es_MX/LC_MESSAGES/django.mo')
  ```
- **After changing templates**: re-extract missing msgids, translate, recompile `.mo`, restart dev server.
- **Template rule**: `{% extends %}` must be the FIRST tag in every child template. `{% load i18n %}` (or `{% load static i18n %}`) goes on the line IMMEDIATELY AFTER `{% extends %}`.
- **Language switcher**: `base/templates/base/_language_switcher.html` is included in `issuer_base.html` and `recipient_base.html`. The index and management templates have their own inline switchers.
- **Custom display names**: Django's `name_local` for `es-mx` returns "Español de México". All switchers hardcode `English (US)` and `Español (MX)` via `{% if lang.code == 'en' %}...{% elif lang.code == 'es-mx' %}...{% endif %}`.
- **set_language URL name**: `set_language` resolves to `/i18n/setlang/` (not `/i18n/set_language/`). Always use `{% url 'set_language' %}` — never hardcode the path.
- **Required context processor**: `django.template.context_processors.i18n` must be in TEMPLATES. Without it, `{{ LANGUAGE_CODE }}` is empty in templates.
- **Dev server reload**: the dev server does NOT reload `.mo` files automatically via StatReloader. After recompiling `.mo`, restart the server.
- **Diagnostic script**: `test_i18n.py` at project root. Run with `PYTHONUTF8=1 venv/Scripts/python.exe test_i18n.py`.
- **Server-side strings (views) must also be translated.** Every `messages.success/error/info/warning`,
  `page_title` context value, user-facing `raise ValueError`, and user-facing `JsonResponse` value is
  wrapped in `gettext('English source')`. Import it as **`from django.utils.translation import gettext`
  — NOT aliased to `_`**, because views use `_` as a throwaway in `obj, _ = ...get_or_create(...)` and
  the alias would collide. For interpolation use `gettext('...%(x)s...') % {'x': val}` (never f-strings).
- **Under `manage.py test` the active language is `en`** (LANGUAGE_CODE), so messages/titles render in
  English. Tests must assert English msgids, not Spanish.
- The allauth login message lives in `profiles/templates/account/messages/logged_in.txt` and uses
  `{% blocktrans %}Welcome, {{ name }}!{% endblocktrans %}`.

---

## 26. Open Badges 3.0 (IMPLEMENTED in local — not yet deployed)

- Full design, **exhaustive edge cases (OB-E01…OB-E63)**, the **validation against the live standard
  (§11)**, and the **implementation map (§12)** live in **`claude/open_badges_spec.md`**. Read it before
  touching anything Open Badges related.
- Built in the isolated `openbadges` app. **49 functional tests; full suite 322 green. Zero new deps**
  (`cryptography`/`PyJWT`/`Pillow` already present).
- Key decisions (validated 2026-06-15): proof format **VC-JWT (EdDSA/Ed25519)** first, behind a signer
  abstraction (Data Integrity `eddsa-rdfc-2022`, required for 1EdTech _certification_, is a future
  milestone needing `pyld`); **`did:web`** issuer identity; **Model C default** — each issuer has a
  unique custodial key at `did:web:kertif.com:issuers:{id}`, platform master key as fallback.
- Retroactive: `manage.py generate_open_badges --issuer <id> [--force]` and the issuer enable endpoint;
  badge `validFrom` = the certificate's **original** issue date. Only `regular-certificate` gets a badge.
- Lifecycle hooks live in `certificates/views.py`: unlink → **revoke**; relink → **un-revoke**; email
  change → **regenerate**; GDPR/LFPDPPP cancellation → `services.scrub_pii()` (revoke + strip PII).
- One-time setup: `manage.py ob_init_platform_key`; private keys encrypted at rest via
  `KERTIF_OB_KEY_SECRET` (Fernet), marked `plain:` when no secret is set (dev/tests).
- **Do NOT** expose `OpenBadgeKeypair.private_key_stored` in any view/admin/log (admin excludes it).
- **Before prod:** run `ob_init_platform_key` on the server + set `KERTIF_OB_KEY_SECRET`; add the
  recipient/issuer template buttons (+ i18n) — backend endpoints are done and tested.
- **`claude/testing_audit.md`** holds the app-by-app edge-case catalog (CERT-Exx, PROF-Exx, …), the
  list of real input bugs being fixed, and the functional-test plan for every existing app.

---

## 27. What NOT to Do

- Do not add `forms.py` to any app.
- Do not use Class-Based Views.
- Do not hard-code prices — always read from settings constants.
- Do not hard-code PaymentStatus/CertificateType IDs — always use slug lookups.
- Do not add `print()` — use the logging framework.
- Do not modify `cart_snapshot` on an existing Payment after creation.
- Do not increment `Coupon.times_used` without `F()`.
- Do not hard-delete Courses — soft-delete only.
- Do not re-add newsletter functionality.
- Do not use dark theme on landing page or management.
- Do not use `user.username` in user-facing UI — use profile names.
- Do not call `IssuerProfile.objects.create(user=user)` in tests — profiles auto-exist via signal.
- Do not create standalone Bootstrap pages for authenticated flows.
- Do not use `unlink_reason` or `unlink_date` on Certificate — correct fields are `unlinked_certificate_reason` and `unlinked_certificate_date`.
- Do not mention "validez oficial SEP" as a Kertif feature — it depends on the issuer's credentials.
- Do not recommend changing `ACCOUNT_EMAIL_VERIFICATION` to `'mandatory'` — it is `'none'` by design (OAuth-only auth; email validity guaranteed by provider).
- Do not add `{% load i18n %}` before `{% extends %}` in child templates — `{% extends %}` must be first.
- Do not hardcode `/i18n/set_language/` — the actual path is `/i18n/setlang/`; use `{% url 'set_language' %}`.
- Do not use `lang.name_local` for display in language switchers — it produces "Español de México". Use the custom `{% if lang.code == 'en' %}...{% endif %}` pattern.
- Do not hardcode Spanish in view-layer strings (`messages.*`, `page_title`, user-facing `ValueError`/`JsonResponse`). Wrap them in `gettext('English')` and add the Spanish to the `.po`.
- Do not alias `gettext` as `_` in views — it collides with the throwaway `_` from `get_or_create`. Import `gettext` plainly.
- Do not put translatable text inside f-strings — gettext can't extract them. Use `gettext('...%(x)s...') % {...}`.
- Every authenticated page and the auth pages (`account/base_auth.html`) must show the language switcher; `LanguageSwitcherCrawlerTest` (base/tests.py) enforces this. `/profiles/complete/` must also offer sign-out.
- Do not expose `OpenBadgeKeypair.private_key_stored` in any view, admin field, log line, or API — it is the signing private key. The admin already excludes it; keep it that way.
