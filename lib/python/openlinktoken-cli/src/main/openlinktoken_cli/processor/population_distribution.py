# SPDX-License-Identifier: MIT

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
from typing import Any, Dict, Mapping, Optional, Tuple

from openlinktoken.attributes.field_registry import FieldRegistry
from openlinktoken.attributes.person.birth_date_attribute import BirthDateAttribute
from openlinktoken.attributes.person.postal_code_attribute import PostalCodeAttribute
from openlinktoken.attributes.person.sex_attribute import SexAttribute
from openlinktoken.tokens.token_generator_result import TokenGeneratorResult


class PopulationDistribution:
    """Aggregate age, gender, and postal-geography counts for an input population.

    Every observed row contributes at most one count to each distribution. Missing or
    invalid values are not counted. Only aggregate counts are retained; no record-level
    values or identifiers are stored.
    """

    AGE = "Age"
    GENDER = "Gender"
    GEOGRAPHY = "Geography"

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
    )

    def __init__(self, reference_date: Optional[date] = None, field_registry: Optional[FieldRegistry] = None):
        """Create an empty distribution.

        Args:
            reference_date: Date used to compute ages. Defaults to the current UTC date so a
                run uses one fixed reference date for every row.
            field_registry: Token generator registry whose attribute instances share row results.
        """
        self._reference_date = reference_date or datetime.now(timezone.utc).date()
        self._birth_date_attribute = (
            field_registry.get_attribute(BirthDateAttribute.NAME) if field_registry else None
        ) or BirthDateAttribute()
        self._postal_code_attribute = (
            field_registry.get_attribute(PostalCodeAttribute.NAME) if field_registry else None
        ) or PostalCodeAttribute()
        self._sex_attribute = (
            field_registry.get_attribute(SexAttribute.NAME) if field_registry else None
        ) or SexAttribute()
        self._age_counts: Counter = Counter()
        self._gender_counts: Counter = Counter()
        self._geography_counts: Counter = Counter()

    def add(self, row: Mapping[Any, str], result: Optional[TokenGeneratorResult] = None) -> None:
        """Count one input row in each distribution where its value is valid.

        Args:
            row: Person-attribute row keyed by attribute name.
            result: Token results for this row, including cached field processing.
        """
        result = result if result is not None else TokenGeneratorResult()
        buckets = (
            (self._age_counts, self._age_bucket(row.get(BirthDateAttribute.NAME), result)),
            (self._gender_counts, self._gender_category(row.get(SexAttribute.NAME), result)),
            (self._geography_counts, self._geography_bucket(row.get(PostalCodeAttribute.NAME), result)),
        )
        for counts, bucket in buckets:
            if bucket is not None:
                counts[bucket] += 1

    def to_metadata(self) -> Dict[str, Any]:
        """Return the distributions as deterministic, JSON-serializable aggregate counts.

        Returns:
            A mapping with ``Age`` (every bucket, in order), ``Gender`` (observed
            categories, sorted), and ``Geography`` (observed first postal-code characters, sorted).
        """
        return {
            self.AGE: {bucket: self._age_counts[bucket] for bucket in self.AGE_BUCKETS},
            self.GENDER: dict(sorted(self._gender_counts.items())),
            self.GEOGRAPHY: dict(sorted(self._geography_counts.items())),
        }

    def _age_bucket(self, birth_date: Optional[str], result: TokenGeneratorResult) -> Optional[str]:
        """Return the 10-year age bucket for a birth date, using BirthDate validation rules.

        Args:
            birth_date: Raw birth-date value.
            result: Cached field results for this row.

        Returns:
            The age bucket label, or ``None`` when the birth date is missing or invalid.
        """
        if not birth_date:
            return None
        valid, normalized = result.validate_and_normalize(
            BirthDateAttribute.NAME, self._birth_date_attribute, birth_date
        )
        if not valid or normalized is None:
            return None

        born = date.fromisoformat(normalized)
        reference = self._reference_date
        age = reference.year - born.year - ((reference.month, reference.day) < (born.month, born.day))
        if age < 0:
            return None
        if age >= self._OPEN_ENDED_AGE:
            return f"{self._OPEN_ENDED_AGE}+"
        start = age - age % self._AGE_BUCKET_WIDTH
        return f"{start}-{start + self._AGE_BUCKET_WIDTH - 1}"

    def _gender_category(self, gender: Optional[str], result: TokenGeneratorResult) -> Optional[str]:
        """Return the normalized valid source gender category.

        Args:
            gender: Raw gender value.
            result: Cached field results for this row.

        Returns:
            ``Male`` or ``Female``, or ``None`` when the value is missing or invalid.
        """
        if not gender:
            return None
        valid, normalized = result.validate_and_normalize(SexAttribute.NAME, self._sex_attribute, gender)
        return normalized if valid else None

    def _geography_bucket(self, postal_code: Optional[str], result: TokenGeneratorResult) -> Optional[str]:
        """Return the first character of a valid US ZIP or Canadian postal code.

        Validity and normalization reuse ``PostalCodeAttribute``, so ZIP leading zeroes are
        preserved and Canadian letters are uppercase.

        Args:
            postal_code: Raw postal-code value.
            result: Cached field results for this row.

        Returns:
            The first normalized postal-code character, or ``None`` when the value is missing
            or invalid.
        """
        if not postal_code:
            return None
        valid, normalized = result.validate_and_normalize(
            PostalCodeAttribute.NAME, self._postal_code_attribute, postal_code
        )
        if not valid or normalized is None:
            return None
        return normalized[0]
