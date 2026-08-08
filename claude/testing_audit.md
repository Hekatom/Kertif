# Kertif — App-by-App Edge-Case & Functional-Test Audit

Status: **audit complete; tests being implemented.** Companion to `open_badges_spec.md`.
Author: Claude. Date: 2026-06-12.

Goal (per Patrick): for every existing app, document every meaningful edge case — empty/invalid data,
null FKs, ownership boundaries, state-machine edges — note whether the code handles it gracefully or
would 500, and enumerate the functional tests required. Then implement those tests, fix real bugs the
tests reveal, and iterate until the whole suite is green. Minimal user input.

Legend: **[OK]** handled gracefully · **[404]** raises Http404 (acceptable) · **[500]** unhandled →
real bug to fix · **[BUG]** logic bug (wrong result, not a crash) · **[STALE]** existing test broken.

---

## 0. Baseline (2026-06-12, before changes)

`manage.py test` → **183 tests, 2 failures + 1 error.** All three are stale tests, not product bugs:
- `blog.tests` ImportError: imports `NewsletterSubscriber` (permanently removed). **[STALE]**
- `certificates.tests.test_is_regular_certificate` / `test_is_issuer_certificate`: use slugs
  `'regular'`/`'issuer'` but the model checks `'regular-certificate'`/`'issuer-certificate'`. **[STALE]**

Suite runtime ~133s (real DB, WAL disabled under test).

---

## 0.1 RESULTS (2026-06-12, after this session)

`manage.py test` → **271 tests, 0 failures, 0 errors** (was 183 with 2 failures + 1 error). **+88 tests.**

Per app: base 34, blog 28, cart 27, certificates 25, courses 17, digitization 34, notifications 15
(new file), payments 45, profiles 26, static_pages 7 (new file), verifications 13, + others.

### Real production bugs the new tests surfaced and we fixed
1. **Blog home + post detail 500 on every render** — both templates referenced `{% url 'newsletter_subscribe' %}` for the permanently-removed newsletter. Removed the dead newsletter form + JS from `blog_home.html` and `blog_post_detail.html`. (Highest-impact: these pages were crashing in production.)
2. **Blog 500 for any post without a featured image** — `featured_image.url` was rendered unguarded in 4 spots (home featured, home list, detail header, related). Wrapped each in `{% if post.featured_image %}`.
3. **CERT-E44** — recipients could open their own *unlinked* certificate by direct URL (the list filtered it, the detail did not). Added the `unlinked_certificate` guard to `recipient_certificate_detail`.
4. **PROF-E09** — `same_data` image reuse saved a **blank** recipient picture (file pointer consumed by the issuer save). Added `seek(0)` before reuse in both branches.
5. **PROF-E04/E05** — invalid `country_id` / `language_ids` caused FK 500s. Added up-front existence validation → friendly error.
6. **CRS-E05..E09** — non-numeric `duration` and invalid FK ids (duration_units/course_type/language/institution) caused 500s or **partial course creation**. Added explicit existence validation + wrapped create/edit in `transaction.atomic()`.
7. **BLOG-E09/E10** — malformed/non-existent comment `parent_id` caused 500. Now resolved safely to a top-level comment.
8. **DIG-E07** — malformed date string caused a `DateField` 500. Now parsed with `parse_date` (NULL on bad input).
9. **VER-E14** — unseeded `activation_fee` CartItemType produced an ugly generic error; now a clean caught `ValueError`.

### Key lesson (recorded for future test work)
**SQLite does not enforce foreign keys**, so a bad FK id does *not* raise under the test DB — relying on
`transaction.atomic()` + DB FK to reject bad input is NOT testable on SQLite and is wrong on principle.
The correct fix is **explicit existence validation in the view** (backend-agnostic). Applied to courses
and profiles. Production (PostgreSQL) would have raised; SQLite would have silently stored an orphan.

### Audit corrections (agents over/under-flagged a few)
- `unlink_certificate` GET (CERT-E33): not a 500 — it already redirects with "invalid request". Left as-is, added a test asserting no 500.
- `apply_coupon` empty code (PAY-E15): returns **200 + valid:false**, not 400. Behavior is correct; test matches reality.
- `payment_success` missing issuer_profile (PAY-E29): **unreachable** — the post_save signal guarantees both profiles exist for every user. Not changed.
- Cart bad item_id/slug (CART-E02/E05/E08/E09): these are **404** via `get_object_or_404`, not 500. Tested as 404.

---

## 1. Real bugs to FIX (tests will then verify the fix)

These are input-handling defects that crash (500) or produce wrong data on plausible input. The user
wants the product to "work perfectly," so we fix the code and add a test that locks the behavior in.

| ID | App | Bug | Fix |
|----|-----|-----|-----|
| CERT-E44 | certificates | `recipient_certificate_detail` does not check `unlinked_certificate`; a recipient can open their own unlinked cert by direct URL. | Add `unlinked_certificate=False` guard → redirect/404. |
| CERT-E33 | certificates | `unlink_certificate` has no `@require_http_methods`; GET falls through oddly. | Enforce POST (decorator) or explicit 405. |
| PROF-E09 | profiles | `same_data` image reuse: `ContentFile.read()` without `seek(0)` saves a **blank** recipient picture. | `seek(0)` before read, or re-wrap bytes. |
| PROF-E04 | profiles | Invalid `country_id` (no such Country) → FK violation 500. | Validate existence → error message + re-render. |
| PROF-E05 | profiles | Invalid `language_ids` → FK violation 500. | Validate membership → error message. |
| CRS-E05 | courses | Non-numeric `duration` → `int()` ValueError 500 (create & edit). | try/except → field error. |
| CRS-E06/07/08/09 | courses | Invalid `duration_units`/`course_type`/`language`/`institution` ids → FK 500. | Validate / `get_object_or_404` / guarded lookup. |
| DIG-E07 | digitization | Invalid date string → `DateField` ValueError 500. | Parse with try/except, fall back to None. |
| DIG-E10/E29 | digitization | File storage error / oversize → 500, no app-level guard. | Size + type validation → error message. |
| BLOG-E09/E10 | blog | Comment `parent_id` malformed (`'abc'`) or non-existent → 500. | Validate int + existence, ignore otherwise. |
| VER-E14 | verifications | `CartItemType.objects.get(slug='activation_fee')` → 500 if unseeded. | `.filter().first()` + guard, mirror cart's fallback. |
| PAY-E29 | payments | `payment_success/failure/pending` assume `issuer_profile` exists → AttributeError 500. | Guard with hasattr/try. |

Notes:
- CERT-E19/E20 and several "would 500 if X not seeded" cases (CertificateType/CartItemType lookups)
  are real only when seed data is missing. Production seeds them; tests must seed them too. We add a
  **defensive guard** where the lookup is on a hot user path (cart/cert creation) so a missing seed
  degrades to a friendly error instead of a 500.
- `get_object_or_404` cases (cart invalid item_id, etc.) return **404**, which is acceptable behavior —
  we test that they 404 rather than 500, but do not "fix" them.

---

## 2. STALE tests to repair

| File | Problem | Action |
|------|---------|--------|
| `blog/tests.py` | imports + tests `NewsletterSubscriber` (removed); lines ~8, ~134–155, ~168–211. | Delete the import and the three Newsletter* test classes. |
| `certificates/tests.py` | `_make_certificate(cert_type_slug='regular'/'issuer')` + helper `_get_cert_type(slug='regular')`. | Use canonical slugs `regular-certificate` / `issuer-certificate`. |
| `profiles/tests.py`, `payments/tests.py` | reference route `issuer_certificate_list` (flagged by agents). | Verify the route name exists; fix if renamed. (Route IS `issuer_certificate_list` per certificates/urls — confirm before editing.) |

---

## 3. Per-app edge-case catalog

### 3.1 certificates (24 routes — largest)
Handled gracefully (representative): missing issuer/recipient profile redirects (CERT-E01/E02),
404 on bad ids (CERT-E04/E29/E41), ownership checks for issuer-A-vs-B and recipient-A-vs-B
(CERT-E07/E08), empty/invalid POST fields on single-create with re-render (CERT-E09…E15), bulk CSV
empty/missing-columns/invalid-emails (CERT-E21/E22/E23), unlink empty reason (CERT-E25), relink
already-pending rejected (CERT-E36), already-linked email update blocked (CERT-E40), null course
guarded in all detail views (CERT-E28).
**Fix:** CERT-E33, CERT-E44 (see §1). **Guard:** CERT-E19/E20 seed-dependent lookups.

Tests to add (functional, via test client): single-create validation matrix (missing course_id /
bad email / empty names / missing phone / bad date / oversize file / bad extension /
cross-issuer course 404), bulk-create (empty file / missing columns / invalid email rows /
unknown country → null), unlink (empty reason, GET rejected, both directions), relink full cycle
(request → accept restores cert → ignore archives; second pending rejected), email update
(valid update, already-linked blocked, cross-issuer 404), accept pending cert by email match,
detail permission denials (issuer & recipient cross-account), unlinked cert hidden from recipient
detail + public detail "unavailable", diploma download (issuer/recipient allowed, stranger denied,
null file 404), check_recipient_email (known/unknown/no-profile), list search filters.

### 3.2 profiles (8 routes)
Handled: required-field validation on completion (PROF-E01/E02), atomic transaction (PROF-E11),
deactivate confirmation + malformed JSON (PROF-E15/E16), missing-profile guards on public/edit/settings
(PROF-E07/E08/E17), empty/whitespace base64 guard (PROF-E13).
**Fix:** PROF-E09 (blank image bug), PROF-E04/E05 (FK 500s). **Watch:** PROF-E12 empty email from signal
(unique-null edge), PROF-E10 phone-rel duplication.

Tests to add: completion POST (missing fields, uncropped-file error, invalid country → graceful,
invalid language → graceful, same_data reuse produces a NON-blank recipient image — regression for
PROF-E09), issuer edit (basic, remove picture, url normalization), recipient edit (basic, last_name),
deactivate (marks inactive + scrubs sensitive fields, rejects without confirmation), public issuer
& recipient profile pages (exist/200, 404 on bad id), signal auto-creates both profiles on user create.

### 3.3 payments (11 routes)
Handled (well-covered already): empty/missing cart (PAY-E01/E02), deleted/expired coupon
(PAY-E03/E04), idempotent process_approved_payment (PAY-E19), F() coupon increment (PAY-E22),
free-order guards (PAY-E09/E10/E11), webhook bad/missing data returns 200/400 appropriately
(PAY-E25/E26/E27), ownership on success/detail (PAY-E28), discount caps & decimal rounding
(PAY-E12/E13/E18).
**Fix:** PAY-E29 (success page assumes issuer_profile). **Harden (optional):** PAY-E08/E23/E31 wrap
risky creates; low priority since inputs are server-controlled.

Tests to add: checkout (empty cart, missing cart, deleted-coupon-in-session, expired-coupon error),
process_free_order (missing payment_id, non-zero total rejected, already-approved → success),
supersede logic (two payments covering same certs → older pending becomes superseded with
superseded_by set; activation-fee variant), process_approved_payment activates certs from
cart_snapshot, apply_coupon (empty code, issuer-not-in-allowed_profiles), payment_success missing
issuer (regression for PAY-E29), webhook approved/rejected status transitions.

### 3.4 courses (5 routes)
Handled: required-field & empty-language validation (CRS-E01/E02/E03), soft-deleted excluded from
list/detail (CRS-E10), ownership (CRS-E11), idempotent soft-delete (CRS-E12), remove-image guard
(CRS-E13), 404 on bad id (CRS-E14), pagination get_page safety (CRS-E17), official-validity without
institutions guarded (CRS-E18).
**Fix:** CRS-E05 (non-numeric duration), CRS-E06/07/08/09 (invalid FK ids).

Tests to add: create success (full payload), create/edit with non-numeric duration → error not 500
(regression CRS-E05), create with invalid duration_units/course_type/language/institution → graceful
(regression CRS-E06–E09), cross-issuer detail → denied, remove image when none, pagination out-of-range,
official_validity=True with empty institutions saves cleanly, soft-delete then list excludes.

### 3.5 digitization (11 routes)
Handled: empty/mismatched upload (DIG-E01/E02/E03), bundle count check (DIG-E04), empty-session
checkout (DIG-E11), already-published/owned filters (DIG-E12/E13/E22/E23), idempotent approval &
publish (DIG-E20/E21), missing-recipient guard (DIG-E24), inactive order-type 404 (DIG-E25).
**Fix:** DIG-E07 (bad date 500), DIG-E10/E29 (file errors). **Watch:** DIG-E06 empty title stored,
DIG-E08 null contact_email, DIG-E14 tampered session order-type, DIG-E28 silent drop of invalid ids.

Tests to add: upload (empty title rejected/handled, invalid date → graceful, file too large → error
not 500), checkout (tampered order-type slug → safe redirect, session with deleted cert id → message),
process_order (missing external_reference 400, MercadoPago error → error page), webhook (missing status
no-op, approved publishes, double-approve idempotent), detail cross-user 404, public unpublished 404.

### 3.6 base (5 routes)
Handled: contact form missing name/email/message → 400 (BASE-E01/02/03), whitespace-strip
(BASE-E04), invalid request_type → default 'general' (BASE-E05), phone optional (BASE-E06/07),
pre-migration coupon table guard (BASE-E08), recipient phone try/except (BASE-E09).
**Watch:** BASE-E10 issuer_dashboard with no issuer_profile.

Tests to add: contact (valid creates ContactRequest with is_read=False; missing each field → 400;
whitespace-only → 400; invalid email format; invalid type defaults; GET → 405), issuer_dashboard
counts with/without data and without issuer_profile.

### 3.7 blog (5 routes)
Handled: empty blog / no-match search / page out-of-range (BLOG-E01/02/03), 404 on draft/missing
post & inactive category/tag (BLOG-E04/E11/E12), comments-disabled ignored (BLOG-E05), missing
comment fields → error+redirect (BLOG-E06/07/08), null category related-posts fallback (BLOG-E13/E14).
**Fix:** BLOG-E09/E10 (malformed/nonexistent parent_id 500). **Repair:** stale Newsletter tests.

Tests to add: home (empty, search no-match, pagination OOR, featured suppressed when searching),
post detail (draft 404, view increment, comment success creates UNAPPROVED, comment missing fields,
comments disabled, malformed parent_id → no 500 regression), category/tag 404, active coupons list.

### 3.8 cart (6 routes)
Handled: missing issuer_profile (CART-E01/E14), duplicate activation/cert add (CART-E03/E06),
missing item_id (CART-E04), IssuerPricing fallback (CART-E07), non-deletable remove rejected
(CART-E10), clear preserves non-deletable (CART-E12/E13), empty totals (CART-E15/E16).
**404 (acceptable):** CART-E02/E05/E08 bad slugs/ids. **Confirm:** CART-E09 remove cross-user → 404.

Tests to add: add_to_cart (invalid item_type → 404 not 500, missing cert id → error, duplicate → info,
pricing fallback), remove (non-existent → 404, cross-user → 404, non-deletable rejected, deletable ok),
clear (no cart, mixed items), cart_count JSON.

### 3.9 notifications (4 routes — NO tests exist)
Handled: empty list (NOTIF-E01), idempotent mark-read (NOTIF-E04), mark-all on empty no-op
(NOTIF-E05), null related FK render (NOTIF-E07/E08), ownership via `user=request.user` filter
(NOTIF-E02/E03 → 404 for other users).
Tests to add (whole module new): model (defaults, mark_as_read idempotency, TYPE_CHOICES), issuer &
recipient list (200, auto-mark-read side effect, @issuer_active_required redirect), mark_read
(404 missing/other-user, idempotent), mark_all_read (bulk update), null related FK rendering.

### 3.10 verifications (1 route)
Handled: missing issuer_profile (VER-E01), already-verified guard (VER-E02), wants='yes' missing
full_name/docs/privacy → ValueError caught (VER-E03–E06), wants='no' path (VER-E07), seed get_or_create
for statuses (VER-E09/E10), embedded cert loop empty-name skip (VER-E12), atomic rollback (VER-E18).
**Fix:** VER-E14 (CartItemType.get 500). **Watch:** VER-E16 no file validation.
Tests to add: POST wants='yes' full valid (creates Verification + issuer certs + cart activation fee),
POST wants='no' (no-verification status), each missing required field → error, CartItemType unseeded →
graceful (regression VER-E14), embedded cert loop creates rels, redirect after success.

### 3.11 static_pages (4 routes — only 3-line stub)
Handled: unique slug (SP-E04). **404:** SP-E01 missing slug. **Watch:** SP-E03 CKEditor HTML (trusted).
Tests to add: each page (faq/privacy/terms/policy) 200 when seeded + correct template; 404 when slug
absent; model __str__/slug-unique; seed command (`create_static_pages`) produces privacy+terms.

---

## 4. Test conventions (apply to all new tests)
- Functional, via `django.test.Client`; assert status codes, redirects, DB side-effects, messages.
- Use the existing profile helpers (`_activate_issuer`, `_complete_recipient`) — never
  `IssuerProfile.objects.create` (signal auto-creates; UNIQUE constraint).
- Seed required reference data per test (CertificateType slugs, CartItemType slugs, PaymentStatus,
  DigitizationOrderType, StaticPage slugs) in `setUp` or helpers.
- For file uploads use `SimpleUploadedFile`.
- For "should not 500 on bad input" cases assert the response is 200/302/404 (not 500) AND the
  expected error message / unchanged DB state.
- Keep tests independent; no reliance on suite ordering.

## 5. Execution plan
1. Repair stale tests (blog, certificates) → suite imports/green baseline.
2. Fix §1 real bugs, each with a regression test in the owning app's tests.py.
3. Add the per-app functional tests (§3) app by app, running `manage.py test <app>` after each.
4. Full-suite green run.
5. Recompile/verify nothing i18n broke; deploy via `deploy_and_qa.py`.
