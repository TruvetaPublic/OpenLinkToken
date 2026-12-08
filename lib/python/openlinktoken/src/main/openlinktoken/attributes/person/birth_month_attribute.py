# SPDX-License-Identifier: MIT

import re
from typing import List

from openlinktoken.attributes.general.string_attribute import StringAttribute


class BirthMonthAttribute(StringAttribute):
    """Represents the birth month attribute.

    This class extends StringAttribute and provides functionality for working with
    birth month fields. It recognizes "BirthMonth" and "MonthOfBirth" as valid
    aliases for this attribute type.

    The attribute accepts a one- or two-digit month from 1 through 12, optionally
    zero-padded and surrounded by whitespace, and normalizes it to exactly two
    digits (for example, "1" and "01" both normalize to "01").
    """

    NAME = "BirthMonth"
    ALIASES = [NAME, "MonthOfBirth"]

    # ASCII classes instead of \d and \s, which match non-ASCII digits and spaces in Python but not in
    # Java; this keeps both implementations accepting identical inputs. Format and range are checked
    # together, so values such as "0", "13", "+1", and "001" are rejected rather than coerced.
    _MONTH_PATTERN = re.compile(r"^[ \t\n\x0B\f\r]*(0?[1-9]|1[0-2])[ \t\n\x0B\f\r]*$")

    def get_name(self) -> str:
        """Get the name of the attribute.

        Returns:
            str: The name "BirthMonth"
        """
        return self.NAME

    def get_aliases(self) -> List[str]:
        """Get the aliases for the attribute.

        Returns:
            List[str]: A list containing the aliases for this attribute
        """
        return self.ALIASES.copy()

    def validate(self, value: str) -> bool:
        """Validate that the raw value is a month from 1 through 12.

        Args:
            value: The birth month string to validate

        Returns:
            bool: True if the value is a month from 1 through 12
        """
        return super().validate(value) and self._MONTH_PATTERN.fullmatch(value) is not None

    def normalize(self, value: str) -> str:
        """Trim a valid month and zero-pad it to two digits.

        Args:
            value: The birth month string to normalize

        Returns:
            str: The month as two digits, from "01" through "12"

        Raises:
            ValueError: If the value is None or is not a month from 1 through 12
        """
        # Validate the raw value first: Java trim() and Python strip() remove different characters.
        if not self.validate(value):
            raise ValueError(f"Invalid birth month: {value}")

        return super().normalize(value).zfill(2)
