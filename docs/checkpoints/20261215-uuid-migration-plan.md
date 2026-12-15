# UUID migration plan (planning only, not implemented)

Date: 2026-12-15
Status: PLAN ONLY. No code changes made. Planning checkpoint.

## Goal

Convert fartemis integer primary keys to UUID, mirroring kidecon's
inheritance pattern (`BaseModel` = UUID pk + created/updated;
`BaseIntModel` = int pk + timestamps, kept for parity with kidecon).

## Kidecon reference pattern

- `kidecon/inherits/models.py`: `BaseModel` (UUID pk, `default=uuid.uuid4`,
  editable=False, + created/updated) and `BaseIntModel` (int pk + created/updated).
- Domain models subclass `BaseModel`. Only curated lookup tables subclass
  `BaseIntModel` (`market.Category`, `money.Currency`).
- `User` extends `AbstractUser` directly with an explicit `UUIDField` pk.

## Fartemis current state

- `fartemis/inherits/models.py`: already has both bases; `BaseModel` unused
  outside tests.
- `users.User`: ALREADY UUID pk (AbstractUser + explicit UUIDField, users/models.py:33).
  No change. FKs to User elsewhere are already uuid.
- 30 models on `BaseIntModel` (BigAutoField) + `users.Article` on plain
  `models.Model` (int pk, no timestamps).
- No raw SQL, no GenericForeignKey, no int-pk fixtures, no URL routes on our
  int pks (`<int:pk>` routes are allauth's `EmailAddress`, which stays int).
- Row counts (local DB, prod snapshot of 2026-09-23): 1 User, 1 MemberMailbox,
  everything else 0. Prod (dtac.io) may have drifted since the dump.

## Decision (operator, 2026-12-15)

- Scope: ALL remaining int-pk models -> UUID. i.e. the "custom subset"
  (jobboards + companies + social) PLUS all users-app int models. Everything
  currently on `BaseIntModel`, plus Article.
- `users.Article` -> `BaseModel` (gains UUID pk + created/updated).
- `BaseIntModel` KEEP in inherits (kidecon parity); after this migration no
  app model subclasses it.
- Rehearsal: scratch DB restored from a FRESH prod dump; run migrations + full
  test suite there before touching prod. Prod release via normal ArgoCD
  PreSync migrate-job, with a fresh pg_dump taken first.

## Model inventory (31)

users: MemberMailbox, UserSourceLink, UserAdditionalEmail, UserPhoneNumber,
ContactMethodType, UserContactMethod, Article
companies: CompanyProfile, CompanyResearchReferences, CompanyResearchLog,
CompanyRole, UserCompanyAssociation, Industry, CompanyIndustry, Technology,
CompanyTechnology
jobboards: JobSearchQuery, Job, JobApplication, FeedSource, FeedItem,
FeedFetchLog
social: SocialPlatform, UserSocialProfile, CompanySocialProfile, SocialPost,
PublishContent, CommunicationLog, DocumentationEntry

## FK / M2M columns that flip int -> uuid with their targets

- companies: UserCompanyAssociation.company, .role;
  CompanyResearchReferences.company; CompanyResearchLog.company;
  CompanyIndustry.company, .industry_id; CompanyTechnology.company,
  .technology_id
- jobboards: Job.company_profile; JobApplication.job; FeedItem.source, .job;
  FeedFetchLog.source; auto M2M through table for Job.search_queries
- social: UserSocialProfile.platform; CompanySocialProfile.company, .platform;
  SocialPost.company, .platform; CommunicationLog.source_content;
  DocumentationEntry.publish_content
- users: UserContactMethod.method_type (other users-app FKs point at User =
  already uuid)
- users User.companies M2M -> through UserCompanyAssociation (handled above)
- users M2M / generic: none

Unchanged: all FKs to AUTH_USER_MODEL (already uuid), django_migrations,
sessions, admin log (LogEntry.user is uuid), allauth tables.

## Migration mechanics

Django cannot ALTER int -> uuid. Per app, hand-written migrations using
SeparateDatabaseAndState:
- state_operations: AlterField id -> UUIDField(primary_key, default=uuid.uuid4,
  editable=False); AlterField each affected FK -> UUIDField; AddField
  created/updated for Article (state + db).
- database_operations (raw SQL, one transaction per migration): add uuid
  columns, backfill with gen_random_uuid() (PG13+ built-in), build old-int ->
  new-uuid mapping, rewrite referencing FK columns via joins, recreate PK /
  unique constraints / indexes / FKs, drop old int columns.
- App order: companies first, then jobboards, social, users (users last only
  for M2M through-table consistency; Article is independent). Cross-app
  dependencies declared in migration dependencies.
- M2M auto-through tables (Job.search_queries) are handled by re-creating the
  through table with uuid columns in the same migration.

## Verification

1. Restore fresh prod dump to scratch DB (NOT the live local dev DB).
2. Run migrations on scratch; run full test suite (make test).
3. Compare `pg_dump -s` of scratch-after-migrate vs scratch-from-scratch-fresh-
   migrate (schema equality); row counts per table before/after; FK orphan
   check on every flipped FK.
4. Full test suite green; browser tests (make test-browser) for /emails and
   user detail pages (they exercise email.pk rendering).
5. Prod: operator takes pg_dump immediately before `make release`; PreSync
   migrate-job applies migrations; verify boot + login + a profile page.

## Risks / watch-items

- Prod drift since 2026-09-23 dump: re-check row counts on the fresh dump
  before finalizing; the copy approach is still fine at this scale.
- Manual FK index/constraint recreation in raw SQL (state ops alone emit no
  SQL): easy to miss an index; pg_dump -s diff catches this.
- PreSync migrate runs while old pods still serve traffic: migration must be
  backward-compatible for the short window OR app must be quiesced. App does
  not read pk type in raw SQL, so old code works against uuid pks (Django
  treats pk abstractly). ALTER TABLE ... ACCESS EXCLUSIVE locks on near-empty
  tables are momentary.
- Rollback = restore the pg_dump + redeploy previous image. There is no safe
  down-migration (uuid -> int is lossy for FKs).
- `DEFAULT_AUTO_FIELD` stays BigAutoField; only explicit pk fields change.
- contenttypes/permissions rows: unaffected (app_label + model name only).
- templates using {{ object.pk }} in URLs unchanged (uuid renders fine);
  `<int:pk>` URLs all belong to allauth EmailAddress (stays int).

## Open items before implementation

- Confirm DATABASE_URL engine is postgres for the scratch rehearsal (it is;
  host Postgres per HANDOFF).
- Confirm prod DB location/access for the pre-release pg_dump (deploy/README:
  manifests `apps/fartemis/`, db-service; operator runs the dump).
- Whether to delete the now-unused BaseIntModel later (kept for now, per
  operator decision).

## APPENDIX: implementation (2026-12-15, uncommitted)

Implemented and rehearsed. Working tree changes (NOT committed):

- fartemis/{users,companies,jobboards,social}/models.py: BaseIntModel ->
  BaseModel; Article now extends BaseModel (gains created/updated).
- State-only migrations (no SQL): users/0008_uuid_pks, companies/0006_uuid_pks,
  jobboards/0008_uuid_pks, social/0003_uuid_pks. All four depend on ALL FOUR
  current app heads so no pre-existing migration can run between the state
  flip and the DB flip.
- inherits/migrations/0001_uuid_pks_sql.py: single transaction converting all
  30 tables (29 uuid-pk tables + through table jobboards_job_search_queries):
  drops FKs into converting tables + affected unique constraints, renames
  id -> id_int, backfills gen_random_uuid(), rewrites FK columns, re-adds
  FKs (same names, NO ACTION, DEFERRABLE INITIALLY DEFERRED), PKs, uniques,
  and FK-covering indexes (same names). Irreversible.
- users/views.py: mailbox QR token payload serializes pk as str (UUID broke
  django.signing which JSON-encodes). NOTE: QR tokens issued before this
  change stop working; users must re-scan.
- companies/test_controllers.py: dropped reliance on order_by("id") (uuid
  order is random); asserts by url.
- users/tests/test_mailbox.py: builds tokens with str(mailbox.pk).

Gotchas discovered while rehearsing:
- Postgres refuses ALTER TABLE on a table with pending deferred-trigger
  events; ANY row UPDATE fires FK RI triggers even on unrelated columns.
  Migration emits SET CONSTRAINTS ALL IMMEDIATE after every DML.
- Django FKs are plain NO ACTION in the DB (on_delete handled in Python).
- Putting state flips in early migrations breaks from-scratch migrate: any
  later migration emitting DDL against those models reads uuid PK type while
  the DB is still bigint. Hence the all-four-heads dependency trick.

Verification (all green): rehearsal DB (snapshot of local prod copy + seeded
linked rows incl. null FKs and the M2M through table) migrated; row counts
and FK linkage preserved; schema dump -s vs fresh-migrated DB: identical
(except pg_dump \restrict tokens and one allauth array-literal rendering).
Full suite: 551 passed, 4 skipped, 7 xfailed. Browser suite: 9 passed.
`manage.py makemigrations --check`: no changes detected.

Pre-release checklist still owed by operator: fresh pg_dump of PROD before
release; `make release`; rollback = restore dump + previous image. Prod DB
schema must match this snapshot (constraint names are baked into the SQL
migration without IF EXISTS guards, so drift aborts the migration loudly).

## APPENDIX 2: container verification (2026-12-15)

Ran migration + full suite against a disposable Docker postgres:18 container
(127.0.0.1:55433, db fartemis; snapshot restored, synthetic seed rows added):

- migrate on restored prod copy: OK; uuid PKs on all 30 converting tables,
  users preserved, links intact, article timestamps filled.
- fresh empty DB inside same container: migrate from zero: OK.
- full test suite against container Postgres with a freshly built test DB:
  551 passed. (Earlier 5 failures exposed that making `inherits` a migrated
  app broke syncdb-created child-model test tables; fixed in
  inherits/tests/test_models.py with a children_schema schema_editor fixture.
  Host suite also re-run with --create-db: 551 passed.)
- Container left running as fartemis-uuid-rehearsal (127.0.0.1:55433, holds
  restored prod snapshot + seed rows). Throwaway; remove with
  `docker rm -f fartemis-uuid-rehearsal`. Password lives in gitignored
  tmp/rehearsal_pw.txt; container_settings shims in tmp/container_settings.py.
