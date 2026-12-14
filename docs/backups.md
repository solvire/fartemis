# Backups and retention (fartemis / dtac.io)

Operational record of what to back up for this project, where the existing
backups live, their integrity, and what is safe to purge.

Agents do not delete files in this repo (see `AGENTS.md`). "Purge" entries below
are candidates for the OPERATOR to remove; they are listed, not deleted.

Last reviewed: 2026-12-13.

## 1. What must be backed up

| Item | Path | In git? | Regenerable? | Back up? |
|---|---|---|---|---|
| Source code | repo root | yes | no | yes (git remote + NAS mirror) |
| Secrets | repo-root `.env` | NO (gitignored) | no | YES - operator only, keep secure |
| Legacy secrets | `.env.live`, `.envs/*` | NO (gitignored) | no | yes until superseded |
| Database | Postgres db `fartemis` (local dev: container `fartemis_postgres`, volume `fartemis_pgdata`) | no | no | YES - `pg_dump` |
| Media / uploads | `fartemis/media/` | NO (gitignored) | no | YES |
| Runtime data | `data/jobs*` | NO (gitignored) | no | yes if populated |
| Static files | `staticfiles/` | NO (gitignored) | yes (`collectstatic`) | no |
| Python envs | `env/`, `.venv/` | NO (gitignored) | yes (pip install) | no |
| Redis data | redis volume | no | yes (cache/broker) | no |

Dump naming convention: `fartemis-<YYYYMMDD-HHMM>.sql.gz`.

## 2. Where backups live

- Local box (wormhole): `/home/solvire/Documents/projects/dtac_fartemis/`
  - `fartemis/` is the working repo; the `.sql.gz` dump sits beside it.
- NAS (master store): `/media/master-store/Master_Documents/projects/dtac_fartemis/`
  - Mirrors the local layout, plus `backups/`, `design/`, `extra_source.zip`,
    `loom_video_ai_strategy.mp4`.
- Production:
  - `44.236.249.144` - RETIRED (old host; on-host tree removed).
  - `44.242.82.136` - host serving `dtac.io`.
  - Homelab k3s (M720q, LAN `node00` = `192.168.0.100`): pod
    `default/fartemis-db` (Postgres 16.15), PVC `fartemis-db-pvc` (10Gi).
    Inspected read-only on 2026-12-14: 54 tables, 85 migrations, 1 user, no
    application rows (schema-current, empty). The web pod is `default/fartemis`.
  - A live `.env` should exist on the current host; retrieve it via the operator.

## 3. Known backups inventory

| Date | Size | Location | Contents | Status |
|---|---|---|---|---|
| 2026-09-23 | 16 KB | local + NAS `fartemis-20260923-2214.sql.gz` | Postgres SCHEMA only (54 tables, 0 rows) | keep until DB rebuilt |
| 2026-11-23 | 85 MB | NAS `backups/dtac.io-backup-20261123.tar.gz` | Full source tree INCLUDING `.env` (live secrets) and `.envs/.local/*`; from retired prod | keep until `.env` secured + app verified |
| 2026-11-23 | 1.1 KB | NAS `backups/README.md` | Provenance for the archive above | keep with archive |
| 2026-09-23 | 3.5 KB | NAS `fartemis/.env.live` | Older live secrets | purge after fresher `.env` is in use |
| 2026-09-25 | 28 KB | NAS `extra_source.zip` | Vendored `linkedin_api` 2.3.1 source | review |
| 2025-10-27 | 9.8 MB | NAS `loom_video_ai_strategy.mp4` | Marketing/strategy video | review |
| 2025-11-16 | dir | NAS `design/` | Design assets | review |

Checksums (sha256):

- `fartemis-20260923-2214.sql.gz` (local and NAS are identical):
  `ac5a6f0d1115bb7ebebef30f4b785b583afcd6fc118920995cf094ae18b687ee`
- `dtac.io-backup-20261123.tar.gz`:
  `461778d1d771bc2026ca8b1653bf5d7a0e3ff2815a35a152ebac59d4cf03f982`

## 4. Retention and purge candidates

The retirement archive and its own README state it should be deleted once the
app is confirmed healthy on its new host, and that it holds live secrets and
must not be retained long-term.

PURGE CANDIDATES (operator action; agents must not delete):

1. `dtac.io-backup-20261123.tar.gz` - only after the `.env` is extracted and
   the app is verified on the new host. This is currently the ONLY copy of the
   freshest `.env`; do not remove before that is secured.
2. NAS `fartemis/.env.live` - superseded once the tarball `.env` is in use.
3. Duplicate dump - the local and NAS `.sql.gz` are byte-identical; one copy is
   enough once the DB is rebuilt.
4. NAS extras `design/`, `extra_source.zip`, `loom_video_ai_strategy.mp4` - keep
   only if still wanted.

KEEP:

- The repo (local + NAS mirror) and the git remote.
- The current `.env` (secured, not in git).
- The latest DB dump until migrations are re-verified.

## 5. Restore procedures

`.env` (operator only):

1. Extract from the archive without exposing it in logs:
   `tar xzf dtac.io-backup-20261123.tar.gz dtac.io/source/.env`
2. Move it to the repo root as `.env` and set `DATABASE_URL`,
   `DJANGO_SETTINGS_MODULE`, and any integration keys.

Database (operator approved; agents do not run migrate/restore on a real DB):

1. Start the local container DB: `docker compose -f docker-compose.db.yml up -d`
   (or create the role/db per `README.md` on a host Postgres).
2. `gunzip -c fartemis-<stamp>.sql.gz | psql <dbname>`
3. Apply migrations for anything newer than the dump.

For the local container, the data is the named volume `fartemis_pgdata`; a
`pg_dump` is the portable backup (do not rely on copying the volume).

Media:

1. `tar xzf <media-backup> -C fartemis/` to restore `fartemis/media/`.

## 6. Out of scope

The NAS holds many older, unrelated project backups (for example `brotherhood`
2014-2015, `lykee` 2015, `STAC` 2015, `mercenary` 2019-2020). A NAS-wide
retention pass is a separate task and is not covered here.
