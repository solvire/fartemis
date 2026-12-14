# Data Tactical  

## DTAC.io - Host for Fartemis Alpha

The gasseous ether from whence; the goddess agent of job hunting.

[![Built with Cookiecutter Django](https://img.shields.io/badge/built%20with-Cookiecutter%20Django-ff69b4.svg?logo=cookiecutter)](https://github.com/cookiecutter/cookiecutter-django/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

License: MIT

## Settings

Moved to [settings](https://cookiecutter-django.readthedocs.io/en/latest/1-getting-started/settings.html).

## Case Studies and Demos

Browse through some of the items we have chosen to showcase. Feedback or questions are welcome.

### 🧠 Therapy Session Analyzer

**AI-powered mental health documentation assistant**

Analyzes therapy sessions using NLP to identify CBT phases, therapeutic techniques, and conversation dynamics. This proof-of-concept demonstrates how AI can reduce documentation burden for mental health professionals while maintaining clinical standards and privacy.

[**→ View the Therapy Analyzer**](./scripts/nlp_case_study/)

**Key Features:**
- Speaker diarization (therapist vs. client identification)
- Automatic CBT phase classification
- Therapeutic technique detection
- Clinical quality metrics & visualizations
- 60-70% reduction in documentation time

**Technologies:** Python, AssemblyAI, pyannote.audio, Plotly, TextBlob


## Setup

### Local setup without docker on ubuntu


This is my flavor

Virtual env: 
    python3 -m venv env
    . env/bin/activate
    pip install -r requirements/local.txt

Or just `make setup` (see Development below).


### Set up the database

Local development uses the **host PostgreSQL cluster** (the same instance that
serves `insignia` and `kidecon`), so the database is captured by the central
backup script (`pg_backup.sh` runs `pg_dumpall` plus a per-database
`pg_dump`). No DB container is used.

Create the role and database once, as the postgres superuser:

    sudo -u postgres psql -c "CREATE ROLE fartemis WITH LOGIN PASSWORD 'your_secure_password' CREATEDB;"
    sudo -u postgres createdb -O fartemis fartemis

Then set the connection string in `.env` (operator-owned):

    DATABASE_URL=postgres://fartemis:<password>@127.0.0.1:5432/fartemis

Apply migrations with `make db-upgrade`.


### CSS - tailwind

I used the v0.dev service to create this template 

The below chat is the transcript of the actions

https://v0.dev/chat/dtac-software-development-landing-zZs3CsClWoK

Make sure to install tailwind if there are some discrepancies 

https://django-tailwind.readthedocs.io/en/latest/installation.html


## Development (Makefile)

Common tasks are wrapped in the `Makefile`. Run `make` (or `make help`) for the
list:

| Target | What it does |
|---|---|
| `make setup` | Create `env/`, install `requirements/local.txt`, report `.env` keys |
| `make env-check` | List `.env` key names (no values) |
| `make check` | Django system checks |
| `make db-status` | Show migration status |
| `make db-upgrade` | Apply migrations |
| `make ui` | Start the dev server at `127.0.0.1:8000` (runs `check` + `db-upgrade` first) |
| `make test` | Run the test suite |
| `make lint` / `make format` | Ruff |
| `make secrets` | Scan the tree for secrets |
| `make compose-up` / `make compose-down` | Optional cookiecutter docker stack |

Variables: `VENV` (default `env`), `HOST`/`PORT` (default `127.0.0.1:8000`).

## Basic Commands

### Pulling Jobs from LinkedIn

There is a command for pulling in jobs from linkedin. Below should get the data coming in. It will be stored in the FeedItem table. 

    ./manage.py linkedin_jobs --keywords "Python Engineer" --location "San Francisco"

### Find the geo_id from LinkedIn

Sometimes you will need or want to find the geo_id of the location. There is a search tool that will scrape the screen and pull that information out. 


    ./manage.py linkedin_geo_finder "Raleigh"

1. Raleigh, North Carolina, United States
   GeoID: 100197101
   Type: GEO

2. Raleigh-Durham-Chapel Hill Area
   GeoID: 90000664
   Type: GEO

... cont. 



### Setting Up Your Users

- To create a **normal user account**, just go to Sign Up and fill out the form. Once you submit it, you'll see a "Verify Your E-mail Address" page. Go to your console to see a simulated email verification message. Copy the link into your browser. Now the user's email should be verified and ready to go.

- To create a **superuser account**, use this command:

      $ python manage.py createsuperuser

For convenience, you can keep your normal user logged in on Chrome and your superuser logged in on Firefox (or similar), so that you can see how the site behaves for both kinds of users.

### Type checks

Running type checks with mypy:

    $ mypy fartemis

### Test coverage

To run the tests, check your test coverage, and generate an HTML coverage report:

    $ coverage run -m pytest
    $ coverage html
    $ open htmlcov/index.html

#### Running tests with pytest

    $ pytest

### Live reloading and Sass CSS compilation

Moved to [Live reloading and SASS compilation](https://cookiecutter-django.readthedocs.io/en/latest/2-local-development/developing-locally.html#using-webpack-or-gulp).

### Celery

This app comes with Celery.

To run a celery worker:

```bash
cd fartemis
celery -A config.celery_app worker -l info
```

Please note: For Celery's import magic to work, it is important _where_ the celery commands are run. If you are in the same folder with _manage.py_, you should be right.

To run [periodic tasks](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html), you'll need to start the celery beat scheduler service. You can start it as a standalone process:

```bash
cd fartemis
celery -A config.celery_app beat
```

or you can embed the beat service inside a worker with the `-B` option (not recommended for production use):

```bash
cd fartemis
celery -A config.celery_app worker -B -l info
```

### Sentry

Sentry is an error logging aggregator service. You can sign up for a free account at <https://sentry.io/signup/?code=cookiecutter> or download and host it yourself.
The system is set up with reasonable defaults, including 404 logging and integration with the WSGI application.

You must set the DSN url in production.

## Backups

What must be backed up, where the existing backups live, and what is safe to
purge. Full detail and restore steps: [docs/backups.md](./docs/backups.md).

Back up:

- **Source code** - the git repo, remote `git@github.com:solvire/fartemis.git`,
  plus the NAS mirror at
  `/media/master-store/Master_Documents/projects/dtac_fartemis/fartemis/`.
- **Secrets** - the repo-root `.env` (operator-owned; gitignored). Never commit
  it. A live copy also lives on the current host `44.242.82.136`.
- **Database** - Postgres role/db `fartemis`, dumped as
  `fartemis-<YYYYMMDD-HHMM>.sql.gz`.
- **Media** - `fartemis/media/` (uploads; gitignored).
- **Runtime data** - `data/jobs*` (gitignored) if populated.

Do not back up (regenerable): `env/`, `.venv/`, `staticfiles/`, redis.

Current known backups:

- Local: `/home/solvire/Documents/projects/dtac_fartemis/fartemis-20260923-2214.sql.gz`
  (2026-09-23, schema only, no rows).
- NAS: `/media/master-store/Master_Documents/projects/dtac_fartemis/`
  - `fartemis-20260923-2214.sql.gz` (identical to the local copy).
  - `backups/dtac.io-backup-20261123.tar.gz` (2026-11-23, 85 MB, full source
    tree including `.env`; from the retired prod host `44.236.249.144`).

Retention: the retirement archive and its `backups/README.md` say it should be
deleted once the app is verified on the new host and it holds live secrets, so
extract `.env` first, then it becomes a purge candidate. Agents never delete
files; the operator removes them. See `docs/backups.md` for the full list.

## Secrets and .env

`.env` is operator-owned and never committed. Ignore status (verified
2026-12-14):

- This repo: `.gitignore` excludes `.env` and `.env.live`; nothing secret is
  tracked. Caveat: `.envs/*` is ignored but `!.envs/.local/` re-includes that
  directory, so files inside `.envs/.local/` (for example `.django`,
  `.postgres`) are not ignored. `.envs/` is currently absent.
- Homelab manifests repo (`git@github.com:solvire/homelab-manifests.git`):
  `.gitignore` excludes `apps/*/secret.yaml`; those files are untracked and
  have never been committed. Caveat: the pattern is narrow (one directory
  deep, one filename), so `secret.yml`, `secrets.yaml`, or deeper paths are
  not covered.

Agents must never create or edit `.env` (see `AGENTS.md`). To rebuild it from
the live deployment, the operator reads the k8s Secret and writes `.env`. The
cluster lives on node00 (LAN `192.168.0.100`); `k3s` is only there
(`/usr/local/bin/k3s`), so run it on node00:

    ssh node00 'sudo /usr/local/bin/k3s kubectl -n default get secret fartemis-secrets -o yaml'

Map the secret keys to the settings names in `config/settings/base.py`, and
point the database at the local container (not the in-cluster host):

    DJANGO_SETTINGS_MODULE=config.settings.local
    DATABASE_URL=postgres://fartemis:<db_password>@127.0.0.1:5433/fartemis
    USE_DOCKER=no

The live `database_url` uses host `fartemis-db:5432`; change it to
`127.0.0.1:5433` for local development.

## Deployment

The following details how to deploy this application.

### Docker

See detailed [cookiecutter-django Docker documentation](https://cookiecutter-django.readthedocs.io/en/latest/3-deployment/deployment-with-docker.html).

