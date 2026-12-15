# Headless browser testing

Browser tests are first-class: they drive the real UI the way an operator
does - load the landing page, fill the contact form, sign in - and assert
what the operator sees. They run headless Chromium (Playwright) against the
actual Django server, templates, CSS, and JavaScript, so a broken UI fails a
test, not an operator's patience. The pattern is the one built on the mallow
platform.

## How to run

```
make test-browser
env/bin/python -m pytest tests/browser -v --tb=short
```

`make test` runs the whole suite in parallel (pytest-xdist, `-n auto`; set
`PYTEST_WORKERS=0` for a serial run). `make test-browser` is serial on
purpose, so a failing UI flow reads cleanly.

Setup, once: `env/bin/pip install playwright`, then
`env/bin/playwright install chromium`. If Playwright or Chromium is missing
the tests SKIP (marked `browser:` in `pyproject.toml`) instead of failing, so
the plain suite stays green on machines without a browser.

## How it works

`tests/browser/conftest.py` builds the stack:

1. **Server**: pytest-django's `live_server` runs the real Django app in a
   background thread on a free local port. Static files are served by
   `StaticFilesHandler`, so `{% static %}` assets load.
2. **Database**: the `ui_server` fixture requests `transactional_db`, so the
   test commits for real and the server thread (a separate connection) sees
   the rows. This is the throwaway test database from
   `config.settings.test`; never the dev or live database.
3. **Browser**: Playwright Chromium, one fresh page per test, with console
   and page errors collected; a test fails if our own JavaScript throws.

External transports (Zyte, LinkedIn, Bluesky, LLM providers) are patched in
the test process; because the server runs in that same process, the patch
applies to the served app too, so the flow is deterministic and free.

## Writing a test

Subclass nothing; use the two fixtures:

```python
def test_contact_form_shows_success(ui_server, browser_page):
    page = browser_page
    page.goto(f"{ui_server.base_url}/")
    page.fill('input[name="first_name"]', "Ada")
    page.get_by_role("button", name="Request Consultation").click()
    expect(page.locator("#contact-form-response")).to_be_visible()
    assert page.errors == []
```

Conventions:

- Assert against what the operator sees: locators on real classes and roles,
  never on internal state.
- `page.errors` collects our own console and page errors (same-origin only;
  see below). End tests with `assert page.errors == []` when the flow should
  be clean.
- Seed accounts and files from the test; never real credentials, never `.env`.

## Assets must be self-contained

The UI must not depend on a third-party CDN to render or to run. `base.html`
currently pulls htmx, Bootstrap, and Google Analytics from remote hosts, and
the contact page pulls the Calendly widget. Offline that is console noise and
a broken flow.

- Vendor front-end libraries under `fartemis/static/vendor/` and reference
  them with `{% static %}`, the way mallow does.
- Gate analytics and other third-party tags to production only.
- Until an asset is vendored, `browser_page` ignores console errors whose
  location is not our own origin, so CDN failures do not mask our own
  JavaScript errors. Once assets are local, tighten the fixture to fail on
  every console error.
