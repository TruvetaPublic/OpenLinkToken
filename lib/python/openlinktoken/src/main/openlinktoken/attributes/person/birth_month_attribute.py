# SPDX-License-Identifier: MIT

import re
from typing import List

from openlinktoken.attributes.base_attribute import BaseAttribute
from openlinktoken.attributes.validation import RegexValidator


class BirthMonthAttribute(BaseAttribute):
    """Represents the birth month attribute.

    This class extends BaseAttribute and provides functionality for working with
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
    VALIDATION_PATTERN = r"^[ \t\n\x0B\f\r]*(0?[1-9]|1[0-2])[ \t\n\x0B\f\r]*$"
    _MONTH_PATTERN = re.compile(VALIDATION_PATTERN)

    def __init__(self):
        """Initialize the BirthMonthAttribute with month format and range validation."""
        super().__init__([RegexValidator(self.VALIDATION_PATTERN)])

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

    def normalize(self, value: str) -> str:
        """Trim the value and zero-pad a valid month to two digits.

        Args:
            value: The birth month string to normalize

        Returns:
            str: The month as two digits, from "01" through "12"

        Raises:
            ValueError: If the value is None or is not a month from 1 through 12
        """
        if value is None:
            raise ValueError("Birth month value cannot be null")

        match = self._MONTH_PATTERN.fullmatch(value)
        if not match:
            raise ValueError(f"Invalid birth month: {value}")

        return match.group(1).zfill(2)
