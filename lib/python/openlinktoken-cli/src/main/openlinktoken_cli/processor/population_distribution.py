# SPDX-License-Identifier: MIT

from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Tuple

from openlinktoken.attributes.person.birth_date_attribute import BirthDateAttribute
from openlinktoken.attributes.person.canadian_postal_code_attribute import CanadianPostalCodeAttribute
from openlinktoken.attributes.person.postal_code_attribute import PostalCodeAttribute
from openlinktoken.attributes.person.sex_attribute import SexAttribute
from openlinktoken.attributes.person.us_postal_code_attribute import USPostalCodeAttribute
from openlinktoken.attributes.serializable_attribute import SerializableAttribute


class PopulationDistribution:
    """Aggregate age, gender, and postal-geography counts for an input population.

    Every observed row contributes exactly one count to each distribution, so each
    distribution total reconciles to the number of input rows. Missing or invalid
    values are counted in an explicit ``Unknown`` bucket. Only aggregate counts are
    retained; no record-level values or identifiers are stored.
    """

    AGE = "Age"
    GENDER = "Gender"
    GEOGRAPHY = "Geography"
    UNKNOWN = "Unknown"
    COUNTRY_US = "US"
    COUNTRY_CA = "CA"

    # Upstream data pipelines may use the literal "None" as a missing-value sentinel.
    _MISSING_SENTINEL = "None"
    _AGE_BUCKET_WIDTH = 10
    _OPEN_ENDED_AGE = 80
    AGE_BUCKETS: Tuple[str, ...] = (
        "0-9",
        "10-19",
        "20-29",
        "30-39",
        "40-49",
        "50-59",
        "60-69",
        "70-79",
        "80+",
        UNKNOWN,
    )

    def __init__(self, reference_date: Optional[date] = None):
        """Create an empty distribution.

        Args:
            reference_date: Date used to compute ages. Defaults to the current UTC date so a
                run uses one fixed reference date for every row.
        """
        self._reference_date = reference_date or datetime.now(timezone.utc).date()
        self._birth_date_attribute = BirthDateAttribute()
        # Share tokenization's postal validators and normalization settings.
        implementations = {
            attribute.get_name(): attribute for attribute in PostalCodeAttribute().get_attribute_implementations()
        }
        self._postal_code_attributes: List[Tuple[str, SerializableAttribute, str]] = [
            (self.COUNTRY_US, implementations[USPostalCodeAttribute.NAME], USPostalCodeAttribute.US_ZIP_REGEX),
            (
                self.COUNTRY_CA,
                implementations[CanadianPostalCodeAttribute.NAME],
                CanadianPostalCodeAttribute.CANADIAN_POSTAL_REGEX,
            ),
        ]
        self._age_counts: Counter = Counter()
        self._gender_counts: Counter = Counter()
        self._geography_counts: Dict[str, Counter] = {}

    def observe(self, rows: Iterable[Mapping[Any, str]]) -> Iterator[Mapping[Any, str]]:
        """Yield rows unchanged while counting each one.

        Args:
            rows: Input person-attribute rows keyed by attribute name.

        Yields:
            Each input row, after it has been counted.
        """
        for row in rows:
            self.add(row)
            yield row

    def add(self, row: Mapping[Any, str]) -> None:
        """Count one input row in every distribution.

        Args:
            row: Person-attribute row keyed by attribute name.
        """
        self._age_counts[self._age_bucket(row.get(BirthDateAttribute.NAME))] += 1
        self._gender_counts[self._gender_category(row.get(SexAttribute.NAME))] += 1
        country, prefix = self._geography_bucket(row.get(PostalCodeAttribute.NAME))
        self._geography_counts.setdefault(country, Counter())[prefix] += 1

    def to_metadata(self) -> Dict[str, Any]:
        """Return the distributions as deterministic, JSON-serializable aggregate counts.

        Returns:
            A mapping with ``Age`` (every bucket, in order), ``Gender`` (observed
            categories, sorted), and ``Geography`` (country to first-character counts, sorted).
        """
        return {
            self.AGE: {bucket: self._age_counts[bucket] for bucket in self.AGE_BUCKETS},
            self.GENDER: dict(sorted(self._gender_counts.items())),
            self.GEOGRAPHY: {
                country: dict(sorted(prefixes.items())) for country, prefixes in sorted(self._geography_counts.items())
            },
        }

    def _age_bucket(self, birth_date: Optional[str]) -> str:
        """Return the 10-year age bucket for a birth date, using BirthDate validation rules.

        Args:
            birth_date: Raw birth-date value.

        Returns:
            The age bucket label, or ``Unknown`` when the birth date is missing or invalid.
        """
        if not birth_date or not self._birth_date_attribute.validate(birth_date):
            return self.UNKNOWN

        born = date.fromisoformat(self._birth_date_attribute.normalize(birth_date))
        reference = self._reference_date
        age = reference.year - born.year - ((reference.month, reference.day) < (born.month, born.day))
        if age < 0:
            return self.UNKNOWN
        if age >= self._OPEN_ENDED_AGE:
            return f"{self._OPEN_ENDED_AGE}+"
        start = age - age % self._AGE_BUCKET_WIDTH
        return f"{start}-{start + self._AGE_BUCKET_WIDTH - 1}"

    def _gender_category(self, gender: Optional[str]) -> str:
        """Return the source gender category with surrounding whitespace removed.

        Args:
            gender: Raw gender value.

        Returns:
            The trimmed source value, or ``Unknown`` when the value is missing.
        """
        category = gender.strip() if gender else ""
        if not category or category == self._MISSING_SENTINEL:
            return self.UNKNOWN
        return category

    def _geography_bucket(self, postal_code: Optional[str]) -> Tuple[str, str]:
        """Return the country and first postal-code character for a postal code.

        Valid codes use the existing US and Canadian postal-code validation. Codes in a
        recognizable country format that fail validation (for example placeholders) are
        counted as unknown within that country; anything else has an unknown country.

        Args:
            postal_code: Raw postal-code value.

        Returns:
            A ``(country, prefix)`` tuple.
        """
        if not postal_code or postal_code.strip() == self._MISSING_SENTINEL:
            return self.UNKNOWN, self.UNKNOWN

        for country, attribute, _ in self._postal_code_attributes:
            if attribute.validate(postal_code):
                return country, attribute.normalize(postal_code)[0]

        for country, _, format_pattern in self._postal_code_attributes:
            if re.match(format_pattern, postal_code):
                return country, self.UNKNOWN

        return self.UNKNOWN, self.UNKNOWN
