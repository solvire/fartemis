"""Tests for ``fartemis.inherits.models``.

``BaseModel`` and ``BaseIntModel`` are abstract mixins. To exercise their
real behavior (UUID primary key, ``created``/``updated`` timestamps) the
tests declare concrete children in the ``inherits`` app, which has no
migrations, so the test database creates their tables via syncdb.
"""

import uuid
from datetime import timedelta

import pytest
from django.db import connection, models
from django.utils import timezone

from fartemis.inherits.models import BaseIntModel
from fartemis.inherits.models import BaseModel

pytestmark = pytest.mark.django_db


@pytest.fixture
def children_schema():
    # The inherits app is migrated (0001_uuid_pks_sql), so the test database
    # does not create the ad-hoc child-model tables via syncdb; create them.
    with connection.schema_editor() as editor:
        editor.create_model(BaseModelChild)
        editor.create_model(BaseIntModelChild)
    try:
        yield
    finally:
        with connection.schema_editor() as editor:
            editor.delete_model(BaseIntModelChild)
            editor.delete_model(BaseModelChild)


class BaseModelChild(BaseModel):
    label = models.CharField(max_length=50)

    class Meta:
        app_label = "inherits"


class BaseIntModelChild(BaseIntModel):
    label = models.CharField(max_length=50)

    class Meta:
        app_label = "inherits"


# ---------------------------------------------------------------------------
# Field / metadata declarations
# ---------------------------------------------------------------------------


def test_base_model_is_abstract():
    assert BaseModel._meta.abstract is True


def test_base_model_primary_key_is_uuid():
    field = BaseModel._meta.get_field("id")
    assert isinstance(field, models.UUIDField)
    assert field.primary_key is True
    assert field.editable is False
    assert field.default is uuid.uuid4


def test_base_model_timestamps_are_automatic():
    assert BaseModel._meta.get_field("created").auto_now_add is True
    assert BaseModel._meta.get_field("updated").auto_now is True


def test_base_int_model_is_abstract_with_automatic_timestamps():
    assert BaseIntModel._meta.abstract is True
    assert BaseIntModel._meta.get_field("created").auto_now_add is True
    assert BaseIntModel._meta.get_field("updated").auto_now is True


# ---------------------------------------------------------------------------
# Behavior against the database
# ---------------------------------------------------------------------------


def test_base_model_child_assigns_a_uuid_primary_key(children_schema, ):
    obj = BaseModelChild.objects.create(label="one")
    assert isinstance(obj.pk, uuid.UUID)
    assert BaseModelChild.objects.get(pk=obj.pk).label == "one"


def test_base_model_child_sets_created_and_updated_on_insert(children_schema, ):
    obj = BaseModelChild.objects.create(label="one")
    assert obj.created is not None
    assert obj.updated is not None


def test_base_model_child_keeps_created_and_refreshes_updated_on_save(children_schema, ):
    obj = BaseModelChild.objects.create(label="one")
    original_created = obj.created
    stale = timezone.now() - timedelta(days=1)
    BaseModelChild.objects.filter(pk=obj.pk).update(updated=stale)

    obj.refresh_from_db()
    assert obj.updated == stale

    obj.label = "two"
    obj.save()
    obj.refresh_from_db()

    assert obj.label == "two"
    assert obj.created == original_created
    assert obj.updated > stale


def test_base_int_model_child_uses_an_auto_integer_primary_key(children_schema, ):
    obj = BaseIntModelChild.objects.create(label="one")
    assert isinstance(obj.pk, int)
    assert obj.created is not None
    assert obj.updated is not None


def test_base_int_model_child_refreshes_updated_on_save(children_schema, ):
    obj = BaseIntModelChild.objects.create(label="one")
    original_created = obj.created
    stale = timezone.now() - timedelta(days=1)
    BaseIntModelChild.objects.filter(pk=obj.pk).update(updated=stale)

    obj.label = "two"
    obj.save()
    obj.refresh_from_db()

    assert obj.created == original_created
    assert obj.updated > stale
