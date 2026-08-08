# Kertif — Handoff Log

Every session appends an entry. Newest first. Use this to reconstruct context after a context reset.

---

## 2026-06-19 (b) — Open Badges auto-on-activation + dashboard prompt + bulk activate

- **Auto-generation:** a paid `regular-certificate` now gets its badge automatically when the
  payment is approved — `payments.process_approved_payment` calls `openbadges.hooks.on_certificate_activated`
  (ensures the issuer's own key, then generates). Badges can only exist once a cert is **Active**, so
  "on emission" effectively means "on payment approval".
- **Dashboard prompt** (`base/issuer_dashboard.html`) now shows the Open Badges card **only when**
  `open_badges_pending_count > 0` (eligible certs lacking a badge), and it links to
  `issuer_certificate_list?open_badge=missing` instead of a generate-all button.
- **Filtered list + bulk activate:** `issuer_certificate_list?open_badge=missing` shows eligible certs
  without a badge, with per-row checkboxes + "Select all" + **"Activate Open Badges"** (POSTs selected
  ids to new endpoint `ob_issuer_generate_selected`, multi-tenant scoped via
  `services.generate_for_certificate_ids`). New helper `services.certificates_without_active_badge`.
- Tests: `AutoActivationTests` (hook + non-regular no-op + payment-approval integration),
  `PendingBadgeAndBulkTests` (count, scoped bulk, endpoint, dashboard visibility, list filter).
  Full suite **370 green**. ES-MX translations added (incl. plural count entry).
- Payment-error follow-up still open: need the actual `mp_body` of a 402 decline to map the exact
  `status_detail` path (see below); extraction is now recursive as a best-effort.

## 2026-06-19 — SESSION CLOSE — K-01/K-02 fixes + payment error banner + tests

**Local only** (prod untouched). Full suite **355 tests green** (`manage.py check`: 0 issues, 1 silenced).

### What changed
1. **K-01 fixed** — `management/views.py blog_overview` no longer references the removed
   `NewsletterSubscriber` (also removed the newsletter stat card from `blog_overview.html`). Page renders.
2. **K-02 fixed** — `payments.Payment.user` AND `issuer_profile` changed `CASCADE → SET_NULL, null=True`
   (migration `payments/0005`, applied locally). Deleting a user keeps the payment for the 10-yr SAT
   retention rule; identity stays in `metadata` (user_email, issuer_name). *Follow-up: `DigitizationPayment`
   still CASCADE.*
3. **Payment error UX** — replaced all `window.alert()` in `payments/checkout.html` with an in-page
   **banner** (`showPaymentBanner`) + `console.*` debug logging. New **`payments/mp_errors.py`** maps the
   MercadoPago Orders-API `transactions.payments[].status_detail` → friendly i18n message; `process_order`
   now extracts the real reason, classifies (approved/rejected/pending), returns `message` + `status_detail`
   + `debug`, and **does NOT redirect on rejection** (banner + retry on the checkout). Researched the
   Orders-API codes via web (no official verbatim ES message table → adapted messages; HTTP is 201 even on
   decline → branch on JSON). 25 ES-MX translations added + `.mo` recompiled.
   - **Follow-up fix (same day):** real sandbox testing showed MercadoPago returning **HTTP 409** on
     retries because `process_order` reused `payment.idempotency_key` → the real reason was hidden behind
     a generic message. Fixed: **fresh idempotency key per attempt** (`{payment.id}-{uuid4}`); retries now
     work and the true `status_detail` (e.g. `insufficient_amount` for FUND) comes through. Also added
     `mp_errors.extract_error_detail()` to pull the reason from 4xx error bodies as a fallback. Tests:
     `test_fresh_idempotency_key_per_attempt`, `test_4xx_with_reason_surfaces_specific_message`,
     `test_extract_error_detail_from_bodies`.
4. **Tests (persist):** `MpErrorMappingTest`, `ProcessOrderOutcomeTest` (APRO/OTHE/CONT/CALL/FUND/SECU/
   EXPI/FORM + collapsed `bad_filled_card_data` + API-error, MP mocked), `CheckoutBannerTemplateTest`
   (no alert / banner present / console logging), `PaymentUserDeletionTest` (K-02), `BlogOverviewK01Test` (K-01).
5. **Docs:** `kertif_documentation.html` (recs marked done + footer 355), `kertif_business_docs.html`
   (banner note), `codebase_map.md` §16/§17 + payments section, `project_context.md` §7. Test cards +
   `@testuser.com` rule already documented in both HTML docs (#test-cards / #pagos).

### Next / open
- Remaining recs in `codebase_map.md` §16: K-03 (encrypt gov_id/verification docs), K-04 (verification doc
  retention job), K-05 (automated GDPR deletion command), email delivery, DigitizationPayment SET_NULL.
- Push Open Badges + these fixes to prod when validated (run `ob_init_platform_key` + set `KERTIF_OB_KEY_SECRET`).

---

## 2026-06-18 — SESSION CLOSE — Open Badges 3.0 shipped (local) + deep docs

Read this first. **All work is LOCAL only — production (kertif.com) was NOT touched this session**
(per Patrick's local-first rule). Local↔server were verified identical at session start (315 files),
then diverged intentionally with the new feature.

### Where everything stands
- **Open Badges 3.0 fully implemented** in the new isolated `openbadges` app. **61 OB tests; full
  suite 337 green.** `manage.py check`: 0 issues (1 silenced). Zero new dependencies
  (`cryptography`/`PyJWT`/`Pillow` already present).
- Platform master key generated in the **local** DB (`ob_init_platform_key`). did:web live at
  `/.well-known/did.json`. Dev server runs via `runserver` (background).

### What was built / changed
1. **`openbadges` app** — models (OpenBadgeKeypair, OpenBadgeAssertion), `crypto/builder/signing/did/
   services/hooks/baking/linkedin`, public CORS endpoints (did/assertion/status/issuer/achievement),
   authenticated download + issuer-enable, 2 management commands, templatetag `has_open_badge`.
   Decisions: **VC-JWT/EdDSA first** (DI `eddsa-rdfc-2022` = future cert milestone), **did:web**,
   **Model C** (per-issuer unique custodial key), retroactive by original cert date, only
   `regular-certificate`. Private keys encrypted at rest via `KERTIF_OB_KEY_SECRET`.
2. **Lifecycle hooks** wired into `certificates/views.py`: unlink→revoke (E19), relink→un-revoke (E20),
   email-change→regenerate (E21); GDPR→`scrub_pii` (E22).
3. **UI**: seal + official logo on issuer/recipient/public certificate detail
   (`certificates/_open_badge_seal.html`); mini logo indicator in issuer/recipient/management lists +
   management detail (`_open_badge_mini.html`); issuer dashboard "enable" card; recipient download card;
   landing example cert seal+logo + "we follow the industry standard". Logo downloaded to
   `base/static/base/img/openbadges-logo.png`. New ES-MX translations compiled.
4. **Docs**: NEW **`claude/codebase_map.md`** — exhaustive per-app reference (every model/view/URL/
   template), integration map, full Open Badges section, recommendations, and a known-issues catalog
   (from a parallel deep code dive). `kertif_documentation.html` updated (OB → implemented; added
   Codebase Map + Recommendations & Roadmap sections). `kertif_business_docs.html` got an Open Badges
   benefits section. `open_badges_spec.md` §11 (standard validation) + §12 (implementation map).

### Known issues surfaced by the deep dive (see codebase_map.md §17)
K-01 `management.blog_overview` NameError (NewsletterSubscriber removed) — page 500s · K-02 `Payment.user`
CASCADE breaks tax retention · K-03 gov_id/verification docs stored plaintext · K-04 verification doc
retention not implemented · K-05 GDPR deletion manual · plus minor dead code (see §16.2).

### What's next / open items
- **Push to prod when validated** — sync `openbadges/`, edited `certificates/views.py`, settings, root
  urls, templates, static logo, locale; on server run `ob_init_platform_key` + set `KERTIF_OB_KEY_SECRET`.
- **Legacy data:** prod certs with `certificate_type = None` won't badge — assign `regular-certificate`
  first (cert #1 was fixed locally as the test case).
- Optional: Data Integrity `eddsa-rdfc-2022` + `BitstringStatusList` for 1EdTech certification.
- Address K-01..K-05 before/with the next prod deploy.

---

## 2026-06-15 — SESSION CLOSE — consolidated state snapshot

Read this block first; the dated entries below have the detail.

### Where everything stands
- **Branch `main`, no new git commits this session** (work is on disk, not committed). `manage.py check`:
  0 issues (1 silenced). **Full test suite: 276 tests, all green.**
- **Production (kertif.com) is up to date and verified.** Last deploys via `deploy_and_qa.py` carried
  every code/template/locale change; QA each time = 6/7 (the lone "fail" is the script probing
  `/certificates/`, which has no index route → 404, expected). No 500s. `/blog/` 200, language switch
  EN/ES works, server-side messages translate (verified live via the contact endpoint).
- **All documentation synced to the server AND present locally** (verified size-match via `sync_docs.py`):
  `kertif_documentation.html` (technical, now current), `kertif_business_docs.html` (business),
  and `claude/{project_context,handoff,open_badges_spec,testing_audit}.md`.

### What changed this session (newest first — see entries below for detail)
1. Docs synced to server + technical HTML brought current (i18n, testing, Open Badges sections added).
2. Server-side i18n: 183 hardcoded-Spanish view strings wrapped in `gettext` (English source) + `.po`/`.mo`
   rebuilt; allauth welcome message made translatable.
3. Language switcher + sign-out added to `account/base_auth.html` (fixes `/profiles/complete/`);
   `LanguageSwitcherCrawlerTest` guards the switcher on every page.
4. Full functional-test audit: 183→276 tests; fixed real production bugs (blog 500s from stale
   newsletter refs + unguarded `featured_image`, recipient-unlinked-cert access, blank-image reuse,
   FK/duration 500s, comment parent_id 500, digitization date 500).
5. Open Badges 3.0 fully designed (not built) — `claude/open_badges_spec.md`.
6. Hero image replaced (navy-suit professional), overlay 45%.

### What's next / open items
- **Open Badges 3.0 implementation** — designed only. Follow `claude/open_badges_spec.md` (10-step
  rollout, every OB-Exx has a planned test). Nothing built yet; awaiting go-ahead.
- **Not committed to git** — if desired, commit this session's work (no commits were requested).
- **Prod data gap (pre-existing):** `create_static_pages` seeds only `privacy`+`terms`; `/pages/faq/`
  and `/pages/policy/` 404 in prod until those slugs are seeded.
- Pre-existing TODO: `# TODO: send email to recipient` in `process_approved_payment` (payments/views.py).

### Key conventions reinforced this session (also in project_context.md §25–§27)
- View-layer user-facing strings MUST use `gettext('English')`; **import `gettext` directly, never as
  `_`** (collides with the `obj, _ = get_or_create` throwaway). No translatable f-strings.
- Under `manage.py test` the active language is `en` — assert English msgids, not Spanish.
- SQLite doesn't enforce FKs — validate FK existence in the view, not just via `atomic()`.
- Every page (incl. auth pages) must show the language switcher; `/profiles/complete/` must offer sign-out.

---

## 2026-06-12 — Documentation synced to server + technical HTML brought current

- Updated `kertif_documentation.html` (was Jun-10 stale): added three sections + TOC entries —
  **Internationalization (i18n)** (incl. the server-side gettext rule and the "never alias gettext as
  `_`" gotcha), **Automated Testing** (276 tests, conventions, the SQLite-FK + EN-test-language
  gotchas, the switcher crawler), and **Open Badges 3.0 (planned)**.
- New utility **`sync_docs.py`**: uploads the full doc set to the server and verifies remote sizes
  match local. Added to `deploy_and_qa.py` excludes (ops scripts with SSH creds stay off the server).
- Synced & verified on the server (sizes match): `kertif_documentation.html` (technical),
  `kertif_business_docs.html` (business), `claude/{project_context,handoff,open_badges_spec,testing_audit}.md`,
  `pendientes.md`. Note: `.claude/settings.local.json` is Claude Code's local tool config (permissions),
  not project context — intentionally NOT pushed to the server.

---

## 2026-06-12 — Server-side i18n completion + language-switcher crawler

### Problem
On `/profiles/complete/` (and across the site) switching language "did nothing" because the visible
text — Django `messages` flash banners, `page_title` values, and the allauth "¡Bienvenido!" message —
was **hardcoded Spanish in the views/templates**, never passing through i18n. Template `{% trans %}`
strings already switched; the server-side strings did not.

### Fix
- Wrapped **183 user-facing strings** across all 10 view files (`messages.success/error/info/warning`,
  `page_title`, user-facing `raise ValueError`, user-facing `JsonResponse` values, and the
  `create_notification` titles/messages) in `gettext(...)` with **English msgids**.
  - **Imported `gettext` directly (NOT aliased `_`)** — these views use `_` as a throwaway in
    `obj, _ = ...get_or_create(...)`, so `_` would collide. Future view code must do the same.
  - f-strings converted to `gettext('...%(x)s...') % {'x': val}` (same placeholders in EN and ES).
- allauth `account/messages/logged_in.txt` → `{% blocktrans %}Welcome, {{ name }}!{% endblocktrans %}`.
- Added the 183 EN→ES pairs (+ `Welcome, %(name)s!`, `Sign out`) to
  `locale/es_MX/LC_MESSAGES/django.po` (now ~1520 entries) and recompiled `django.mo` via polib.
- Verified: `gettext('My Certificates')` → "Mis Certificados" (es-mx) / "My Certificates" (en), etc.

### Tests
- Suite still **276 green** — the existing/added tests assert status codes + DB state, not message
  text, so the EN-default test language didn't break them.
- NOTE for future tests: under `manage.py test` the active language is `en` (LANGUAGE_CODE), so
  `messages`/titles render in **English**. Assert against English msgids, not Spanish.

---

## 2026-06-12 — Open Badges Design Doc + Full Functional-Test Audit (88 new tests, real bugs fixed)

### Open Badges 3.0 — designed, not built
- New doc **`claude/open_badges_spec.md`**: full design, **63 edge cases (OB-E01…OB-E63)**, and the
  automated test plan. Decisions: **VC-JWT (EdDSA/Ed25519)**, **`did:web`**, **Model B** (org name
  shown, Kertif master key signs) with the schema already supporting **Model C** (issuer's own key)
  and white-label/multi-tenant. Retroactive by design (`generate_open_badges --issuer`, badge
  `validFrom` = cert's original date). Cost $0. **No code written yet — awaiting approval.**
- Cross-referenced in `project_context.md` §26.

### App-by-app edge-case + test audit
- New doc **`claude/testing_audit.md`**: per-app edge-case catalog (CERT-Exx, PROF-Exx, …), bug list,
  test plan, and the RESULTS section.
- Test suite: **183 → 271 tests, all green** (baseline had 2 failures + 1 error, all stale).

### Real production bugs found & fixed (surfaced by the new functional tests)
- **Blog home & post detail were 500ing in production**: both templates referenced the removed
  `newsletter_subscribe` URL. Removed the dead newsletter blocks from `blog_home.html` and
  `blog_post_detail.html`.
- **Blog 500 for posts without a featured image**: unguarded `featured_image.url` in 4 template spots
  → wrapped in `{% if %}`.
- **certificates** `recipient_certificate_detail`: added `unlinked_certificate` guard (CERT-E44).
- **profiles** `profile_completion`: fixed blank-image-on-reuse (`seek(0)`, PROF-E09) and added
  country/language existence validation (PROF-E04/E05).
- **courses** create/edit: explicit FK existence validation + `transaction.atomic()` (CRS-E05…E09).
- **blog** comment `parent_id` resolved safely (BLOG-E09/E10).
- **digitization** upload: dates parsed with `parse_date` (DIG-E07).
- **verifications**: cleaner error when `activation_fee` CartItemType is unseeded (VER-E14).

### Key lesson
**SQLite does not enforce FKs** → bad FK ids don't raise under the test DB. Always validate FK
existence **in the view** (backend-agnostic), not just via `atomic()` + DB constraints.

### Stale tests repaired
- `blog/tests.py`: removed `NewsletterSubscriber` import + 3 Newsletter test classes.
- `certificates/tests.py`: fixed slugs `regular`/`issuer` → `regular-certificate`/`issuer-certificate`.

### Language switcher + logout on auth pages (profile_completion fix)
- `/profiles/complete/` (and all `account/base_auth.html` pages) lacked the language switcher AND a
  sign-out option. Added a top navbar to `profiles/templates/account/base_auth.html` with the
  `_language_switcher.html` include (always) and a sign-out form posting to `instant_logout`
  (when authenticated). `<html lang>` is now dynamic.
- New **`LanguageSwitcherCrawlerTest`** (base/tests.py): crawls 11 authenticated pages + landing +
  profile_completion and asserts the switcher marker (`name="language"`) on each — regression guard so
  no page ever ships without the switcher again. Plus `ProfileCompletionLogoutTest`.
- These are functional tests (Django test client), like the rest of the suite — not pure unit tests.

### Hero image
- `base/static/base/img/hero_bg.jpg` replaced with a professional (navy suit, corporate stairwell)
  image; hero overlay lowered to 45%, background-position `center center`. Deployed.

### Current state
- Branch `main`, no new commits. `manage.py check`: 0 issues (1 silenced). Full suite green (276).
- **Deployed to kertif.com** via `deploy_and_qa.py` (311 files, collectstatic, gunicorn HUP). QA 6/7
  (the 1 "fail" is the script probing `/certificates/`, which has no index route → 404, expected).
  Production: homepage 200, **/blog/ 200** (was at risk of 500 from the newsletter ref), privacy/terms
  200, language switch EN/ES OK, **no 500s**. Hero image live.
- Note: `/pages/faq/` 404s in prod because `create_static_pages` only seeds `privacy`+`terms`; `faq`
  and `policy` slugs are not seeded (pre-existing — seed them if those pages are needed).

---

## 2026-06-11 — Multi-Language i18n (EN + ES-MX) Implemented

### What was done
Full Django i18n implementation. The UI now supports English (default) and Español (MX). Browser language is auto-detected; a dropdown on every page allows manual switching. The switch persists via the `django_language` cookie.

### Settings changes (`Kertif/settings.py`)
- `LANGUAGE_CODE = 'en'` (was `'es-mx'` — English is now the source language / msgid language)
- Added `LANGUAGES = [('en', 'English'), ('es-mx', 'Español (México)')]`
- Added `LOCALE_PATHS = [BASE_DIR / 'locale']`
- Added `'django.middleware.locale.LocaleMiddleware'` between `SessionMiddleware` and `CommonMiddleware`
- Added `'django.template.context_processors.i18n'` to TEMPLATES context processors (critical — without this `{{ LANGUAGE_CODE }}` renders empty)

### URL (`Kertif/urls.py`)
- Added `path('i18n/', include('django.conf.urls.i18n'))` as first pattern
- `set_language` view resolves to `/i18n/setlang/` (note: `setlang`, not `set_language`)

### Translation files
- `locale/es_MX/LC_MESSAGES/django.po` — 1,355 entries, 1,354 translated (1 empty header)
- `locale/es_MX/LC_MESSAGES/django.mo` — 99,184 bytes, compiled via `polib` (no gettext CLI needed)
- `locale/en/LC_MESSAGES/` — empty directory (English is source language, no .po needed)
- **gettext tools not available on Windows** — use `polib` library for all .po/.mo operations:
  ```python
  import polib
  po = polib.pofile('locale/es_MX/LC_MESSAGES/django.po', encoding='utf-8')
  po.save_as_mofile('locale/es_MX/LC_MESSAGES/django.mo')
  ```

### Templates changed
- `base/templates/base/_language_switcher.html` — NEW: reusable Bootstrap dropdown, included in both admin bases
- `base/templates/base/issuer_base.html` — `{% load i18n %}`, language switcher in navbar, `console.log` for debug
- `base/templates/base/recipient_base.html` — same as issuer_base
- `base/templates/base/index.html` — fixed-position top-right dropdown, responsive (EN/ES short codes on mobile)
- `management/templates/management/base.html` — inline `<select>` language switcher in topbar
- 63+ templates across all apps — added `{% load i18n %}` and `{% trans "..." %}` wrapping
- **Critical template rule**: `{% extends %}` must be the FIRST tag. `{% load %}` goes AFTER `{% extends %}`, not before.

### Language switcher display names
Custom names hardcoded in all switchers (Django's `name_local` returns "Español de México" — unwanted):
```html
{% if lang.code == 'en' %}English (US){% elif lang.code == 'es-mx' %}Español (MX){% else %}{{ lang.name_local }}{% endif %}
```

### Diagnostic script
`test_i18n.py` at project root — verifies cookie flow, language detection, and translated content via HTTP. Run with:
```
PYTHONUTF8=1 venv/Scripts/python.exe test_i18n.py
```
Result: 2/2 PASS.

### Auth clarification (email verification)
`ACCOUNT_EMAIL_VERIFICATION = 'none'` is **intentional and permanent**. Registration is OAuth-only (Google/LinkedIn). Email validity is guaranteed by the OAuth provider. Manual email verification would be redundant and friction. This is by design — do not flag it as a TODO.

### Console debug output
Every base template now logs on page load:
```javascript
console.log('[i18n] Browser language:', navigator.language);
console.log('[i18n] Active language:  ', '{{ LANGUAGE_CODE }}');
```

### Current state
- Branch: `main`, no new commits
- `manage.py check`: 0 issues (1 silenced)
- Both languages fully working: 2/2 test_i18n.py PASS

---

## 2026-06-10 — Server Sync + Allauth / CKEditor Warnings Fixed

### Server access confirmed
- Host: `kertif.com`, user: `kertifapp`, SSH password auth.
- Project path on server: `/home/kertifapp/apps/Kertif/`
- Both local and server are at commit `158a69d` (Initial commit). No divergence — local already contained all 4 server-side changes (settings.py production config + course templates with description field + emitir dropdown).

### Allauth deprecated settings updated (`Kertif/settings.py`)
Replaced three deprecated settings with the new allauth API (behavior identical):
- `ACCOUNT_AUTHENTICATION_METHOD = 'email'` → `ACCOUNT_LOGIN_METHODS = {'email'}`
- `ACCOUNT_EMAIL_REQUIRED = True` + `ACCOUNT_USERNAME_REQUIRED = False` → `ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']`

### CKEditor warning silenced
- Added `SILENCED_SYSTEM_CHECKS = ['ckeditor.W001']` — CKEditor 4 bundled in django-ckeditor has known unfixed CVEs. Migration to CKEditor 5 is a pending major task; warning silenced in the meantime.
- `python manage.py check` → `System check identified no issues (1 silenced).`

### Current state
- Branch: `main`, no commits since `158a69d`
- All migrations applied, db.sqlite3 intact with test data
- Zero Django system check warnings

---

## 2026-06-05 — Legal Compliance: Cookies, Privacy Policy, Terms, Age Restriction

### Cookie banner
`base/templates/base/cookie_banner.html` — informational banner (essential cookies only). `localStorage` key `kertif_cookies_acknowledged_v1`. Included in issuer_base.html, recipient_base.html, index.html.

### Footer legal links
All three base templates now have "Política de Privacidad" and "Términos y Condiciones" footer links.

### Privacy Policy & Terms seeded
`static_pages/management/commands/create_static_pages.py` — `python manage.py create_static_pages` (idempotent). Creates slug=`privacy` and slug=`terms` StaticPages with comprehensive legal content covering LFPDPPP, GDPR, FTC/COPPA. **Already applied**.

### Age restriction notices
- profile_completion.html: yellow warning alert.
- issuer_certificate_create_single.html: info alert.
- Landing page footer: small text.

### Data deletion protocol documented
`claude/project_context.md` §24. Deadlines: Mexico 20 business days, EU 30 calendar days, COPPA immediate. Payment records: 10-year SAT retention.

**CRITICAL production issue**: `Payment.user` is CASCADE FK — must change to `SET_NULL` before launch.

---

## 2026-06-05 — Full Session Summary (Second Session)

### Bugs fixed this session
1. `notifications/views.py`: `__import__` hack for timezone caused `AttributeError: type object 'datetime.timezone' has no attribute 'now'` → replaced with `from django.utils import timezone` at module level.
2. `certificates/views.py` `unlink_certificate()`: used wrong field names `unlink_reason`/`unlink_date` → correct names are `unlinked_certificate_reason`/`unlinked_certificate_date`. Also `unlinked_certificate_date` is a `DateField` so use `.date()`.
3. Management dashboard: `NewsletterSubscriber.objects.filter(...)` after newsletter was removed → replaced with `ContactRequest` totals.
4. Management templates: "Reemplazado" → "Superseded"; `PaymentStatus.name` in DB updated from "Reemplazado" to "Superseded"; `¿Cerrar sesión?` → "Sign out?"; placeholder text in coupon_form.html translated.
5. `profiles/context_processors.py`: duplicate `unread_notifications_count` key — both `issuer_context` and `recipient_context` inject it, each with their own try/except.
6. Payment #1 `superseded_by` pointed to #10 instead of #2 — fixed in DB. Backfill command improved to use targeted lookup (activation→activation, cert→cert).

### New features built this session

**Unlinked History + Relink Flow:**
- `CertificateRelinkRequest` model in `certificates/models.py`
- Views: `issuer_unlinked_list`, `recipient_unlinked_list`, `issuer_request_relink`, `recipient_accept_relink`, `recipient_ignore_relink`
- URLs: `/certificates/desvinculados/emisor/`, `/certificates/desvinculados/receptor/`, `/certificates/relink/request/<id>/`, `/certificates/relink/accept/<id>/`, `/certificates/relink/ignore/<id>/`
- Templates: `issuer_unlinked_list.html`, `recipient_unlinked_list.html` (both extend appropriate base)

**Notifications System:**
- New app `notifications` with `Notification` model
- `notifications/utils.py` — `create_notification()` always in try/except
- Context processors inject `unread_notifications_count` badge
- Notifications created on: unlink (both directions), relink request, accept, ignore
- Templates: `issuer_notifications.html`, `recipient_notifications.html`
- URLs: `/notifications/emisor/`, `/notifications/receptor/`, `/notifications/<id>/read/`, `/notifications/mark-all-read/`

**PaymentCertificateRel + Superseded Status:**
- `PaymentCertificateRel` model in `payments/models.py`
- `Payment.superseded_by` self-FK
- `PaymentStatus` slug `superseded` (name "Superseded")
- `_supersede_duplicate_payments()` called in `process_approved_payment()`
- Management command `backfill_payment_rels` to retroactively apply to historical data
- Migration: `payments/migrations/0004_payment_cert_rel_and_superseded.py`

**Certificate detail redesign (issuer + recipient):**
- Both views now have the same visual language as the public certificate (Playfair Display, navy border, corner ornaments, circular photos, detail chips, issuer cards)
- QR code injected via JS pointing to public URL
- Admin sections (issuer): linked account name from RecipientProfile, update email modal, two-column data sections

**Issuer/Recipient unlinked sections in dashboards:**
- Issuer dashboard "Desvinculados" card links to `issuer_unlinked_list`
- Sidebars: "Desvinculados" + "Notificaciones" (with badge) in both issuer and recipient bases

**Profile name in login messages:**
- `profiles/utils.py` → `get_user_display_name(user)` (priority: issuer→recipient→email)
- `ACCOUNT_USER_DISPLAY = 'profiles.utils.get_user_display_name'` in settings
- Override template: `profiles/templates/account/messages/logged_in.txt`

**Certificate redesign — public page:**
- Standalone Bootstrap (no AdminLTE)
- Playfair Display for recipient name
- QR code via qrcodejs CDN (uses `window.location.href` — auto-detects domain)
- Navy top navbar with "Soy Emisor" / "Soy Receptor" CTAs
- Official validity chip: only shows when `validity_institutions` are actually linked
- Corner ornaments, issuer intro, detail chips, LinkedIn share

**Other changes:**
- `update_certificate_types` management command
- All certificate creation views: `slug='regular'` → `slug='regular-certificate'`
- `verifications/views.py`: `get_object_or_404(CertificateType, id=2)` → slug lookup
- `absolute_url` template filter in `base/templatetags/url_filters.py`
- "Certificados por relacionar" section in recipient cert list
- `issuer_update_recipient_email` view
- Landing page: light theme, 3 hero CTAs, preview, services, pricing, contact form
- Management: light theme
- Digitization app: full recipient-facing product
- `ContactRequest` model in base

### Applied migrations this session
- `base.0002_contactrequest`
- `payments.0003_issuerpricing`
- `digitization.0001_initial`
- `digitization.0002_seed_order_types`
- `blog.0002_remove_newslettersubscriber`
- `certificates.0002_certificaterelinkrequest`
- `notifications.0001_initial`
- `payments.0004_payment_cert_rel_and_superseded`

### Current state
- Branch: `main`, no commits since `158a69d`
- All migrations applied
- `db.sqlite3` has all tables and seed data
- `DigitizationOrderType`: `individual` ($40) and `bundle` ($350) seeded
- `CertificateType`: 3 types with correct slugs seeded
- `PaymentStatus`: `superseded` created with name "Superseded"

### What's next / known TODOs
- `# TODO: send email to recipient` in `process_approved_payment` (payments/views.py)
- Test suite: several tests need updating for the new models/views added this session
- Commit all changes to git

---

## 2026-06-04 — Initial Setup Session

### What was done
- Explored entire codebase (read-only)
- Generated `kertif_documentation.html`, `claude/project_context.md`, `claude/handoff.md`
- All initial migrations untracked but applied locally

### State at end of session
- Branch: `main`, commit `158a69d` (Initial commit)
- Project already had: base, blog, cart, certificates, courses, management, payments, profiles, static_pages, verifications apps
- MercadoPago integration working
- Google OAuth configured

---
