"""Tests for ``fartemis.inherits.controllers`` and
``fartemis.inherits.exceptions``.

Both modules are tiny base objects: ``BaseController`` is an abstract
controller and ``BaseValidationError`` is the project's DRF validation
error subclass.
"""

import pytest
from rest_framework.exceptions import ValidationError

from fartemis.inherits.controllers import BaseController
from fartemis.inherits.exceptions import BaseValidationError


def test_base_controller_is_abstract():
    assert BaseController.Meta.abstract is True
    with pytest.raises(TypeError):
        BaseController()


def test_base_controller_name_defaults_to_module_name():
    assert BaseController.name == "fartemis.inherits.controllers"


def test_concrete_controller_returns_its_name():
    class MyController(BaseController):
        name = "my-controller"

        def get_name(self):
            return self.name

    assert MyController().get_name() == "my-controller"


def test_base_validation_error_subclasses_drf_validation_error():
    assert issubclass(BaseValidationError, ValidationError)


def test_base_validation_error_can_be_raised_as_validation_error():
    with pytest.raises(ValidationError):
        raise BaseValidationError("bad input")
