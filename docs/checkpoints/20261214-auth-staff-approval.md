# 2026-12-14 - Signup approval gate (keep signup open, block access)

Goal: leave the signup page reachable, but a new account gets no access until
(a) the email is verified and (b) staff approve it. Simple, no new model field.

## What changed

- `fartemis/users/adapters.py`
  - `AccountAdapter.new_user()` now sets `user.is_active = False` on every new
    signup. allauth's social adapter delegates to this (`SocialAccountAdapter`
    .new_user -> account adapter), so local and social signups are both gated.
  - Removed the broken `SocialAccountAdapter.populate_user()` override. It read
    and wrote `user.name`, which the User model does not have. allauth's default
    already splits the provider name into first_name/last_name.
- `fartemis/users/admin.py`
  - `list_display` now shows `is_active`.
  - Added `list_filter` for is_active/is_staff/is_superuser so pending users are
    easy to find.
  - Added the admin action "Approve selected users (activate)" which sets
    `is_active=True` on the selected users.

No migration. No schema change. `is_active` already exists on the user model.

## Resulting flow

1. Visitor signs up at /accounts/signup/ (email + password). Signup stays open
   because ACCOUNT_ALLOW_REGISTRATION defaults True.
2. New user is saved with `is_active=False`; allauth still sends the mandatory
   verification email (ACCOUNT_EMAIL_VERIFICATION="mandatory", base.py:378).
3. Verifying the email sets EmailAddress.verified but does not touch
   `is_active`. allauth's pre_login checks `is_active` and blocks with the
   account-inactive response, so the user still has no access.
4. Staff open Django admin -> Users -> filter is_active=No, select the person,
   run "Approve selected users (activate)". That sets `is_active=True`.
5. The approved user can now log in; the mandatory verified-email requirement
   still applies.

## Notes

- Duplicate email is still rejected by allauth's unique-email check at signup
  (`validate_unique_email` -> `assess_unique_email`), independent of is_active.
- Pending users are intentionally not found by password reset lookups
  (allauth filters `is_active=True`), which is the desired no-access behavior.
- If signup must be closed later, set DJANGO_ACCOUNT_ALLOW_REGISTRATION=False in
  the production env. Both adapters read that flag.
- Social login is still not enabled (no provider app, no SOCIALACCOUNT_PROVIDERS,
  no OAuth client keys). When it is enabled, the same inactive-until-approved
  gate applies.

## Verification

- `env/bin/python manage.py check --settings=config.settings.local` -> no issues.
- Adapter probe (no DB write): `get_adapter().new_user(None)` returns a User with
  `is_active=False`.
- ruff on adapters.py: only the pre-existing EXE002 (file is executable, no
  shebang). No new E501 in the admin approval block.

## Files changed

- fartemis/users/adapters.py
- fartemis/users/admin.py

## Follow-up: nav surface and tests

Nav (fartemis/templates/base.html):
- Contact is now a normal nav link to users:contact. Removed the "Let's Talk"
  primary button.
- Added a Members nav link: anonymous -> account_login; authenticated ->
  account_email. Authenticated users also get a Log out link (account_logout).
- All auth entry points use existing allauth URL names; no new views or routes.

Existing user-infrastructure drift fixed so the current tests work:
- User.name is now a read-only property returning get_full_name(). This matches
  the serializer field and the user templates without adding a DB column.
- UserFactory: dropped the invalid name declaration and uses first_name/
  last_name.
- users urls: <int:pk> -> <uuid:pk>; UserDetailView uses the default pk lookup.
- UserUpdateView fields: name -> first_name, last_name.
- UserViewSet.get_queryset: removed the int PK assert.

Tests (fartemis/users/tests/test_auth_approval.py):
- new local and social users are inactive.
- inactive user cannot authenticate; active user can.
- signup creates an inactive, unverified, non-staff/non-superuser user and does
  not log them in.
- unverified user cannot log in (mandatory verification).
- verified but unapproved user cannot log in.
- approved + verified user can log in.
- admin approve action activates users.
- ACCOUNT_ALLOW_REGISTRATION=False closes local and social signup.
- login and signup pages render.
- nav shows Contact + Members for anonymous, Members + Log out for authenticated,
  and no "Let's Talk".
- test_admin.test_add now includes the inline management-form fields so the
  existing admin add test validates.

Test run method (avoids the real Postgres cluster):
  DATABASE_URL=sqlite://:memory: pytest \
    -o addopts="--ds=config.settings.test --import-mode=importlib --nomigrations" \
    fartemis/users/tests
Result: 42 passed.

Lint: new test file passes ruff. manage.py check passes. Changed files are
ASCII-only. base.html has pre-existing djlint formatting drift unrelated to this
change.

## Follow-up: login/signup styling and signup names

Root cause of the "terrible" pages: base.html only defines {% block content %},
but the allauth layouts overrode {% block body %} (entrance) and {% block main %}
(manage). Those blocks did not exist in base.html, so the entrance/manage content
was dropped and the pages rendered almost empty.

Fixes:
- base.html: added {% block title %} in head and wrapped the body content in
  {% block main %} (with {% block content %} inside). This makes the existing
  allauth layout overrides work and also activates the title blocks already used
  by 404.html and contact_thank_you.html.
- allauth/layouts/entrance.html: overrides main with a centered responsive
  column; inner pages override content.
- allauth/layouts/manage.html: centered content column.
- account/base_manage_password.html: centered card for password/manage pages.
- account/login.html and account/signup.html: new branded dark cards (heading,
  helper text, crispy-rendered fields, full-width primary button, cross-links).
- users/forms.py UserSignupForm: added required first_name and last_name with
  autocomplete hints and field_order. allauth's save_user persists them.

Tests (fartemis/users/tests/test_auth_approval.py):
- signup posts first/last name and asserts they are saved.
- signup without names is rejected (no user created).
- login/signup pages render 200 with a card and form-control inputs, and the
  signup page shows First name / Last name.

Result: 43 passed (users suite, in-memory SQLite + --nomigrations).

## Follow-up: outbound email From address (SES 554)

Symptom: signup raised SMTPDataError (554 ... identities failed the check ...
webmaster@localhost). Cause: base.py defined a custom EMAIL_DEFAULT_FROM but never
set DEFAULT_FROM_EMAIL, so Django and allauth used the fallback webmaster@localhost.
production.py read a different key (DJANGO_DEFAULT_FROM_EMAIL) that is not in .env.

Fix:
- base.py: DEFAULT_FROM_EMAIL = EMAIL_DEFAULT_FROM and SERVER_EMAIL =
  EMAIL_DEFAULT_FROM.
- production.py: DEFAULT_FROM_EMAIL now reads EMAIL_DEFAULT_FROM (the key that
  actually exists), falling back to the base value.

Verified (booleans only, no values printed): DEFAULT_FROM_EMAIL ==
EMAIL_DEFAULT_FROM, not localhost, allauth get_from_email() returns it, backend is
SMTP. manage.py check passes.

Test: test_default_from_email_is_configured guards against the localhost fallback.
Result: 44 passed.

## Follow-up: account menu and profile page

Nav (base.html): authenticated users now get an "Account" dropdown (Profile,
Log out) instead of a "Members" link that went to account_email. Anonymous users
still see "Members" -> account_login.

Profile page:
- users/forms.py UserProfileForm: ModelForm over first_name, last_name,
  middle_name, twitter_handle, linkedin_handle, github_handle, bluesky_handle,
  substack_url, plus alternate_names as a comma-separated list stored as JSON.
- users/views.py UserProfileView (login required, UpdateView on request.user)
  with context for email addresses, company associations, phone numbers and
  additional emails.
- users/urls.py: users:profile -> /users/profile/.
- templates/users/user_profile.html: branded dark two-column layout; left is the
  editable profile form, right shows email (verified state, link to manage),
  companies, phone numbers, additional emails, and a log out button.

Tests: nav Account menu for authenticated; profile requires login; profile page
renders all field labels; profile update persists all fields including alternate
names. Users suite: 47 passed.

## Follow-up: username, dtac.io mailbox claiming, profile email management

Decisions (operator): add a unique `username` (display name + dtac.io local
part); auto-provision for approved members; generate the mailbox password and
show it persistently with a QR code and click-to-copy; the claimed dtac.io
address is mailbox-only (not a login email); manage additional emails inside the
profile page.

Schema (migration generated, NOT applied):
- User.username: unique, nullable CharField(64); display name and dtac.io local
  part. Login stays email (ACCOUNT_USER_MODEL_USERNAME_FIELD stays None).
- MemberMailbox (BaseIntModel): user, address (unique), local_part (unique),
  status, stalwart_id, password_encrypted, provisioned_at.
- Migration: fartemis/users/migrations/0007_user_username_membermailbox.py.
  `makemigrations --check` reports no pending changes.

Mailbox provisioning:
- fartemis/users/stalwart.py: create_mailbox / delete_mailbox against the
  Stalwart 0.15 REST API (POST/DELETE /api/principal), Basic auth from
  STALWART_API_KEY. HTTP errors raise StalwartError. External transport only;
  tests mock it.
- fartemis/users/mailcrypto.py: Fernet encrypt/decrypt of the mailbox password;
  key from MAILBOX_ENCRYPTION_KEY or derived from SECRET_KEY.
- users/views.py MailboxClaimView: approved members only (all logged-in users
  are approved); validates username, blocks duplicates, generates a password,
  provisions via Stalwart, stores the encrypted password. MailboxQrView returns
  an SVG QR of the client settings for the owner.

Profile page:
- UserProfileForm now includes username with validation (regex + reserved-name
  blocklist via validate_username).
- Mailbox card: claim button (username set), or address + IMAP/SMTP settings +
  password with copy button + QR.
- Email management in the profile: add (allauth EmailAddress add_email with
  confirmation), resend, make primary, remove. Views: email_add/remove/primary/
  resend. Replaces the ugly /accounts/email link as the main surface.

Settings added: STALWART_API_URL, STALWART_API_KEY, STALWART_DOMAIN,
MAILBOX_ENCRYPTION_KEY, MAIL_IMAP_HOST/PORT, MAIL_SMTP_HOST/PORT.

Tests (fartemis/users/tests/test_mailbox.py): username rules; claim creates a
mailbox with encrypted password; claim requires username; API failure leaves no
mailbox; claim is idempotent; QR requires a mailbox and returns SVG; profile
shows claim vs mailbox details; email add/primary/remove; primary cannot be
removed; mailbox views require login. Stalwart transport is mocked.

Result: 60 passed (users suite, in-memory SQLite + --nomigrations).
manage.py check clean; new modules ruff-clean; changed files ASCII-only.

Operator actions still needed:
- Run `manage.py migrate` (migration generated but not applied).
- Confirm STALWART_API_URL and the STALWART_API_KEY auth format against 0.15.4.
- Optionally set MAILBOX_ENCRYPTION_KEY (Fernet key) for stable encryption.
- Staff deprovision UI is not built yet; stalwart.delete_mailbox is ready.

## Follow-up: profile form trimmed

Removed alternate_names and middle_name from UserProfileForm (and the test that
exercised them). The model fields remain; only the form surface changed. Users
suite: 60 passed.

## Follow-up: login restricted to the primary email

Only the account's primary (registration) email can authenticate. Secondary
addresses and claimed dtac.io mailboxes are contact-only.

- fartemis/users/auth_backends.py PrimaryEmailAuthenticationBackend subclasses
  allauth's backend and overrides the email lookup to match User.email only.
- config/settings/base.py AUTHENTICATION_BACKENDS now uses it in place of
  allauth.account.auth_backends.AuthenticationBackend (ModelBackend stays first).
- Tests: secondary verified email fails authenticate() and the login form; the
  primary email still logs in. Users suite: 63 passed.

Claim record and password persistence (confirmed, no change needed):
- MemberMailbox is the claim record: address, local_part, stalwart_id (Stalwart
  principal id), status, provisioned_at. Its existence plus stalwart_id is the
  flag that we provisioned an unused dtac.io address.
- MemberMailbox.password_encrypted stores the Fernet-encrypted password, so it
  can be displayed repeatedly on multiple devices or shared (not single-view).

Also: the profile email-add form rejects @dtac.io addresses (claim a mailbox
instead). The QR for the mailbox is now shown inline in the profile card.

## Follow-up: Stalwart API auth header (401)

Symptom: mailbox claim returned 401 Unauthorized. Cause: STALWART_API_KEY is
api_<urlsafe-base64(name:secret)> (decoded name is 16 chars, dtac_solvire_api),
but the client sent the whole api_... string as the Basic credential.

Fix: stalwart.auth_header now normalises the key - strip an api_ prefix,
urlsafe-base64-decode to name:secret, then base64-encode for HTTP Basic. It also
accepts a plain name:secret value or an already-encoded token.

Tests: auth header decodes an api_ token and accepts name:secret. A structural
check against the real key shows the header decodes to name:secret (16-char
name). Users suite: 65 passed.

## Follow-up: Stalwart create response shape

After the auth fix the claim reached Stalwart (no more 401) but the create reply
had no `data` key, so create_mailbox raised "Stalwart returned no principal id".

- stalwart.extract_principal_id now accepts data (id), id, nested data.id, or a
  single-item list.
- On an unrecognised shape, the error now includes the status and the first 300
  chars of the raw body so the real reply is visible in the log.
- Tests: data id, plain id, and unknown-shape raises. Users suite: 68 passed.

Note: the earlier 2xx attempt may have created solvire@dtac.io on the server
before the id could be read. Check the Stalwart admin before retrying; if it
exists, delete or attach it rather than creating a duplicate.

## Follow-up: Stalwart duplicate handling and pre-check

The create reply was HTTP 200 with {"error":"fieldAlreadyExists","field":"name",
"value":"solvire"}: Stalwart 0.15 reports errors in the body, not the status, and
the earlier attempt had already created solvire on the server.

- stalwart.StalwartError now carries an optional code; _body_error parses the
  {"error": ...} body on create and delete.
- find_principal(local_part) lists /api/principal and matches by name or email;
  returns None on absence or on lookup failure.
- MailboxClaimView pre-checks find_principal and blocks with "already exists on
  the mail server"; it also maps a fieldAlreadyExists create error to the same
  message. Generic failures still show the retry message.
- Tests: duplicate code, find_principal hit/miss, claim blocked by an existing
  principal. Users suite: 72 passed.

Operational: the orphan solvire principal (created by the earlier 2xx attempt)
must be deleted in the Stalwart admin before solvire@dtac.io can be claimed.

## Follow-up: principal name is server-global

Root cause of fieldAlreadyExists: Stalwart principal names are unique across the
whole server. "solvire" was already taken by solvire@kidecon.me, so creating a
principal named "solvire" for dtac.io collided (the admin did not show it because
it is a kidecon.me account).

- Principal names are now domain-scoped via STALWART_PRINCIPAL_NAME_FORMAT
  (default {local}@{domain}), so create_mailbox sends name "solvire@dtac.io".
- find_principal matches on the dtac.io email (and the scoped name) only, never
  the bare local part, so another domain's "solvire" no longer blocks the claim.
- New read-only command: manage.py stalwart_principals (lists id/name/type/
  emails) for diagnosis.
- Tests: cross-domain ignore, scoped name, plus the existing set. Users suite:
  74 passed.

Note: if Stalwart rejects @ in the name, set STALWART_PRINCIPAL_NAME_FORMAT to
{local}.{domain}; no code change. Member login stays the email address.

## Follow-up: mailbox display name

The Stalwart principal description was the ugly "fartemis member mailbox for
<address>". create_mailbox now takes display_name and uses the member's full
name as the description (falling back to the address). The claim view passes
user.get_full_name() or username. The principal name stays the domain-scoped
login. Tests: display name and fallback. Users suite: 76 passed.

## Follow-up: where email data lives, and MemberMailbox admin

Three separate places, which is the source of confusion:
- allauth EmailAddress (admin /admin/account/emailaddress/) holds login and
  verification emails: the primary registration email plus any secondary ones.
  No password. Login is restricted to the primary email.
- MemberMailbox (users app) holds the claimed dtac.io mailbox: address,
  local_part, stalwart_id, password_encrypted, status, provisioned_at. It is now
  registered in the admin (MemberMailboxAdmin) with a staff deprovision action
  that calls stalwart.delete_mailbox and marks the row disabled.
- SMTP/IMAP/Stalwart server settings (EMAIL_*, MAIL_IMAP_*, MAIL_SMTP_*,
  STALWART_*) come from .env, not the DB.

Tests: admin deprovision action. Users suite: 77 passed.

## Follow-up: scannable mailbox QR

The QR encoded plain text, so phone cameras reported "no usable data found".
Now the QR encodes a URL to a token-protected setup endpoint:
- MailboxQrView builds a signed 1h token (salt mailbox-setup) and encodes the
  absolute setup URL.
- MailboxSetupView (no login; token-gated) returns an Apple mail profile
  (application/x-apple-aspen-config) for iPhone/iPad/Mac user agents, and a
  settings page for everything else; Cache-Control no-store.
- Templates: users/mailbox_setup.mobileconfig, users/mailbox_setup.html.
Tests: iOS mobileconfig, HTML fallback, bad token 404. Users suite: 80 passed.

Caveat: the QR URL uses the request host, so it only works when the phone can
reach that host (the deployed site). On localhost the phone cannot reach it.

## Follow-up: account area with left navigation

Split the crowded account page into a GitHub-style account area with a left nav
rail (Profile, Email addresses, dtac.io mailbox, Security, Companies).
- users/account_base.html: two-column layout with the nav rail and a content
  block; users/account_nav.html renders the items with an active state.
- Section templates under users/account/: profile, emails, mailbox, security,
  companies.
- Views: UserProfileView now renders users/account/profile.html; new
  AccountEmailView, AccountMailboxView, AccountSecurityView,
  AccountCompaniesView (all login required). URLs under users:account_*.
- Mailbox QR is back behind a "Show setup QR code" collapse.
- Security page links to allauth password change and MFA.
Tests: account pages render, require login, and mailbox content moved to the
mailbox page. Users suite: 82 passed.

Unused now: fartemis/templates/users/user_profile.html (superseded by
users/account/profile.html); list for the operator to remove.

## Follow-up: removed the Companies account section

Companies is deferred (could be thousands of entities; the job-market tools will
get their own interface). Removed the Companies nav item, AccountCompaniesView,
the account_companies URL, and its tests. The account nav is now Profile, Email
addresses, dtac.io mailbox, Security. Users suite: 82 passed.

Unused templates to remove:
- fartemis/templates/users/user_profile.html
- fartemis/templates/users/account/companies.html

## Follow-up: /review uncommitted - fixed the WARNING findings

1. Username length (forms.py): USERNAME_RE now requires 3-32 chars
   (`^[a-z0-9][a-z0-9._-]{1,30}[a-z0-9]$`), so 1- and 2-char names are rejected
   as the message says.
2. Unbounded principal list: removed the find_principal pre-check from
   MailboxClaimView and deleted stalwart.find_principal; the create-time
   fieldAlreadyExists error already gives the "already exists" message, so no
   full principal listing happens on the claim path.
3. Non-atomic claim (views.py): the MemberMailbox insert is wrapped in
   transaction.atomic and, on DatabaseError, the just-created principal is
   deleted (best effort) so a partial failure cannot orphan a remote mailbox.
4. Setup-token exposure (views.py): the mailbox setup token TTL is 900s instead
   of 3600s, and AccountMailboxView now sends Cache-Control: no-store (the setup
   view already did). Single-use was not applied because the same QR must work
   for multiple devices, which the operator asked for.

Tests updated: dropped find_principal and the pre-check test, added 1-char
username rejection and a DB-error rollback test. Users suite: 79 passed;
manage.py check clean; changed files ruff-clean for the touched code.

Not fixed (suggestions only): the AUTHENTICATION_BACKENDS rollout note, the
_mail_client_context duplication, the template SSL duplication, and the two
unused templates.