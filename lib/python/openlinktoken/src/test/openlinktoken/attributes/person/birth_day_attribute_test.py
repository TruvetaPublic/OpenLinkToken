"""
Tests for BirthDayAttribute.
"""

import pickle

import pytest

from openlinktoken.attributes.person.birth_day_attribute import BirthDayAttribute

# Same inputs and expectations as BirthDayAttributeTest.java, to keep Java and Python in parity.
VALID_VALUES = {
    "1": "01",
    "01": "01",
    "9": "09",
    "10": "10",
    "19": "19",
    "20": "20",
    "29": "29",
    "30": "30",
    "31": "31",
    "  1  ": "01",
    "\t31\n": "31",
}

INVALID_VALUES = [
    "0",
    "00",
    "32",
    "99",
    "-1",
    "+1",
    "001",
    "031",
    "1.5",
    "1e0",
    "abc",
    "1 2",
    "",
    " ",
    "\uff11\uff12",
    "1\u00a0",
]


class TestBirthDayAttribute:
    """Test cases for BirthDayAttribute."""

    @pytest.fixture
    def birth_day_attribute(self):
        """Create a default BirthDayAttribute."""
        return BirthDayAttribute()

    def test_get_name_should_return_birth_day(self, birth_day_attribute):
        """Test that get_name returns 'BirthDay'."""
        assert birth_day_attribute.get_name() == "BirthDay"

    def test_get_aliases_should_return_birth_day_and_day_of_birth_aliases(self, birth_day_attribute):
        """Test that get_aliases returns ['BirthDay', 'DayOfBirth']."""
        assert birth_day_attribute.get_aliases() == ["BirthDay", "DayOfBirth"]

    @pytest.mark.parametrize("value, expected", VALID_VALUES.items())
    def test_valid_day_should_be_accepted_and_padded_to_two_digits(self, birth_day_attribute, value, expected):
        """Test that days 1-31, with or without zero padding, validate and normalize to two digits."""
        assert birth_day_attribute.validate(value) is True
        assert birth_day_attribute.normalize(value) == expected

    @pytest.mark.parametrize("value", INVALID_VALUES)
    def test_invalid_day_should_be_rejected_without_coercion(self, birth_day_attribute, value):
        """Test that out-of-range, signed, over-padded, non-ASCII, and nonnumeric values are rejected."""
        assert birth_day_attribute.validate(value) is False
        with pytest.raises(ValueError):
            birth_day_attribute.normalize(value)

    def test_none_should_be_rejected(self, birth_day_attribute):
        """Test that None fails validation and normalization."""
        assert birth_day_attribute.validate(None) is False
        with pytest.raises(ValueError):
            birth_day_attribute.normalize(None)

    def test_serialization(self, birth_day_attribute):
        """Test that a pickled attribute behaves identically after unpickling."""
        deserialized_attribute = pickle.loads(pickle.dumps(birth_day_attribute))

        assert deserialized_attribute.get_name() == birth_day_attribute.get_name()
        assert deserialized_attribute.get_aliases() == birth_day_attribute.get_aliases()
        for value, expected in VALID_VALUES.items():
            assert deserialized_attribute.validate(value) is True
            assert deserialized_attribute.normalize(value) == expected
        assert deserialized_attribute.validate("32") is False
