# Kertif — Codebase Map & Reference

> **Audience:** LLM agents and developers. This is the exhaustive, machine-readable map of the
> entire Kertif codebase: every app, model, view, URL, template, flow, and how it all integrates.
> Last deep-dive: **2026-06-18**. Conventions live in [`project_context.md`](project_context.md);
> Open Badges design + edge cases in [`open_badges_spec.md`](open_badges_spec.md).

## 0. How to use this document
- Each app has: **Models** (DB tables), **Views** (every function), **URLs**, **Templates**, plus
  signals/middleware/decorators/context-processors/commands/admin, **Flows**, and **Integration points**.
- §14 is the **cross-app integration map**. §15 is the **Open Badges** deep section.
- §16 is **Recommendations** (fixes for what's missing/broken, cleanup for what's excess, and a
  marketability roadmap). §17 is the **known-issues catalog** (verified bugs found during the dive).
- Stack: **Django 5.2.7**, Python, SQLite (dev, WAL) → PostgreSQL (prod target), AdminLTE4 +
  Bootstrap 5, MercadoPago (Orders API), django-allauth (OAuth-only: Google + LinkedIn).
  **FBV only, no `forms.py`, English code / Spanish-MX UI via i18n.**

---

## 1. System architecture (high level)

```
                          ┌─────────────────────────────────────────────┐
        Public (anon) ───▶│ base (landing, contact) · blog · static_pages│
                          │ public certificate page · public profiles    │
                          │ Open Badges did:web + assertion endpoints     │
                          └─────────────────────────────────────────────┘
                                          │
   OAuth (Google/LinkedIn) ──▶ allauth ──▶ profiles (dual profile, middleware gates)
                                          │
        ┌─────────────────────────────────┼──────────────────────────────────┐
        ▼                                 ▼                                    ▼
  ISSUER console (AdminLTE)        RECIPIENT console (AdminLTE)          STAFF console
  courses · certificates           certificates (claim/relink)          management/ (English,
  cart · payments · verifications  digitization · notifications         staff/superuser only)
        │                                 │                                    │
        └─────────────► certificates ◄────┴──── openbadges (badges) ───────────┘
                              │
                     payments (MercadoPago) ── activates issuer / certificates
```

**Request gating order (middleware):** `LocaleMiddleware` → auth → `ProfileCompletionMiddleware`
(forces `/profiles/complete/` until both profiles complete) → `IssuerActivationMiddleware`
(blocks issuer-only paths until `IssuerProfile.is_active`) → `EmptyCartCheckoutMiddleware`
(blocks `/payments/checkout/` with an empty cart).

**Global template context** (context processors): `profiles.issuer_context` & `recipient_context`
(issuer/recipient objects + `unread_notifications_count`), `cart.cart_processor` (`cart_items_count`),
`base.mercadopago_settings` (`MERCADOPAGO_PUBLIC_KEY`/`_ENABLED`), `management.management_context`
(`pending_verifications_count`, `unread_contact_requests_count`).

**Apps (13):** base, profiles, courses, certificates, cart, payments, verifications, digitization,
notifications, blog, static_pages, management, **openbadges**.

---

## 2. App: base
**Purpose:** Public landing page, contact form, role base layouts (issuer/recipient AdminLTE shells),
and the shared reference models (Language, Country, PhoneNumber) + ContactRequest.

### Models
| Model | Key fields | Notes |
|---|---|---|
| **Language** | name, english_name, name_iso_639_1 (unique) | ordering by name |
| **Country** | name, english_name, code (unique, ISO-3166-1 a2), phone_code | `get_phone_code_display()` ensures `+` prefix |
| **PhoneNumber** | country (FK→Country PROTECT, `phone_numbers`), phone_number | `get_formatted_number()`, `get_country_code()` |
| **ContactRequest** | name, company, email, phone, request_type(choices: custom_pricing/general/digitization/other), message, is_read, read_at, created_at | `mark_as_read()`; managed by `management` app |

### Views
| function | decorators | methods | URL name | purpose | response | key logic |
|---|---|---|---|---|---|---|
| `_get_landing_coupons(limit=3)` | helper | — | — | valid public coupons for landing | list | lazy import `payments.Coupon`; fail-safe `[]` |
| `index` | — | GET | `home` | landing page | `base/index.html` | loads coupons + countries; prefills phone for logged-in recipient |
| `contact_request_create` | `@require_POST` | POST | `contact_request_create` | save contact form | JsonResponse | validates name/email/message; builds phone; creates ContactRequest |
| `issuer_base` | — | GET | `issuer_base` | bare issuer layout | `base/issuer_base.html` | — |
| `recipient_base` | — | GET | `recipient_base` | bare recipient layout | `base/recipient_base.html` | — |
| `issuer_dashboard` | `@login_required @issuer_active_required` | GET | `issuer_dashboard` | issuer KPI cards + Open Badges enable card | `base/issuer_dashboard.html` | counts certs/courses/recipients/unlinked per issuer |

### URLs
`'' → home` · `issuer_base/` · `recipient_base/` · `issuer_dashboard/` · `contacto/ → contact_request_create`

### Templates
`index.html` (standalone landing — hero, **client-side certificate preview w/ Open Badge seal+logo & "industry standard" line**, stats, features, pricing, contact form), `base.html`/`public_base.html`/`certificate_base.html` (public shells), `issuer_base.html`/`recipient_base.html` (AdminLTE consoles), `issuer_dashboard.html` (extends issuer_base; Open Badges enable card), `_language_switcher.html`, `cookie_banner.html`.

### Extras
- **Context processor** `mercadopago_settings`. **Templatetag** `url_filters.absolute_url` (prefix `https://`). **Admin**: Language, Country, PhoneNumber. No middleware/commands here.

### Integration
Exports **Country/Language/PhoneNumber** to profiles, courses, certificates, digitization. ContactRequest read by management. Landing references many cross-app URL names incl. `ob_issuer_enable`.

---

## 3. App: profiles
**Purpose:** Dual identity (issuer + recipient) per `User`, completion, OAuth linking, activation/deactivation, and the **middleware/decorators/context-processors that gate the whole app**.

### Models
| Model | Key fields | Notes |
|---|---|---|
| **IssuerProfile** | user (O2O→User CASCADE, `issuer_profile`), name, profile_picture, website, email(unique), linkedin_link, is_completed, **is_active**, has_been_deactivated, deactivation_date/reason | gates issuer features |
| **RecipientProfile** | user (O2O), name, last_name, profile_picture, website, email(unique), linkedin_link, is_completed, deactivation fields | no `is_active` (always usable) |
| **ProfileLanguageRel** | issuer_profile?/recipient_profile? (XOR CheckConstraint), language(FK→Language) | `clean()` enforces XOR |
| **ProfilePhoneNumberRel** | issuer_profile?/recipient_profile? (XOR), phone_number(FK→PhoneNumber) | XOR constraint |

### Views
| function | decorators | methods | URL name | purpose |
|---|---|---|---|---|
| `base64_to_file` | helper | — | — | decode cropped image → ContentFile |
| `profile_completion` | `@login_required` | GET/POST | `profile_completion` | complete BOTH profiles; `same_data=yes` mirrors issuer→recipient; routes to cert-relation or dashboard |
| `public_issuer_profile` | public | GET | `public_issuer_profile` | public issuer page (courses, certs) |
| `public_recipient_profile` | public | GET | `public_recipient_profile` | public recipient page |
| `issuer_profile` | `@login_required @issuer_profile_required` | GET/POST | `issuer_profile` | edit issuer profile + verification context |
| `recipient_profile` | `@login_required` | GET/POST | `recipient_profile` | edit recipient profile |
| `instant_logout` | `@require_POST @login_required` | POST | `instant_logout` | logout w/o confirmation |
| `deactivate_account` | `@login_required @require_POST` | POST(JSON) | `deactivate_account` | soft-deactivate both profiles, keep name/email for certs |
| `account_settings` | `@login_required` | GET | `account_settings` | settings/deactivation page |

### URLs
`complete/` · `issuer/<id>/` · `recipient/<id>/` · `issuer/edit/` · `recipient/edit/` · `settings/` · `deactivate/` · `logout/`

### Templates
`profile_completion.html`, `issuer_profile.html`, `recipient_profile.html`, `public_issuer_profile.html`, `public_recipient_profile.html`, `account_settings.html`, plus allauth `account/*` and `socialaccount/*` (login, signup, logout, social_account_exists, base_auth, messages/logged_in.txt).

### Signals / Middleware / Adapters / Decorators / Context processors / Utils
- **Signals** (`apps.ready`): `create_user_profiles` (post_save User created → auto-creates BOTH profiles, `is_completed=False`); `populate_profile_from_social` (allauth `user_signed_up` → pulls linkedin/picture from provider extra_data); `sync_user_email_to_profiles` (keeps profile emails synced).
- **Middleware**: `ProfileCompletionMiddleware` (redirect to completion until both done; exempts admin/static/media/auth URLs; skips staff/superuser); `IssuerActivationMiddleware` (requires `is_active` for issuer prefixes).
- **Adapters**: `CustomAccountAdapter` (redirects → `/profiles/complete/`); `CustomSocialAccountAdapter` (`pre_social_login` auto-links by email; `populate_user`/`save_user` set username `User{id}`; auto-signup, no confirm). ⚠️ contains `print()` debug.
- **Decorators**: `@issuer_active_required` (anon→login, no profile→completion, inactive→issuer_profile); `@issuer_profile_required` (existence only).
- **Context processors**: `issuer_context`, `recipient_context` (both add `unread_notifications_count`).
- **Utils**: `get_user_display_name` (issuer name > recipient name > email > username) → `ACCOUNT_USER_DISPLAY`.

### Integration
Inbound FK: `openbadges.OpenBadgeKeypair.owner → IssuerProfile` (`ob_keypairs`); `verifications.Verification.issuer_profile`; `payments.IssuerPricing` (O2O); `payments.Coupon.allowed_profiles` (M2M); courses & certificates FKs. Middleware/decorators/context-processors gate nearly every authenticated route.

---

## 4. App: courses
**Purpose:** Issuers register/edit/list/soft-delete courses that certificates reference, with optional official-validity metadata.

### Models
| Model | Key fields | Notes |
|---|---|---|
| **DurationUnit** | unit, unit_abbreviation, unit_plural_abbreviation, language(FK SET_NULL), seconds_in_unit | |
| **CourseType** | name, language(FK SET_NULL), description | |
| **OfficialValidityInstitution** | name, display_name, jurisdiction, image | |
| **Course** | user(FK→User CASCADE), issuer_profile(FK CASCADE), name, description*, duration, duration_units(FK SET_NULL), course_type(FK SET_NULL), image, official_validity(+number/override name/image), **deleted**, **deletion_date** | *`description` collected by form but NOT saved by views. Soft-delete: filter `deleted=False` |
| **CourseOfficialValidityInstitutionRel** | course, official_validity_institution | unique_together |
| **CourseLanguageRel** | course, language | unique_together |

### Views (all `@login_required @issuer_active_required`)
`issuer_course_list` (search/filter/sort/paginate, annotates non-unlinked `certificates_count`), `issuer_course_create` (atomic create + lang/institution rels), `issuer_course_detail` (ownership check + its certs), `issuer_course_edit` (atomic update; **deletes & recreates** all rels), `issuer_course_delete` (**soft-delete only**: `deleted=True`+`deletion_date`; GET→error).

### URLs
`issuer_list/` · `issuer_create/` · `course/<id>/` · `course/edit/<id>/` · `issuer/courses/<id>/delete/`

### Templates
`issuer_course_list.html`, `issuer_course_create.html`, `issuer_course_edit.html`, `issuer_course_detail.html`, `_issuer_course_table.html` (⚠️ orphan partial, Spanish text, unused).

### Integration
`certificates.Certificate.course` (FK SET_NULL) + `course_name` snapshot (auto-filled in `Certificate.save()`). Admin allows hard-delete (soft-delete only enforced in views). Owner scoping via `request.user`.

---

## 5. App: certificates
**Purpose:** Issuance (single/bulk), claiming, link/unlink/relink, public verification, and Open Badges lifecycle hooks for digital certificates.

### Models
| Model | Key fields | Notes |
|---|---|---|
| **CertificateType** | name, slug(unique), is_active | canonical slugs: `regular-certificate`, `issuer-certificate`, `kertif-issued-certificate` |
| **CertificateStatus** | name(unique) | values: `Active`, `Pending Payment` |
| **Certificate** | certificate_type(FK PROTECT), status(FK SET_NULL), issuer_certificate_image, creation_date, issue_date, expiration_date, renewal_*, description, individual_certificate_notes, **unlinked_certificate**(+reason/date/unlink_user/unlink_issuer/unlink_recipient), recipient(FK→User SET_NULL), recipient_name/last_name/phone_country/phone_number/email(**required**)/government_id, override_recipient_picture, course(FK SET_NULL), **course_name**(required snapshot), diploma_file | reverse rels: `open_badge`(O2O from openbadges), `issuer_relationships`, `renewals`, `relink_requests`. `is_regular_certificate()` etc.; `save()` snapshots course_name |
| **CertificateIssuerRel** | certificate, issuer(FK→User) | db_table `certificate_issuer_rel`, unique_together |
| **CertificateRelinkRequest** | certificate, initiated_by, status(pending/accepted/ignored), message, resolved_at/by | ignored kept for audit |
| **CertificateRenewal** | certificate, renewal_count, renewal_date, renewal_expiration_date | unique_together(cert,count) |

### Views (legend: LR=login_required, IAR=issuer_active_required, POST=require_POST)
| function | decorators | URL name | purpose & key logic |
|---|---|---|---|
| `recipient_certificate_list` | LR | recipient_certificate_list | Active linked certs + email-matched unclaimed; `select_related('open_badge')` |
| `certificate_base` | — | certificate_base | demo/share example |
| `issuer_certificate_list` | LR,IAR | issuer_certificate_list | issuer's non-unlinked certs; `select_related('open_badge')` |
| `unlink_certificate` | LR | unlink_certificate | unlink (issuer/recipient), reason required; **OB hook on_certificate_unlinked (E19)**; notifies |
| `recipient_accept_certificate` | LR,POST | recipient_accept_certificate | claim by email match (Active, recipient null) |
| `issuer_update_recipient_email` | LR,IAR,POST | issuer_update_recipient_email | correct email pre-claim; **OB hook on_recipient_email_changed (E21)** |
| `issuer_unlinked_list` / `recipient_unlinked_list` | LR(,IAR) | … | unlinked history + relink requests |
| `issuer_request_relink` | LR,IAR,POST | issuer_request_relink | one pending request per cert; notifies recipient |
| `recipient_accept_relink` | LR,POST | recipient_accept_relink | clears unlink fields, recipient=user; **OB hook on_certificate_relinked (E20)** |
| `recipient_ignore_relink` | LR,POST | recipient_ignore_relink | status=ignored (archived) |
| `issuer_certificate_create` | LR,IAR | issuer_certificate_create | course + mode selector |
| `issuer_certificate_create_single` (+_from_course) | LR,IAR | … | validates recipient data; diploma ≤4MB; atomic Certificate(regular,Pending Payment)+IssuerRel+Cart+CartItem(`certificate_emission`) |
| `check_recipient_email` | LR | check_recipient_email | AJAX recipient lookup |
| `issuer_related_recipients` | LR,IAR | issuer_related_recipients | group certs by recipient email |
| `recipient_certificate_relation` | LR | recipient_certificate_relation | bulk-claim email-matched certs |
| `issuer_certificate_detail` | LR,IAR | issuer_certificate_detail | detail + `open_badge` (seal) |
| `recipient_certificate_detail` | LR | recipient_certificate_detail | detail + LinkedIn add-to-profile URL + `open_badge` (seal + download card) |
| `public_certificate_detail` | — | public_certificate_detail | public verification page + `open_badge` (seal) + validity institutions |
| `download_diploma` | LR | download_diploma | FileResponse (issuer rel or recipient) |
| `parse_date_flexible` / `issuer_certificate_create_bulk` (+_from_course) / `process_bulk_certificates` / `download_bulk_template` | LR,IAR | … | bulk via pandas/xlsxwriter; session-staged review→confirm; per-row image/diploma |

### URLs
26 routes (issuer_list, recipient_list, create single/bulk [+from_course], bulk/template, check_recipient_email, unlink, related_recipients, relation, accept, update_email, desvinculados/{emisor,receptor}, relink/{request,accept,ignore}, detail/{issuer,recipient,public}, diploma/download).

### Templates
issuer/recipient list + create(single/bulk) + detail, public_certificate_detail (standalone), related_recipients, relation, unlinked lists, share_base_example, **`_open_badge_mini.html`** (list-row mini logo), **`_open_badge_seal.html`** (detail/public seal+logo).

### Extras
**Command** `update_certificate_types` (seeds 3 canonical types). **Admin** rich (inlines for issuer rels + renewals). No signals; `issuer_active_required` from profiles.

### Integration
courses (Course/course_name/official_validity), profiles (issuer/recipient, decorators), cart/payments (`certificate_emission` item → Active on approval), notifications (`create_notification`), **openbadges** (3 lifecycle hooks + `open_badge` reverse rel + seal partials), base (Country/PhoneNumber). All hooks/notifications wrapped in try/except (never block core flow).

---

## 6. App: cart
**Purpose:** Per-user cart for issuer activation fee + certificate-emission items, feeding checkout.

### Models
**CartItemType** (slugs `activation_fee`, `certificate_emission`); **Cart** (O2O User, `get_total/get_items_count/has_activation_fee/get_certificates_count/clear`); **CartItem** (cart, item_type(PROTECT), is_activation_fee, is_deletable, activation_price, certificate(FK), certificate_price, quantity; `get_subtotal/can_delete`).

### Views (all `@login_required`)
`cart_view` (`cart`), `add_to_cart`/`add_to_cart_with_id` (dedupe activation & per-cert; price from `IssuerPricing` or settings), `remove_from_cart` (blocks non-deletable), `clear_cart` (POST; deletes deletable only), `cart_count` (JSON).

### URLs
`'' → cart` · `add/<type>/` · `add/<type>/<id>/` · `remove/<id>/` · `clear/` · `api/count/`

### Extras
**Middleware** `EmptyCartCheckoutMiddleware` (blocks checkout w/ empty cart). **Context processor** `cart_processor` (`cart_items_count`). Template `cart/cart.html`.

### Integration
FK to `certificates.Certificate`; `profiles.IssuerProfile`; pricing constants in settings; feeds `payments.checkout`.

---

## 7. App: payments
**Purpose:** Checkout, MercadoPago Orders API charges/refunds, coupons, three-stream pricing, **idempotent** activation of issuers/certificates.

### Models
| Model | Key fields | Notes |
|---|---|---|
| **PaymentStatus** | name, slug | slugs: pending/approved/rejected/refunded/superseded/cancelled |
| **PaymentMethod** | name, slug, is_active | `mercadopago` |
| **Coupon** | code(unique, uppercased), discount_type(fixed/percentage), discount_value, valid_from/until, max_uses, times_used(F()-only), allowed_profiles(M2M→IssuerProfile), is_public, is_active, message_* | `is_valid()`, `calculate_discount()`, `uses_remaining()` |
| **Payment** | user(FK CASCADE ⚠️), issuer_profile(FK), **cart_snapshot**(JSON, immutable), subtotal/tax(=0)/total, status(PROTECT), payment_method(PROTECT), order_id(unique)/payment_id/merchant_order_id, idempotency_key(unique), paid_date, includes_activation_fee, certificates_count, **metadata**, coupon(FK SET_NULL)+coupon_code, discount_amount, **superseded_by**(self FK) | indexes on order_id/idempotency/(status,created) |
| **IssuerPricing** | issuer_profile(O2O), certificate_price(null→default) | `get_certificate_price()` |
| **PaymentCertificateRel** | payment, certificate, amount | unique_together; enables supersede |
| **Transaction** | payment, transaction_type, amount, status, external_id, raw_response(JSON) | charge/refund/chargeback audit |

### Views
`checkout` (creates pending Payment + cart_snapshot + PaymentCertificateRel; free if total=0), `apply_coupon`/`remove_coupon` (session `applied_coupon_code`), `process_free_order`, `process_order` (`@csrf_exempt`; MP create_order; → `process_approved_payment`), **`process_approved_payment`** (helper, idempotent: approve+paid_date, activate issuer if `includes_activation_fee`, set certs Active via select_for_update, increment coupon via F(), `_supersede_duplicate_payments`, clear cart), `_supersede_duplicate_payments`, `payment_success/failure/pending`, **`payment_webhook`** (`@csrf_exempt` IPN), `payment_history`, `payment_detail`.

### URLs
`checkout/` · `process_order/` · `process_free/` · `coupon/apply/` · `coupon/remove/` · `success|failure|pending/<id>/` · `webhook/` · `history/` · `detail/<id>/`

### Templates
checkout (Card Payment Brick + coupon UI), payment_{success,failure,pending,history,detail}, admin refund form. ⚠️ dead: `mp_test.html`, `test_payment.html`.

### Extras
**Commands**: `backfill_payment_rels` (build rels from cart_snapshot + supersede), `check_pending_payments --hours N` (cron MP poll). **Admin**: rich Payment admin w/ refund action; `MercadoPagoService` (`payments/services.py`) is the single MP boundary. **`payments/mp_errors.py`**: maps Orders-API `status_detail` → friendly i18n message (`friendly_message`), extracts payment-level result (`extract_payment_result`), and classifies outcome (`classify`: approved/rejected/pending). `process_order` returns the message + a `debug` object; the checkout shows it as a banner (no `window.alert`) and logs `console.*`.

### Integration
`PaymentCertificateRel` → flips certs Active; activation fee → `IssuerProfile.is_active`; settings pricing constants; coupons shared with blog (public listing).

---

## 8. App: verifications
**Purpose:** Issuer identity/credential verification — submit ID + proof of address (+ optional credential certs), triggers review and auto-adds activation fee to cart.

### Models
**VerificationStatus** (slugs pending/no-verification/approved/rejected via get_or_create); **Verification** (user, issuer_profile, full_name, **identification_document** & **address_proof** [SENSITIVE FileFields], privacy_policy_accepted(+date), status(SET_NULL), **is_verified**(staff-set), wants_verification, creation_date, verification_date); **VerificationCertificateRel** (verification, certificate; unique_together).

### Views
`issuer_verification` (`@login_required`, GET/POST): one submission per issuer; if `wants_verification=yes` validates docs + privacy, creates `issuer-certificate`-type Certificates + rels, status Pendiente; always adds non-deletable `activation_fee` CartItem → redirect cart.

### URL / Template
`issuer/ → issuer_verification`; `issuer_verification.html`.

### Integration
profiles (`IssuerProfile`); payments (activation fee, paid → `is_active`); certificates (`issuer-certificate` type). Staff approve/reject via **management** (not Django admin alone). ⚠️ **12-month doc retention is policy-only — no cleanup job exists.**

---

## 9. App: digitization
**Purpose:** Recipient-facing paid product — upload physical certs (individual or bundle of 10), pay digitization fee, publish as digital records.

### Models
**DigitizationOrderType** (slugs `individual` $40/max1, `bundle` $350/max10; seeded by migration 0002); **DigitizationPayment** (user, recipient_profile, order_type(PROTECT), cart_snapshot, total, status/payment_method(PROTECT, reuse payments app), order_id/payment_id/idempotency_key, paid_at; `generate_idempotency_key`); **DigitizedCertificate** (user, recipient_profile, payment(SET_NULL), title, issuer_name, dates, description, **file**, contact_email/phone, is_published, review_status(pending_review/reviewed/needs_resubmission), staff_notes, published_at; `publish()`).

### Views (recipient-facing, mostly `@login_required`)
`digitization_upload`(+_type) → `digitization_checkout` → `digitization_process_order`(`@csrf_exempt`) → `_process_approved_digitization`(idempotent publish) ; `digitization_webhook`(`@csrf_exempt`); `digitization_success/failure/pending`; `digitization_list`; `digitization_detail`; `digitization_public_detail` (public).

### URLs / Templates
`upload/`(+`<slug>/`), `checkout/`, `process/`, `webhook/`, `success|failure|pending/<id>/`, `mis-certificados/`, `certificado/<id>/`, `publico/<id>/`. Templates extend recipient_base except `public_detail.html` (standalone).

### Integration
profiles (RecipientProfile); payments (PaymentStatus/Method + MercadoPagoService); reviewed in **management**. Separate from `certificates` app (not a verification of authenticity — purely digitization).

---

## 10. App: notifications
**Purpose:** In-app notifications for certificate lifecycle events.

### Model
**Notification** (user, notification_type[6 choices: cert_unlinked_by_issuer/by_recipient, cert_relink_requested/accepted/ignored, cert_accepted], title, message, related_certificate(SET_NULL), related_relink_request(SET_NULL), is_read, read_at; index on (user,is_read,created_at); `mark_as_read()`).

### Views
`issuer_notification_list` (`@login_required @issuer_active_required`), `recipient_notification_list` (`@login_required`) — both auto-mark-all-read on open; `notification_mark_read` (⚠️ defined but unused by templates), `notification_mark_all_read`.

### URLs / Templates / Extras
`emisor/`, `receptor/`, `<id>/read/`, `mark-all-read/`. Templates extend issuer/recipient base. **Utils** `create_notification(...)` (try/except-wrapped). Badge count via `profiles.context_processors`.

### Integration
FK certificates.Certificate + CertificateRelinkRequest; called from certificates views.

---

## 11. App: blog
**Purpose:** Public content blog (categories, tags, moderated comments) + public coupons widget/page. **Newsletter permanently removed** (migration 0002).

### Models
**PostCategory** (name, slug auto, icon, order, is_active; `get_post_count`), **PostTag** (name, slug, color; `get_post_count`), **Post** (title, slug, excerpt, **content=CKEditor RichTextField**, featured_image, **author=CharField** ⚠️, category(SET_NULL), tags(M2M), status(draft/published/archived), is_featured, allow_comments, meta_*, views_count, reading_time(auto via `readtime`), published_date; `get_absolute_url/increment_views/get_approved_comments/get_related_posts`), **PostComment** (post, name, email, website, content, parent(self), is_approved[moderation], ip_address; `get_replies`).

### Views (public)
`blog_home` (search + featured + sidebar + active_coupons), `blog_post_detail` (increment views + comment POST `is_approved=False`), `blog_category`, `blog_tag`, `active_coupons` (`blog_active_coupons`). Helper `_get_active_public_coupons`.

### URLs / Templates / Admin
`'' `, `post/<slug>/`, `category/<slug>/`, `tag/<slug>/`, `coupons/`. Templates extend base/base.html (+active_coupons extends public_base). Admin: rich Post/Comment moderation; `save_model` sets `author=request.user` ⚠️ (CharField mismatch).

### Integration
`payments.Coupon` (lazy import); `checkout` URL; libs ckeditor + readtime.

---

## 12. App: static_pages
**Purpose:** Rich-text legal/info pages (privacy, terms, [faq, policy]) as `StaticPage` records.

### Model / Views / URLs
**StaticPage** (slug unique, title, **content=CKEditor RichTextField**). Views `faq_view/privacy_view/terms_view/policy_view` (lookup by fixed slug). URLs under `pages/`: `faq/`, `privacy/`, `terms/`, `policy/`.

### Extras
Command **`create_static_pages`** seeds **only `privacy` + `terms`** (multi-jurisdiction compliant). ⚠️ `faq`/`policy` have no seed data (404 until created); `page.html` is a dead template referencing a nonexistent `static_pages:` namespace.

---

## 13. App: management
**Purpose:** Staff-only internal console (English UI) for platform oversight. **No models** — pure read/write consumer of every other app. Names prefixed `management_*` (no namespace).

### Views (all `@staff_required`, settings/permissions `@superuser_required`)
dashboard (KPIs + 6-month charts), issuer_list/detail/toggle_active, recipient_list/detail, certificate_list/detail/**activate** (manual status change), payment_list/detail, verification_list/detail/**approve/reject**, **blog_overview** (⚠️ NameError — see §17), coupon_list/detail/create/edit/toggle, user_list_for_permissions + user_permissions (superuser; `SECTION_PERMS` quick-grants), platform_settings (read-only) + save_settings (stub), **env_editor + save_env** (superuser; backs up `.env.backup`), contact_request_list/detail/mark_read, issuer_pricing_list/edit, digitization_cert_list/detail.

### Extras
**Decorators** `@staff_required`, `@superuser_required` (role checks only — `SECTION_PERMS` not enforced by them). **Context processor** `management_context` (sidebar badges). Templates all extend `management/base.html` (own light theme). No admin.py.

### Integration
Imports & mutates profiles, certificates, courses, payments (revenue), verifications (approve/reject), blog, base.ContactRequest, digitization, auth (User/Permission/ContentType).

---

## 14. Cross-app integration map

**Certificate issuance → revenue → activation:**
`courses` → `certificates.create_*` (Pending Payment + IssuerRel + Cart/CartItem `certificate_emission`) → `cart` → `payments.checkout` (Payment pending + cart_snapshot + PaymentCertificateRel) → MercadoPago → `process_approved_payment` (cert→Active, issuer activated if activation fee, coupon F()++, supersede dups, clear cart).

**Issuer onboarding:** OAuth (allauth → `CustomSocialAccountAdapter` links by email) → signal creates both profiles → `ProfileCompletionMiddleware` → `profile_completion` → `verifications.issuer_verification` (docs + activation fee to cart) → pay → `IssuerProfile.is_active=True` → `IssuerActivationMiddleware` unlocks issuer console.

**Recipient claim:** cert issued to email → appears as pending on `recipient_certificate_list` → `recipient_accept_certificate`/`recipient_certificate_relation` sets `recipient=user`.

**Lifecycle → Open Badges:** unlink → `on_certificate_unlinked` (revoke E19); relink accept → `on_certificate_relinked` (un-revoke E20); email change → `on_recipient_email_changed` (regenerate E21); GDPR deletion → `services.scrub_pii` (revoke + strip PII E22).

**Notifications:** certificate events → `create_notification` (try/except) → badge via profiles context processor.

**Management:** staff override layer over all of the above (activate certs, approve verifications, refund payments, manage coupons/pricing, review digitizations, edit `.env`).

**Shared models radiating out:** `base.{Country,Language,PhoneNumber}`; `profiles.{IssuerProfile,RecipientProfile}`; `certificates.Certificate`; `payments.{PaymentStatus,PaymentMethod}` (reused by digitization).

---

## 15. App: openbadges (Open Badges 3.0) — FULL SECTION

**Purpose:** Export every eligible certificate as a signed **Open Badges 3.0** Verifiable Credential
(W3C VC 2.0 profile) so it interoperates with LinkedIn/Credly/Canvas. **$0** (Ed25519 via already-installed
`cryptography`/`PyJWT`; PNG baking via `Pillow`). Isolated app, mirrors digitization/notifications.
Design + 63 edge cases + standard validation in [`open_badges_spec.md`](open_badges_spec.md).

### Models
| Model | Key fields | Notes |
|---|---|---|
| **OpenBadgeKeypair** | owner(FK→IssuerProfile null=platform), kid(unique), algorithm(EdDSA), public_jwk(JSON), **private_key_stored**(encrypted at rest, never exposed), did, is_active, revoked_at, retired_at, created_at | states: active / retired (stays in DID doc) / revoked (removed from DID doc); `is_usable_for_signing`, `verification_method_id` |
| **OpenBadgeAssertion** | certificate(**O2O**→Certificate CASCADE, `open_badge`), keypair(FK PROTECT), credential_json(unsigned VC), signed_jwt(VC-JWT), badge_version, identity_salt, **issued_on**(=cert original date), generated_at, revoked(+at/reason), source_fingerprint, pii_scrubbed | O2O → idempotent regeneration |

### Modules
| File | Responsibility |
|---|---|
| `crypto.py` | Ed25519 keygen, JWK (OKP/Ed25519), RFC-7638 `kid`, Fernet encrypt-at-rest (`KERTIF_OB_KEY_SECRET`; `plain:` marker when unset) |
| `builder.py` | unsigned OB3 credential from cert; all §4.A data edge cases; `did:web` helpers (`platform_did`, `issuer_did`); `compute_source_fingerprint` (identity/validity fields only — separates E21 from E24); `assert_applicable` |
| `signing.py` | `resolve_keypair` (Model C precedence: issuer key → platform), `sign_credential` (VC-JWT EdDSA, tz-aware claims), `verify_jwt` (tamper + revoked-key checks; exp not enforced so historically-valid badges still verify) |
| `did.py` | platform & per-issuer DID documents (retired keys kept, revoked absent; per-issuer delegates to platform if no own key) |
| `services.py` | `generate_badge_for_certificate` (atomic, select_for_update, applicability+lifecycle checks, idempotent), `revoke_badge`, `unrevoke_badge`, `scrub_pii`, `enable_for_issuer`, `ensure_issuer_keypair`, **`generate_for_certificate_ids`** (bulk, issuer-scoped), **`certificates_without_active_badge`** (eligible certs lacking a badge) |
| `hooks.py` | `on_certificate_unlinked` / `on_certificate_relinked` / `on_recipient_email_changed` + **`on_certificate_activated`** (called from `payments.process_approved_payment` → **auto-generates the badge when a cert is paid/Active**). Fail-safe. |
| `baking.py` | PNG iTXt bake/extract (`openbadgecredential`) |
| `linkedin.py` | free "Add to profile" URL |
| `views.py` + `urls.py` | public CORS endpoints + authenticated download/enable |
| `templatetags/openbadges_tags.py` | `has_open_badge` filter (cached via `select_related('open_badge')`) |
| `management/commands/` | `ob_init_platform_key` (one-time, idempotent, `--force`), `generate_open_badges --issuer <id> [--force]` |

### Endpoints
Public (CORS, JSON 404): `/.well-known/did.json`, `/issuers/<id>/did.json`, `/ob/assertions/<id>` (+`?format=jwt`), `/ob/assertions/<id>/status`, `/ob/issuers/<id>`, `/ob/achievements/<key>`, `/ob/assertions/<id>/linkedin`. Authenticated: `/ob/certificates/<id>/download` (json/jwt/png), `/ob/issuer/enable` (POST, all certs), `/ob/issuer/generate-selected` (POST, selected ids, issuer-scoped).

### UI surfaces
- **Seal + official logo** (`certificates/_open_badge_seal.html`) on issuer, recipient & public certificate detail headers (links to verifiable credential).
- **Mini logo indicator** (`certificates/_open_badge_mini.html`) in issuer/recipient/management certificate lists + management detail (only when badge active).
- **Auto-on-payment**: paid regular certs get their badge automatically (no manual step needed).
- **Issuer dashboard prompt**: shows only when eligible certs lack a badge → links to
  `issuer_certificate_list?open_badge=missing` (filtered list with per-row checkboxes + "Select all" +
  "Activate Open Badges" bulk button → `ob_issuer_generate_selected`).
- **Recipient download card** (PNG/JSON + verify) on recipient detail.
- **Landing**: example certificate shows seal + logo + "We follow the industry standard: Open Badges 3.0".

### Standard validation (verified 2026-06-15/06-18)
- ✅ `@context` v2 + `context-3.0.3.json`; type `["VerifiableCredential","OpenBadgeCredential"]`.
- ⚠️ **Proof:** shipped **VC-JWT/EdDSA** (interoperable, $0, deterministic). 1EdTech **certification** §3.1.1
  requires a **Data Integrity proof** (`eddsa-rdfc-2022` / `ecdsa-sd-2023`) → future milestone (needs `pyld`).
  The signer is abstracted and the unsigned JSON is stored, so DI proof slots in via `--force` re-sign.
- ⚠️ `credentialStatus` uses `1EdTechRevocationList` (hosted status endpoint) — migrate to W3C
  `BitstringStatusList` later. Revocation truth = `OpenBadgeAssertion.revoked` + status endpoint.
- **Identity model: Model C default** — each issuer gets a unique custodial key at
  `did:web:kertif.com:issuers:<id>`; platform master key is the fallback.
- **No registration/membership required** to issue valid badges; ~$5k/yr 1EdTech membership only buys
  the optional "Certified" mark.

### Tests
`openbadges/tests.py` — **61 functional tests** (keys, builder, signing, lifecycle, retroactive,
multi-tenant isolation, public endpoints, baking, interop, crypto-at-rest, authenticated UI, seal in all
3 views, mini indicator, `has_open_badge` filter, commands). Full project suite: **337 tests green.**

### Setup / deploy
One-time `manage.py ob_init_platform_key`; set `KERTIF_OB_KEY_SECRET` in prod `.env`. Lifecycle hooks
already wired into `certificates/views.py`.

---

## 16. Recommendations

### 16.1 Fixes — things missing or broken (priority order)
1. ~~**`management.blog_overview` NameError**~~ — **✓ FIXED (2026-06-19):** removed the `NewsletterSubscriber` block + newsletter stat card. Test `payments.tests.BlogOverviewK01Test`.
2. ~~**`Payment.user` is `on_delete=CASCADE`**~~ — **✓ FIXED (2026-06-19):** `Payment.user` and `Payment.issuer_profile` now `SET_NULL, null=True` (migration `payments/0005`); identity snapshotted in `metadata`. Test `payments.tests.PaymentUserDeletionTest`. *(Note: `digitization.DigitizationPayment.user`/`recipient_profile` are still CASCADE — same fix recommended for full tax-retention coverage.)*
2b. **Payment error UX** — **✓ DONE (2026-06-19):** `window.alert()` replaced by an in-page banner; `process_order` reads the real `transactions.payments[].status_detail`, maps it via `payments/mp_errors.py` (i18n), returns it + a `debug` object; rejections stay on the checkout to retry; `console.*` debug output added. Tests: `ProcessOrderOutcomeTest`, `MpErrorMappingTest`, `CheckoutBannerTemplateTest`.
3. **Government ID at rest** — `recipient_government_id` (CURP/RFC/INE) and verification docs are flagged sensitive but stored plaintext. Add field-level encryption in prod. **(High — LFPDPPP/GDPR.)**
4. **Verification doc retention** — 12-month deletion of `identification_document`/`address_proof` is policy-only; add a scheduled cleanup command. **(Medium — compliance.)**
5. **Automated GDPR/LFPDPPP deletion** — the documented deletion protocol (§24) is manual; build a `delete_user_data` command that anonymizes certs, scrubs OB PII (`services.scrub_pii`), deletes verification/digitization files, retains payments. **(Medium.)**
6. **`static_pages` faq/policy** — views 404 (no seed data); `page.html` references a nonexistent namespace. Seed faq/policy or remove the routes/template. **(Low.)**
7. **`blog.author`** is a CharField but admin assigns `request.user` and templates read `.username` — make it a `User` FK or a plain name consistently. **(Low.)**
8. **Email delivery** — dev uses console backend; wire SES/SendGrid + actually email recipients their certificate/claim link in prod. **(Medium — UX/conversion.)**
9. **N+1 audit** — confirm list views use `select_related/prefetch_related` (most do; openbadges lists now do).

### 16.2 Cleanup — excess / dead code
- Dead templates: `payments/mp_test.html`, `payments/test_payment.html`, `certificates/certificate_base.html`, `courses/_issuer_course_table.html`, `static_pages/page.html`.
- `management._date_range_filter` (unused); env-editor sidebar highlight bug (`section=='env'` never set).
- `notifications.notification_mark_read` endpoint defined but unused — wire it (per-item AJAX) or remove.
- Root-level dev scripts (`file_structure.py`, `file_contents.py`) — move under a `tools/` dir or remove.
- `CustomSocialAccountAdapter` `print()` debug → use logging.
- CKEditor 4 → migrate to CKEditor 5 (security check currently silenced).

### 16.3 Marketability roadmap (features that raise the project's value)
**Credentialing differentiators**
- **Finish Open Badges certification path**: Data Integrity `eddsa-rdfc-2022` + `BitstringStatusList` → pursue the **1EdTech Certified** mark (a strong trust/marketing signal).
- **Skills & framework alignment**: tag achievements with skills / competency frameworks (e.g. ESCO) — boosts LinkedIn discoverability and enterprise appeal.
- **Embeddable verification widget** + **QR verify landing** for printed certs.
- **Issuer-branded / white-label certificate templates** (custom domains via `did:web:{domain}` — schema already supports it).

**Growth / integrations**
- **Public REST API + webhooks** for issuers and LMS (Moodle/Canvas/Teachable) to issue at scale.
- **Stripe** (international cards) alongside MercadoPago to sell outside Mexico.
- **LinkedIn auto-post** via Partner API (beyond the manual add-to-profile URL).
- **Issuer analytics dashboard**: issued/claimed/verified/shared, badge views, LinkedIn adds.
- **Public issuer directory + SEO pages** per certificate/achievement for organic discovery.

**Trust / enterprise**
- **2FA + audit logs** for issuer/staff accounts.
- **SSO / SAML** for enterprise issuers.
- **Bulk recipient import via API**, scheduled expiry reminders, auto-renewal flows.
- **Credential wallet / mobile** (download + offline verify of baked badges).

---

## 17. Known-issues catalog (verified during the 2026-06-18 dive)
| ID | App | Issue | Severity |
|---|---|---|---|
| ~~K-01~~ | management | ~~`blog_overview` → `NameError`~~ — **✓ FIXED 2026-06-19** | ~~High~~ done |
| ~~K-02~~ | payments | ~~`Payment.user` CASCADE breaks tax retention~~ — **✓ FIXED 2026-06-19** (SET_NULL). DigitizationPayment still CASCADE (follow-up) | ~~High~~ mostly done |
| K-03 | verifications/certificates | sensitive docs + `recipient_government_id` stored plaintext | High (legal) |
| K-04 | verifications | 12-month doc retention not implemented (no job) | Medium |
| K-05 | (cross) | GDPR/LFPDPPP deletion is manual (no command) | Medium |
| K-06 | static_pages | `faq`/`policy` 404 (no seed); `page.html` dead namespace ref | Low |
| K-07 | blog | `author` CharField vs `request.user`/`.username` mismatch | Low |
| K-08 | management | `_date_range_filter` dead; env-editor nav highlight bug | Low |
| K-09 | profiles | `CustomSocialAccountAdapter` uses `print()` debug | Low |
| K-10 | payments/certificates | dead test templates; `notification_mark_read` unused | Low |
| K-11 | (global) | CKEditor 4 (security check silenced) — migrate to 5 | Low |
