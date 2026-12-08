# SPDX-License-Identifier: MIT

import re
from typing import List

from openlinktoken.attributes.general.string_attribute import StringAttribute


class BirthDayAttribute(StringAttribute):
    """Represents the birth day-of-month attribute.

    This class extends StringAttribute and provides functionality for working with
    the day-of-month component of a birth date. It recognizes "BirthDay" and
    "DayOfBirth" as valid aliases for this attribute type.

    The attribute accepts a one- or two-digit day from 1 through 31, optionally
    zero-padded and surrounded by whitespace, and normalizes it to exactly two
    digits (for example, "1" and "01" both normalize to "01"). The day is
    validated on its own and is not checked against a month or year.
    """

    NAME = "BirthDay"
    ALIASES = [NAME, "DayOfBirth"]

    # ASCII classes instead of \d and \s, which match non-ASCII digits and spaces in Python but not in
    # Java; this keeps both implementations accepting identical inputs. Format and range are checked
    # together, so values such as "0", "32", "+1", and "001" are rejected rather than coerced.
    _DAY_PATTERN = re.compile(r"^[ \t\n\x0B\f\r]*(0?[1-9]|[12][0-9]|3[01])[ \t\n\x0B\f\r]*$")

    def get_name(self) -> str:
        """Get the name of the attribute.

        Returns:
            str: The name "BirthDay"
        """
        return self.NAME

    def get_aliases(self) -> List[str]:
        """Get the aliases for the attribute.

        Returns:
            List[str]: A list containing the aliases for this attribute
        """
        return self.ALIASES.copy()

    def validate(self, value: str) -> bool:
        """Validate that the raw value is a day of the month from 1 through 31.

        Args:
            value: The birth day-of-month string to validate

        Returns:
            bool: True if the value is a day from 1 through 31
        """
        return super().validate(value) and self._DAY_PATTERN.fullmatch(value) is not None

    def normalize(self, value: str) -> str:
        """Trim a valid day of the month and zero-pad it to two digits.

        Args:
            value: The birth day-of-month string to normalize

        Returns:
            str: The day as two digits, from "01" through "31"

        Raises:
            ValueError: If the value is None or is not a day from 1 through 31
        """
        # Validate the raw value first: Java trim() and Python strip() remove different characters.
        if not self.validate(value):
            raise ValueError(f"Invalid birth day: {value}")

        return super().normalize(value).zfill(2)
