"""One-shot conversion of integer primary keys to UUIDs.

Every table that previously used a bigint id (BaseIntModel / plain
models.Model) is converted, and every foreign key column referencing one of
those tables is converted to uuid as well. `users.User` was already a UUID
primary key and is untouched.

This file holds ONLY database operations; the migration state is updated by
users/0008_uuid_pks, companies/0006_uuid_pks, jobboards/0008_uuid_pks and
social/0003_uuid_pks. Postgres cannot cast bigint -> uuid, and Django does
not alter the *type* of foreign key columns at all, so the conversion is
hand-written DDL:

1. Drop every FK that references a converting table, and every unique
   constraint involving a converting column. Indexes on dropped columns
   disappear with the columns themselves.
2. For each converting table: rename id -> id_int, add nullable
   `id uuid`, backfill with gen_random_uuid(), set NOT NULL.
3. For each converted FK column: rename col -> col_int, add `col uuid`,
   backfill via the parent's id_int. NOT NULL is (re)applied after a
   SET CONSTRAINTS ALL IMMEDIATE because Postgres refuses ALTER TABLE on a
   table with pending deferred-trigger events (its FK triggers fire on any
   row update, even on unrelated columns).
4. Drop the old primary keys and the *_int columns.
5. Recreate primary keys, the dropped FKs (same names, DEFERRABLE INITIALLY
   DEFERRED, plain ON DELETE NO ACTION -- what Django creates), the dropped
   unique constraints (same names) and the FK indexes (same names).
6. users_article gains created/updated (it moves to BaseModel).

Everything runs in one transaction. Constraints are dropped by exact name
without IF EXISTS, so schema drift aborts the migration loudly instead of
producing a half-converted database. The migration is irreversible: rollback
is restore-from-dump.
"""

from django.db import migrations

CONVERT_TABLES = [
    # companies
    "companies_companyprofile",
    "companies_companyresearchreferences",
    "companies_companyresearchlog",
    "companies_companyrole",
    "companies_usercompanyassociation",
    "companies_industry",
    "companies_companyindustry",
    "companies_technology",
    "companies_companytechnology",
    # jobboards
    "jobboards_jobsearchquery",
    "jobboards_job",
    "jobboards_jobapplication",
    "jobboards_feedsource",
    "jobboards_feeditem",
    "jobboards_feedfetchlog",
    # implicit many-to-many through table (Job.search_queries)
    "jobboards_job_search_queries",
    # social
    "social_socialplatform",
    "social_usersocialprofile",
    "social_companysocialprofile",
    "social_socialpost",
    "social_publishcontent",
    "social_communicationlog",
    "social_documentationentry",
    # users
    "users_membermailbox",
    "users_usersourcelink",
    "users_useradditionalemail",
    "users_userphonenumber",
    "users_contactmethodtype",
    "users_usercontactmethod",
    "users_article",
]

# (child table, column, parent table, constraint name, nullable)
FKS = [
    ("companies_companyindustry", "company_id", "companies_companyprofile",
     "companies_companyind_company_id_cff86780_fk_companies", False),
    ("companies_companyindustry", "industry_id", "companies_industry",
     "companies_companyind_industry_id_00251d42_fk_companies", False),
    ("companies_companyresearchlog", "company_id", "companies_companyprofile",
     "companies_companyres_company_id_e62a0fa3_fk_companies", False),
    ("companies_companyresearchreferences", "company_id", "companies_companyprofile",
     "companies_companyres_company_id_bc21a5b6_fk_companies", False),
    ("companies_companytechnology", "company_id", "companies_companyprofile",
     "companies_companytec_company_id_b01dee84_fk_companies", False),
    ("companies_companytechnology", "technology_id", "companies_technology",
     "companies_companytec_technology_id_863051f0_fk_companies", False),
    ("companies_usercompanyassociation", "company_id", "companies_companyprofile",
     "companies_usercompan_company_id_7b0a1b26_fk_companies", False),
    ("companies_usercompanyassociation", "role_id", "companies_companyrole",
     "companies_usercompan_role_id_98bde603_fk_companies", True),
    ("jobboards_feeditem", "source_id", "jobboards_feedsource",
     "jobboards_feeditem_source_id_6ce25526_fk_jobboards", False),
    ("jobboards_feeditem", "job_id", "jobboards_job",
     "jobboards_feeditem_job_id_ec272d4b_fk_jobboards_job_id", True),
    ("jobboards_feedfetchlog", "source_id", "jobboards_feedsource",
     "jobboards_feedfetchl_source_id_de919cbb_fk_jobboards", False),
    ("jobboards_job", "company_profile_id", "companies_companyprofile",
     "jobboards_job_company_profile_id_cdeeaa66_fk_companies", True),
    ("jobboards_jobapplication", "job_id", "jobboards_job",
     "jobboards_jobapplication_job_id_f4a45174_fk_jobboards_job_id", False),
    ("jobboards_job_search_queries", "job_id", "jobboards_job",
     "jobboards_job_search_job_id_2680dfe9_fk_jobboards", False),
    ("jobboards_job_search_queries", "jobsearchquery_id", "jobboards_jobsearchquery",
     "jobboards_job_search_jobsearchquery_id_920879c9_fk_jobboards", False),
    ("social_usersocialprofile", "platform_id", "social_socialplatform",
     "social_usersocialpro_platform_id_a9fa8afb_fk_social_so", False),
    ("social_companysocialprofile", "company_id", "companies_companyprofile",
     "social_companysocial_company_id_e0b7a3aa_fk_companies", False),
    ("social_companysocialprofile", "platform_id", "social_socialplatform",
     "social_companysocial_platform_id_fee163bb_fk_social_so", False),
    ("social_socialpost", "company_id", "companies_companyprofile",
     "social_socialpost_company_id_99fcadca_fk_companies", True),
    ("social_socialpost", "platform_id", "social_socialplatform",
     "social_socialpost_platform_id_82727a98_fk_social_so", False),
    ("social_communicationlog", "source_content_id", "social_publishcontent",
     "social_communication_source_content_id_767d0e50_fk_social_pu", True),
    ("social_documentationentry", "publish_content_id", "social_publishcontent",
     "social_documentation_publish_content_id_d4d412cd_fk_social_pu", True),
    ("users_usercontactmethod", "method_type_id", "users_contactmethodtype",
     "users_usercontactmet_method_type_id_d3e23fb5_fk_users_con", False),
]

# unique constraints to drop and re-add (involving converted columns)
UNIQUES = [
    ("companies_companyindustry", "companies_companyindustry_company_id_industry_id_0da93d18_uniq",
     "UNIQUE (company_id, industry_id)"),
    ("companies_companytechnology", "companies_companytechnol_company_id_technology_id_68c17773_uniq",
     "UNIQUE (company_id, technology_id)"),
    ("companies_usercompanyassociation", "companies_usercompanyass_user_id_company_id_job_t_7cf90bad_uniq",
     "UNIQUE (user_id, company_id, job_title)"),
    ("jobboards_feeditem", "jobboards_feeditem_source_id_guid_8ca2a994_uniq",
     "UNIQUE (source_id, guid)"),
    ("jobboards_jobapplication", "jobboards_jobapplication_job_id_key",
     "UNIQUE (job_id)"),
    ("jobboards_job_search_queries", "jobboards_job_search_que_job_id_jobsearchquery_id_5910c15a_uniq",
     "UNIQUE (job_id, jobsearchquery_id)"),
    ("social_companysocialprofile", "social_companysocialprof_company_id_platform_id_u_c36e8913_uniq",
     "UNIQUE (company_id, platform_id, username)"),
    ("social_usersocialprofile", "social_usersocialprofile_user_id_platform_id_user_96bfc4a0_uniq",
     "UNIQUE (user_id, platform_id, username)"),
    ("users_usercontactmethod", "users_usercontactmethod_user_id_method_type_id_v_ec114637_uniq",
     "UNIQUE (user_id, method_type_id, value)"),
]

# plain (non-unique) FK-covering indexes to re-create with the same names
INDEXES = [
    ("companies_companyindustry_company_id_cff86780", "companies_companyindustry", "company_id"),
    ("companies_companyindustry_industry_id_00251d42", "companies_companyindustry", "industry_id"),
    ("companies_companytechnology_company_id_b01dee84", "companies_companytechnology", "company_id"),
    ("companies_companytechnology_technology_id_863051f0", "companies_companytechnology", "technology_id"),
    ("companies_companyresearchlog_company_id_e62a0fa3", "companies_companyresearchlog", "company_id"),
    ("companies_companyresearchreferences_company_id_bc21a5b6", "companies_companyresearchreferences", "company_id"),
    ("companies_usercompanyassociation_company_id_7b0a1b26", "companies_usercompanyassociation", "company_id"),
    ("companies_usercompanyassociation_role_id_98bde603", "companies_usercompanyassociation", "role_id"),
    ("jobboards_feeditem_source_id_6ce25526", "jobboards_feeditem", "source_id"),
    ("jobboards_feeditem_job_id_ec272d4b", "jobboards_feeditem", "job_id"),
    ("jobboards_feedfetchlog_source_id_de919cbb", "jobboards_feedfetchlog", "source_id"),
    ("jobboards_job_company_profile_id_cdeeaa66", "jobboards_job", "company_profile_id"),
    ("jobboards_job_search_queries_job_id_2680dfe9", "jobboards_job_search_queries", "job_id"),
    ("jobboards_job_search_queries_jobsearchquery_id_920879c9", "jobboards_job_search_queries", "jobsearchquery_id"),
    ("social_usersocialprofile_platform_id_a9fa8afb", "social_usersocialprofile", "platform_id"),
    ("social_companysocialprofile_company_id_e0b7a3aa", "social_companysocialprofile", "company_id"),
    ("social_companysocialprofile_platform_id_fee163bb", "social_companysocialprofile", "platform_id"),
    ("social_socialpost_company_id_99fcadca", "social_socialpost", "company_id"),
    ("social_socialpost_platform_id_82727a98", "social_socialpost", "platform_id"),
    ("social_communicationlog_source_content_id_767d0e50", "social_communicationlog", "source_content_id"),
    ("social_comm_source__fa5524_idx", "social_communicationlog", "source_content_id"),
    ("social_documentationentry_publish_content_id_d4d412cd", "social_documentationentry", "publish_content_id"),
    ("users_usercontactmethod_method_type_id_d3e23fb5", "users_usercontactmethod", "method_type_id"),
]

# Postgres refuses ALTER TABLE on a table with pending deferred constraint
# events; FK triggers fire on any row update, so flush after every DML.
def _flush():
    return ["SET CONSTRAINTS ALL IMMEDIATE"]


def _statements():
    sql = []

    # Phase 1: drop FKs referencing converting tables + unique constraints on converting columns
    for table, _col, _parent, name, _nullable in FKS:
        sql.append(f"ALTER TABLE {table} DROP CONSTRAINT {name}")
    for table, name, _definition in UNIQUES:
        sql.append(f"ALTER TABLE {table} DROP CONSTRAINT {name}")

    # Phase 2: new uuid primary keys (parents keep id_int until children are backfilled)
    for table in CONVERT_TABLES:
        sql.append(f"ALTER TABLE {table} RENAME COLUMN id TO id_int")
        sql.append(f"ALTER TABLE {table} ADD COLUMN id uuid")
        sql.append(f"UPDATE {table} SET id = gen_random_uuid()")
        sql.extend(_flush())
        sql.append(f"ALTER TABLE {table} ALTER COLUMN id SET NOT NULL")

    # Phase 3: convert FK columns
    for table, col, parent, _name, _nullable in FKS:
        sql.append(f"ALTER TABLE {table} RENAME COLUMN {col} TO {col}_int")
        sql.append(f"ALTER TABLE {table} ADD COLUMN {col} uuid")
        sql.append(
            f"UPDATE {table} AS c SET {col} = p.id "
            f"FROM {parent} AS p WHERE p.id_int = c.{col}_int"
        )
        sql.extend(_flush())

    # Phase 3b: restore NOT NULL on converted FK columns
    for table, col, _parent, _name, nullable in FKS:
        if not nullable:
            sql.append(f"ALTER TABLE {table} ALTER COLUMN {col} SET NOT NULL")

    # Phase 4: drop old primary keys and the bigint helper columns
    for table in CONVERT_TABLES:
        sql.append(f"ALTER TABLE {table} DROP CONSTRAINT {table}_pkey")
    for table in CONVERT_TABLES:
        sql.append(f"ALTER TABLE {table} DROP COLUMN id_int")
    for table, col, _parent, _name, _nullable in FKS:
        sql.append(f"ALTER TABLE {table} DROP COLUMN {col}_int")

    # Phase 5: recreate primary keys, foreign keys, unique constraints, indexes
    for table in CONVERT_TABLES:
        sql.append(f"ALTER TABLE {table} ADD PRIMARY KEY (id)")
    for table, col, parent, name, _nullable in FKS:
        sql.append(
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"FOREIGN KEY ({col}) REFERENCES {parent} (id) "
            f"DEFERRABLE INITIALLY DEFERRED"
        )
    for table, name, definition in UNIQUES:
        sql.append(f"ALTER TABLE {table} ADD CONSTRAINT {name} {definition}")
    for name, table, col in INDEXES:
        sql.append(f"CREATE INDEX {name} ON {table} ({col})")

    # Phase 6: users_article gains created/updated (it becomes BaseModel)
    sql.append("ALTER TABLE users_article ADD COLUMN created timestamptz")
    sql.append("ALTER TABLE users_article ADD COLUMN updated timestamptz")
    sql.append("UPDATE users_article SET created = now(), updated = now()")
    sql.extend(_flush())
    sql.append("ALTER TABLE users_article ALTER COLUMN created SET NOT NULL")
    sql.append("ALTER TABLE users_article ALTER COLUMN updated SET NOT NULL")

    return sql


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0008_uuid_pks"),
        ("companies", "0006_uuid_pks"),
        ("jobboards", "0008_uuid_pks"),
        ("social", "0003_uuid_pks"),
    ]

    operations = [
        migrations.RunSQL(sql) for sql in _statements()
    ]
