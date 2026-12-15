"""Root pytest configuration.

Keep pytest from collecting non-test modules that happen to match the
``test_*.py`` pattern: the external-API management commands and the
standalone scripts under ``scripts/``. Those import network clients at
module load and are not tests. ``tests/test_merge_production_dotenvs_in_dotenv.py``
is dead cookiecutter boilerplate (its module no longer exists).
"""

collect_ignore = [
    "fartemis/jobboards/management/commands/test_linkedin_api.py",
    "fartemis/social/management/commands/test_bluesky.py",
    "fartemis/llms/management/commands/test_llm_client.py",
    "scripts/test_bluesky.py",
    "scripts/test_linkedin_jobs.py",
    "scripts/test_linkedin_profile.py",
    "tests/test_merge_production_dotenvs_in_dotenv.py",
]
