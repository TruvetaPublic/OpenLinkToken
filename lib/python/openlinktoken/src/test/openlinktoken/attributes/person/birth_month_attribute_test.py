"""
Tests for BirthMonthAttribute.
"""

import pickle

import pytest

from openlinktoken.attributes.person.birth_month_attribute import BirthMonthAttribute

# Same inputs and expectations as BirthMonthAttributeTest.java, to keep Java and Python in parity.
VALID_VALUES = {
    "1": "01",
    "01": "01",
    "9": "09",
    "09": "09",
    "10": "10",
    "12": "12",
    "  1  ": "01",
    "\t12\n": "12",
}

INVALID_VALUES = [
    "0",
    "00",
    "13",
    "99",
    "-1",
    "+1",
    "001",
    "012",
    "1.5",
    "1e0",
    "abc",
    "1 2",
    "",
    " ",
    "\uff11\uff12",
    "1\u00a0",
]


class TestBirthMonthAttribute:
    """Test cases for BirthMonthAttribute."""

    @pytest.fixture
    def birth_month_attribute(self):
        """Create a default BirthMonthAttribute."""
        return BirthMonthAttribute()

    def test_get_name_should_return_birth_month(self, birth_month_attribute):
        """Test that get_name returns 'BirthMonth'."""
        assert birth_month_attribute.get_name() == "BirthMonth"

    def test_get_aliases_should_return_birth_month_and_month_of_birth_aliases(self, birth_month_attribute):
        """Test that get_aliases returns ['BirthMonth', 'MonthOfBirth']."""
        assert birth_month_attribute.get_aliases() == ["BirthMonth", "MonthOfBirth"]

    @pytest.mark.parametrize("value, expected", VALID_VALUES.items())
    def test_valid_month_should_be_accepted_and_padded_to_two_digits(self, birth_month_attribute, value, expected):
        """Test that months 1-12, with or without zero padding, validate and normalize to two digits."""
        assert birth_month_attribute.validate(value) is True
        assert birth_month_attribute.normalize(value) == expected

    @pytest.mark.parametrize("value", INVALID_VALUES)
    def test_invalid_month_should_be_rejected_without_coercion(self, birth_month_attribute, value):
        """Test that out-of-range, signed, over-padded, non-ASCII, and nonnumeric values are rejected."""
        assert birth_month_attribute.validate(value) is False
        with pytest.raises(ValueError):
            birth_month_attribute.normalize(value)

    def test_none_should_be_rejected(self, birth_month_attribute):
        """Test that None fails validation and normalization."""
        assert birth_month_attribute.validate(None) is False
        with pytest.raises(ValueError):
            birth_month_attribute.normalize(None)

    def test_serialization(self, birth_month_attribute):
        """Test that a pickled attribute behaves identically after unpickling."""
        deserialized_attribute = pickle.loads(pickle.dumps(birth_month_attribute))

        assert deserialized_attribute.get_name() == birth_month_attribute.get_name()
        assert deserialized_attribute.get_aliases() == birth_month_attribute.get_aliases()
        for value, expected in VALID_VALUES.items():
            assert deserialized_attribute.validate(value) is True
            assert deserialized_attribute.normalize(value) == expected
        assert deserialized_attribute.validate("13") is False
