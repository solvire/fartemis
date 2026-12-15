# Hand-written. Model state for the UUID conversion; database work lives in
# fartemis/inherits/migrations/0001_uuid_pks_sql.py.
import uuid

from django.db import migrations
from django.db import models


def _alter(model_name):
    return migrations.AlterField(
        model_name=model_name,
        name="id",
        field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
    )


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0007_user_username_membermailbox"),
        ("companies", "0005_companyprofile_headquarters_state"),
        ("jobboards", "0007_alter_job_url"),
        ("social", "0002_alter_socialpost_company"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                _alter("companyprofile"),
                _alter("companyresearchreferences"),
                _alter("companyresearchlog"),
                _alter("companyrole"),
                _alter("usercompanyassociation"),
                _alter("industry"),
                _alter("companyindustry"),
                _alter("technology"),
                _alter("companytechnology"),
            ],
        ),
    ]
