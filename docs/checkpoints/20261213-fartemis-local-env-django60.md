# 20261213 - Fartemis local env, Django 6.0 upgrade, container DB

Date: 2026-12-13.

## Context

Resuming the resurrection. Goal for this session: get the local `env/` built
and decide the Django version, after the requirements conflict blocked setup.

## Findings

- `requirements/local.txt` failed to resolve: `django-stubs[compatible-mypy]==5.1.3`
  vs `djangorestframework-stubs==3.16.0` (needs `django-stubs>=5.2.0`).
- Django 6.1 is not installable: `django-celery-beat` 2.9.0 (latest) declares
  `Django<6.1`. Django 6.0.11 resolves cleanly.
- The only fartemis DB dump is `fartemis-20260923-2214.sql.gz` (2026-09-23,
  SCHEMA only: 54 CREATE TABLE, 0 INSERT). Identical local and on the NAS.
- `.env` is not in the repo. Two live copies exist: NAS `fartemis/.env.live`
  (2026-09-23) and inside `backups/dtac.io-backup-20261123.tar.gz` as
  `dtac.io/source/.env` (2026-11-23, freshest; from retired prod
  44.236.249.144). Agents never read/copy these.
- Host runs PostgreSQL 18.7 (cluster 18/main, :5432). Databases: insignia,
  kidecon, kidecon_hub, test_kidecon. NO `fartemis` database.
- `insignia` (the reference product) is Django 6.0.3 on a host `env/` venv
  (Python 3.12.16) talking to the host Postgres, using a binary DB driver
  (`psycopg2-binary`) to avoid compiling.

## Decisions (operator)

- Target Django 6.0.11 (6.1 blocked by celery-beat).
- Run the app from the host `env/` venv.
- Provide the DB as a CONTAINER (not the host Postgres).
- Install `libpq-dev` on the host and keep `psycopg[c]`.
- Operator extracts `.env` from the retirement tarball.

## Changes made

- `requirements/base.txt`: `django==6.0.11`, `django-celery-beat==2.9.0`.
- `requirements/local.txt`: `django-stubs[compatible-mypy]==6.0.9`,
  `djangorestframework-stubs==3.17.0`, `psycopg[c]==3.2.13`.
- `requirements/production.txt`: `psycopg[c]==3.2.13`.
  (psycopg 3.2.7 would not compile against PostgreSQL 18 headers; 3.2.13 does.)
- `docker-compose.db.yml`: standalone Postgres 18 container, host port 5433,
  volume `fartemis_pgdata`.
- `README.md`: Backups section; database section rewritten for the container.
- `HANDOFF.md`: section 3 DB bullet and section 7 checklist updated.
- `docs/backups.md`: new backup inventory/retention/restore doc.

## Verification

- `env/bin/pip install -r requirements/local.txt` -> INSTALL_OK (232 packages).
- `env/bin/python -c "import django"` -> 6.0.11; psycopg 3.2.13.
- `docker compose -f docker-compose.db.yml config` validates.

## Blockers hit and resolved

1. `pg_config.h` missing -> installed `libpq-dev` (PG18 headers).
2. `psycopg-c 3.2.7` build error against PG18 headers
   (`UINT64CONST` not constant) -> bumped to 3.2.13.

## Open items

- Operator: extract `.env` from the tarball and set `DATABASE_URL` to the
  container (`postgres://fartemis:fartemis@127.0.0.1:5433/fartemis`).
- Start the container: `docker compose -f docker-compose.db.yml up -d`.
- Optional: restore the schema-only dump, then migrate.
- Note: pip warned `sphinx==8.3.0` is a yanked "Bad release" (installed anyway).
- Nothing committed.

## Not done / boundaries respected

- No `.env` read, copied, or created.
- No DB created, no migrate, no restore, no service started.
- No file deleted; purge candidates are listed in `docs/backups.md` only.

## Addendum 2026-12-14 - live DB inspection on node00

Read-only inspection of the running deployment on the homelab k3s node.

- Access: `ssh node00` (LAN `192.168.0.100`, inside the firewall), then
  `sudo k3s kubectl` (kubeconfig is root-only). Read-only commands only.
- Pods: `default/fartemis-64cdf5f985-khdmq` (web, 81d) and
  `default/fartemis-db-64844b8694-hkbgp` (DB, 81d). Images
  `ghcr.io/solvire/fartemis:0.1.1`; DB `postgres:16-alpine` (PG 16.15),
  PVC `fartemis-db-pvc` (10Gi).
- Database `fartemis`: 11 MB, 54 tables, 85 migrations.
- Data: `users_user` = 1, `auth_permission` = 196, `django_migrations` = 85;
  every application table (jobboards_*, companies_*, social_*) = 0 rows. The
  live site is the info site with no crawled data.
- Migration state matches repo HEAD exactly: companies 0005, jobboards
  0007_alter_job_url, social 0002, users 0006_article. No drift.
- Conclusion: no dump restore is needed for local dev; a fresh container DB +
  `manage.py migrate` reproduces the live schema.

### Security finding (critical)

`homelab-manifests-backup/apps/fartemis/secret.yaml` holds PLAINTEXT live
secrets (prod DB password, DJANGO_SECRET_KEY, GitHub PAT, LinkedIn, OpenAI,
Anthropic, DeepSeek, Tavily, Zyte, Sentry, LangSmith, SMTP, AWS bucket,
Bluesky). This violates that repo's own README ("Secrets are NOT in this
repo"). If committed/pushed to `git@github.com:solvire/homelab-manifests.git`,
the values are in git history and must be rotated and purged. Values are not
reproduced here. Operator action required.

## Addendum 2026-12-14 - .env created

- Operator ran `ssh node00 'sudo /usr/local/bin/k3s kubectl ... get secret
  fartemis-secrets -o yaml'` into `tmp/secrets.tmp`.
- Added `scripts/make_env_from_secret.py`: maps the Secret keys to settings
  names, forces local dev values, rewrites DATABASE_URL to the local container
  (127.0.0.1:5433). Operator runs it; agents never write `.env`.
- Operator generated `.env` (35 keys, mode 0600).
- `env/bin/python manage.py check` -> "System check identified no issues".
- `tmp/` is gitignored, so `secrets.tmp` is not committed (operator to remove).
- README: added "Secrets and .env" note (ignore status + node00 command).

## Addendum 2026-12-14 - dtac.io cutover (GitOps) + 0.1.3

- Registered `fartemis` as an ArgoCD Application (homelab-manifests
  `applications.yaml` + `apps/fartemis/`). It now deploys like mallow/kidecon:
  an image-tag bump in `apps/fartemis` is the deploy.
- Fixed `apps/fartemis/migrate-job.yaml` (never worked): apiVersion
  `apps/v1` -> `batch/v1`, dropped the invalid `spec.selector`, added
  `restartPolicy: Never`, and made it a PreSync hook
  (`argocd.argoproj.io/hook` + `hook-delete-policy: BeforeHookCreation`).
- Outage root cause: the `0.1.2` image baked in the local `.env` (the old
  `.dockerignore` did not exclude it). `config/wsgi.py` calls
  `env.read_env(..., overwrite=True)`, so the container loaded
  `DJANGO_SETTINGS_MODULE=config.settings.local` -> `debug_toolbar` missing ->
  crash-loop. `0.1.1` predated the `.env`.
- Fix: `.dockerignore` now excludes `env/`, `.venv/`, `.env*`,
  `staticfiles/`, etc. (build context 794 MB -> 23 MB); cut clean `0.1.3`
  via `make release`.
- Result: `dtac.io` 200; `/users/contact/` live with the Calendly link;
  ArgoCD Synced/Healthy; migrate Job Complete.
- Follow-ups: prune bloated `0.1.1`/`0.1.2` from GHCR; note ArgoCD can get
  stuck retrying a failed sync revision (reset the Application to clear).

## Addendum 2026-12-14 - local DB container up + migrated

- `docker compose -f docker-compose.db.yml up -d`. First start crash-looped:
  the postgres:18 image needs the volume at `/var/lib/postgresql` (not
  `/var/lib/postgresql/data`). Fixed the compose file; recreated; healthy on
  host port 5433.
- `env/bin/python manage.py migrate` applied all migrations.
- Verified: `migrate --check` clean; local DB = 54 tables, 85 migrations, 0
  users (matches the live schema; live had 1 user).
- Local stack is now working: env/ (Django 6.0.11) + .env + container Postgres.

## Addendum 2026-12-14 - prod data pulled into local DB

- Operator approved loading production data locally.
- Read-only `pg_dump` from the live pod:
  `ssh node00 'sudo /usr/local/bin/k3s kubectl exec -n default deploy/fartemis-db -- pg_dump -U fartemis -d fartemis --no-owner --no-privileges'`
  -> `tmp/fartemis-prod-20261214.sql.gz` (PG 16.15; 54 CREATE TABLE, 140 KB
  uncompressed; identical size to the 2026-09-23 dump, so prod is unchanged).
- Recreated the local dev DB (DROP/CREATE `fartemis`, operator-approved) and
  restored the dump.
- Verified: 54 tables, 85 migrations, 1 user, 196 auth_permission; matches
  production; `manage.py migrate --check` clean.



