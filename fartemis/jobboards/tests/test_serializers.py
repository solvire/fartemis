"""Tests for fartemis.jobboards.serializers.

At the time of writing, fartemis/jobboards/serializers.py is an empty module:
no serializers, no fields, nothing to round-trip. This test documents that
state and will fail as soon as serializers are added, so real round-trip
coverage must be written alongside them.
"""

import fartemis.jobboards.serializers as serializers


def test_serializers_module_has_no_public_names():
    public_names = [name for name in vars(serializers) if not name.startswith("__")]
    assert public_names == []
