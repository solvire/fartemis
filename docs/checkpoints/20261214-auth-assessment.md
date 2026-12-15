# 2026-12-14 - Authentication / login assessment

Read-only audit of the auth surface. No code or config changed. Social login is
scaffolded but not operational; the user account pages have pre-existing bugs
from the cookiecutter User model being altered (no `username`, no `name`).

## Scope read

- config/settings/{base,local,production,test}.py
- config/urls.py, config/api_router.py
- fartemis/users/{models,adapters,forms,views,urls,admin,managers,context_processors}.py
- fartemis/users/api/{views,serializers}.py
- fartemis/templates/{base,base_orig}.html, allauth layout overrides
- requirements/base.txt, installed allauth 65.7.0 defaults
- .env key NAMES only via `python -m tools.env show` (32 keys)

## Stack

- Django 6.0.11, django-allauth[mfa] 65.7.0, DRF 3.16.
- Custom user: `fartemis.users.models.User`, UUID PK, email is USERNAME_FIELD,
  no username, no `name` field (base.py:150, models.py:31-47,80).
- Session auth via allauth; DRF uses Session + Token auth (base.py:395-402).
- Password hashing: Argon2 first, then PBKDF2 family (base.py:159-165).
- Password validators: similarity, min length, common, numeric (base.py:167-174).
- Admin login is NOT forced through allauth by default
  (DJANGO_ADMIN_FORCE_ALLAUTH default False, base.py:294; admin.py:16-20).

## What works

- Password login at /accounts/login/ (allauth.urls included at config/urls.py:27,
  LOGIN_URL="account_login", base.py:154).
- Signup by email + password only, username disabled
  (ACCOUNT_LOGIN_METHODS, ACCOUNT_SIGNUP_FIELDS, base.py:366-376).
- Email verification is mandatory (base.py:378).
- Custom adapters gate registration on ACCOUNT_ALLOW_REGISTRATION
  (base.py:364, adapters.py:16-27).
- Argon2 password hashing and the four stock validators.
- Production cookies/HSTS/SSL settings are present (production.py:46-72).
- MFA app is installed (base.py:116). allauth 65.7 defaults allow recovery codes
  and TOTP; passkeys are off (MFA SUPPORTED_TYPES default). No MFA_* policy is
  set, so MFA is opt-in per user and not enforced.
- allauth default login-rate limiting applies (login_failed 10/m/ip plus
  5 attempts / 300s per key).

## Broken / not surfaced

1. Login has no entry point in the live UI. `fartemis/templates/base.html`
   navbar (lines 32-61) has only Expertise / Projects / "Let's Talk". The
   Sign In / Sign Up links exist only in the unused `base_orig.html`
   (lines 90-102). Login is reachable only by typing /accounts/login/ or by
   being redirected from a protected page.
2. User detail URL uses an int converter on a UUID PK:
   `users/urls.py:17` `<int:pk>/`, while `User.id` is UUID
   (models.py:31). `<int:pk>` cannot match a UUID. `UserDetailView` also uses
   `slug_field="id"` with `slug_url_kwarg="id"` (views.py:63-69) but the URL
   passes `pk`. Detail pages are unreachable and `User.get_absolute_url()`
   (models.py:85-92) raises NoReverseMatch.
3. `UserUpdateView.fields = ["name"]` (views.py:74) but User has no `name`
   field. The update view fails when the form is built.
4. User templates render `object.name` / `user.name`
   (templates/users/user_detail.html:8,19; user_form.html:8,16), which is not
   a model field.
5. `UserSerializer` declares fields ["name", "url"] (api/serializers.py:9) for
   a model with no `name`; DRF will raise ImproperlyConfigured when the
   serializer is built, breaking the users API endpoint.
6. `UserViewSet.get_queryset` asserts `isinstance(self.request.user.id, int)`
   (api/views.py:20) but the PK is a UUID, so any authenticated call trips the
   assert.
7. Test factory sets `name = Faker("name")` (tests/factories.py:12), which does
   not map to the model.
8. `fartemis.users.signals` does not exist; apps.py import is suppressed
   (apps.py:12-14), so no allauth signal wiring. Harmless but worth knowing.

## Social login status

Not operational. It is scaffolded, not configured:

- `allauth.socialaccount` is installed (base.py:117) and `allauth.urls` is
  mounted (config/urls.py:27), so /accounts/ social routes exist.
- NO provider app is in INSTALLED_APPS (base.py:111-123 has no
  `allauth.socialaccount.providers.*`). Without provider apps, no login
  buttons render and no OAuth callback is served.
- No `SOCIALACCOUNT_PROVIDERS` and no OAuth client id/secret keys anywhere.
  `.env` has 32 keys and none are a social provider client (Google, GitHub,
  LinkedIn, Apple, Microsoft, etc.).
- Custom social adapter and form are wired (base.py:384-386) but
  `SocialAccountAdapter.populate_user` reads and writes `user.name`
  (adapters.py:41-47). User has no `name`, so a social signup would raise
  AttributeError even after providers were enabled.
- `SocialAccountAdapter.is_open_for_signup` returns True (adapters.py:21-27),
  so once enabled social registration would be open.

To make social login work:

1. Pick provider(s): Google, GitHub, LinkedIn OAuth2, or Microsoft are the
   natural fits for this app. LinkedIn OAuth2 is a separate thing from the
   LinkedIn crawler credentials already in .env.
2. Add the provider app(s) to INSTALLED_APPS, e.g.
   `allauth.socialaccount.providers.google` and
   `allauth.socialaccount.providers.github`.
3. Add `SOCIALACCOUNT_PROVIDERS` reading client id/secret from `os.environ`
   (operator writes .env; agents must not). Or create SocialApp rows in admin.
4. Register callback URLs with each provider:
   `https://<live-host>/accounts/<provider>/login/callback/`.
5. Fix the adapter: map OAuth name to first_name/last_name (or add a real
   `name` field/property) instead of `user.name`.
6. Decide policy: SOCIALACCOUNT_AUTO_SIGNUP, whether social signup is open,
   and whether verified provider email can auto-connect to an existing account.
7. Surface it: add Sign In / Sign Up to `base.html` nav and a logged-in user
   menu, then rely on allauth's default login template to render provider
   buttons.
8. Set the django.contrib.sites Site row to the live host. The migration sets
   `fartemis.com` (contrib/sites/migrations/0003...:41-45) but the app is live
   at dtac.io; verification/reset email links use this domain.

## Security notes

- Open registration on prod: ACCOUNT_ALLOW_REGISTRATION defaults True
  (base.py:364) and is not in .env, so signup is enabled unless the live env
  sets DJANGO_ACCOUNT_ALLOW_REGISTRATION=False.
- Admin bypasses allauth: DJANGO_ADMIN_FORCE_ALLAUTH default False means the
  admin login does not go through allauth email verification or MFA. Set it
  True if you want admin behind the allauth flow.
- DRF `/api/auth-token/` is exposed (config/urls.py:75) with no throttle and
  permanent tokens (rest_framework.authtoken has no expiry). The serializer
  labels the field "username" even though login is by email; users must type
  their email there. Consider JWT or expiring tokens and DEFAULT_THROTTLE.
- No REST_FRAMEWORK DEFAULT_THROTTLE_CLASSES set (base.py:395-402).
- HSTS is 60s while SECURE_HSTS_PRELOAD=True and include-subdomains=True
  (production.py:60-67). Preload needs a much larger max-age; 60s will not be
  accepted and is inconsistent.
- local.py ships a hardcoded SECRET_KEY default (local.py:12-15). Dev only, but
  do not let it reach production settings.
- test.py uses MD5PasswordHasher (test.py:22). Fine for tests only.
- No MFA enforcement policy; MFA_* is unset. If admin or staff need MFA,
  set MFA_SUPPORTED_TYPES and require enrollment.

## Files to touch when enabling

- config/settings/base.py: INSTALLED_APPS provider apps, SOCIALACCOUNT_PROVIDERS,
  optional MFA_*/throttle settings.
- fartemis/users/adapters.py: populate_user name mapping; signup policy.
- fartemis/users/urls.py:15-17: fix `<int:pk>` to `<uuid:pk>` and the view
  kwargs.
- fartemis/users/views.py:72-86: fix update fields.
- fartemis/users/api/serializers.py and api/views.py: fix name/id.
- fartemis/templates/base.html:31-61: add Sign In / Sign Up / account menu.
- fartemis/templates/users/*.html: replace `.name` with first/last name.
- Operator: .env provider client ids/secrets; Site row domain to dtac.io.