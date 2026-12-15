"""Tests for ``fartemis.inherits.helpers``.

The only helper is ``sanitize_unicode_nulls``: it recursively strips the
U+0000 null byte out of strings in dicts/lists while leaving other scalars
and the original input untouched.
"""

from fartemis.inherits.helpers import sanitize_unicode_nulls


def test_plain_string_is_returned_unchanged():
    assert sanitize_unicode_nulls("hello world") == "hello world"


def test_null_bytes_are_stripped_from_a_string():
    assert sanitize_unicode_nulls("a\x00b\x00c") == "abc"


def test_dict_values_are_sanitized():
    data = {"keep": "clean", "dirty": "x\x00y"}
    assert sanitize_unicode_nulls(data) == {"keep": "clean", "dirty": "xy"}


def test_dict_keys_are_sanitized():
    data = {"k\x00ey": "value"}
    assert sanitize_unicode_nulls(data) == {"key": "value"}


def test_nested_structures_are_sanitized():
    data = {
        "outer": ["a\x00", {"inner": "b\x00c"}, 7],
        "other": {"deep": [["\x00z"]]},
    }
    assert sanitize_unicode_nulls(data) == {
        "outer": ["a", {"inner": "bc"}, 7],
        "other": {"deep": [["z"]]},
    }


def test_non_string_scalars_are_returned_as_is():
    for value in (0, 42, 3.14, True, False, None):
        assert sanitize_unicode_nulls(value) is value


def test_original_input_is_not_mutated():
    original = {"key": "x\x00y", "list": ["p\x00q"]}
    result = sanitize_unicode_nulls(original)

    assert original == {"key": "x\x00y", "list": ["p\x00q"]}
    assert result == {"key": "xy", "list": ["pq"]}
    assert result is not original
