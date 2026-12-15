# Hand-written. Model state for the UUID conversion; database work lives in
# fartemis/inherits/migrations/0001_uuid_pks_sql.py. SeparateDatabaseAndState
# keeps these operations free of SQL so the int->uuid change is applied by the
# single DDL migration.
import uuid

from django.db import migrations
from django.db import models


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
                migrations.AddField(
                    model_name="article",
                    name="created",
                    field=models.DateTimeField(auto_now_add=True),
                    preserve_default=False,
                ),
                migrations.AddField(
                    model_name="article",
                    name="updated",
                    field=models.DateTimeField(auto_now=True),
                ),
                migrations.AlterField(
                    model_name="article",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="contactmethodtype",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="membermailbox",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="useradditionalemail",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="usercontactmethod",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="userphonenumber",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
                migrations.AlterField(
                    model_name="usersourcelink",
                    name="id",
                    field=models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False),
                ),
            ],
        ),
    ]
