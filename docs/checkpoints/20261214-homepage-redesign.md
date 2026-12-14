# DTAC.io homepage redesign

Date: 2026-12-14
Repo: dtac_fartemis/fartemis

## Goal

Redesign the dtac.io home page as a top-tier design-firm site and surface the
applied AI, video and agent work. Elevate mallow, kidecon and the new Lexor
project. Use mallow tooling to generate hero video from the quantum machine
image.

## What changed

- `fartemis/templates/base.html`
  - New editorial sticky header, navigation and multi-column footer.
  - Loads `css/design.css`; adds `extra_head` and `extra_js` blocks and a
    `body_class` block.
- `fartemis/templates/pages/home.html`
  - Full rewrite: hero with autoplay quantum loop, capability marquee,
    selected work cards for mallow, kidecon and Lexor, six capability rows,
    four-step approach, track record section and contact form panel.
  - Keeps the existing HTMX contact form partial and `contact_form` context.
- `fartemis/static/css/design.css`
  - Global type stack, color tokens, header/footer styles.
- `fartemis/static/css/home.css`
  - Home page layout, cards, CSS motion, reveal animation and responsive
    rules. Respects `prefers-reduced-motion`.
- `fartemis/static/js/home.js`
  - IntersectionObserver reveal and video play/pause gating.
- `fartemis/users/forms.py`
  - Added AI Video, AI Agents and Regulated AI choices to the contact form.
- `fartemis/users/views.py`
  - Updated `page_title` context to Applied AI Product Studio.

## Video and assets

Generated with mallow harness in the mallow repo:

- Model: `wan-video/wan-2.2-i2v-fast`, 81 frames, 16 fps, 720p, interpolated
  to 30 fps, seed 17.
- Input: `quantum_01.png` from dtac static images.
- Result: 960x960, 5.07 s clip; converted to a 9.93 s ping-pong loop.
- Output: `fartemis/static/video/quantum-loop.mp4` (1.7 MB).
- Poster: `fartemis/static/images/quantum-poster.jpg`.
- Cost/time log: `mallow/tmp/dtac-hero/cost-time-log.md` (about USD 0.15).
- Copied mallow sample ad cut: `fartemis/static/video/ai-song-ad.mp4` and
  `fartemis/static/images/ai-song-ad.jpg` for the mallow card.

## Verification

- ASCII check clean for all edited/created files.
- `git status` shows expected modified and new files.
- Django render check could not run: repo `.venv` is the tools-only
  environment without Django or django-environ. Run the normal app
  environment to verify the live page.
- Still TODO: verify in browser, run project lint/typecheck from the app
  environment, and build the mallow/kidecon/Lexor case study pages next.

## Rollback note (same day)

Operator rejected the full redesign as too noisy and too far from the original
palette and structure. Rolled back base.html, home.html, forms.py and views.py
to the original site. The only remaining page change is the hero image swapped
for the quantum loop video with its poster. New design files remain untracked
and unused, pending operator removal.

## Hero integration pass

Kept the original page and original hero copy. Replaced only the hero visual:
the quantum loop now sits on a matching dark navy/teal gradient with a warm
radial glow, screen blending and a radial mask so the dark frame dissolves into
the page instead of reading as a pasted video card. Added a restrained context
row under the loop (live dot, "Quantum machine", "Live loop generated with
mallow") linking to the Case Studies page. Main CSS holds the hero styles only.


