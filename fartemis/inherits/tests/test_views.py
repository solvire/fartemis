"""Tests for ``fartemis.inherits.views.MultiSerializerViewSetMixin``.

The mixin picks a serializer class per DRF action: it prefers the view's
``action`` attribute, otherwise it maps the HTTP method to an action, and
falls back to the normal ``get_serializer_class`` lookup when there is no
entry.
"""

from types import SimpleNamespace

import pytest

from fartemis.inherits.views import MultiSerializerViewSetMixin


class DefaultSerializer:
    pass


class ListSerializer:
    pass


class RetrieveSerializer:
    pass


class CreateSerializer:
    pass


class BaseView:
    serializer_class = DefaultSerializer

    def get_serializer_class(self):
        return self.serializer_class


class ViewWithMap(MultiSerializerViewSetMixin, BaseView):
    serializer_action_classes = {
        "list": ListSerializer,
        "retrieve": RetrieveSerializer,
        "create": CreateSerializer,
    }


class ViewWithoutMap(MultiSerializerViewSetMixin, BaseView):
    pass


def test_uses_action_attribute_when_present():
    view = ViewWithMap()
    view.action = "list"
    view.request = SimpleNamespace(method="GET")
    assert view.get_serializer_class() is ListSerializer


def test_maps_http_method_when_no_action_attribute():
    view = ViewWithMap()
    view.request = SimpleNamespace(method="GET")
    assert view.get_serializer_class() is RetrieveSerializer


def test_falls_back_to_default_when_action_not_in_map():
    view = ViewWithMap()
    view.action = "destroy"
    view.request = SimpleNamespace(method="DELETE")
    assert view.get_serializer_class() is DefaultSerializer


def test_falls_back_to_default_for_unmapped_method():
    view = ViewWithMap()
    view.request = SimpleNamespace(method="OPTIONS")
    assert view.get_serializer_class() is DefaultSerializer


def test_falls_back_to_default_when_no_action_classes_declared():
    view = ViewWithoutMap()
    view.action = "list"
    view.request = SimpleNamespace(method="GET")
    assert view.get_serializer_class() is DefaultSerializer


@pytest.mark.parametrize(
    ("method", "action"),
    [
        ("GET", "retrieve"),
        ("POST", "create"),
        ("PUT", "update"),
        ("PATCH", "partial_update"),
        ("DELETE", "destroy"),
    ],
)
def test_get_mapped_action_maps_http_methods(method, action):
    view = ViewWithMap()
    view.request = SimpleNamespace(method=method)
    assert view.get_mapped_action() == action


def test_get_mapped_action_returns_none_for_unknown_method():
    view = ViewWithMap()
    view.request = SimpleNamespace(method="HEAD")
    assert view.get_mapped_action() is None
