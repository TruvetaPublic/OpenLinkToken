# SPDX-License-Identifier: MIT

from datetime import date

import pytest

from openlinktoken.attributes.person.postal_code_attribute import PostalCodeAttribute
from openlinktoken_cli.processor.population_distribution import PopulationDistribution

REFERENCE_DATE = date(2026, 6, 15)
UNKNOWN = PopulationDistribution.UNKNOWN


def _distribution_for(rows):
    distribution = PopulationDistribution(reference_date=REFERENCE_DATE)
    for row in rows:
        distribution.add(row)
    return distribution.to_metadata()


class TestPopulationDistribution:
    @pytest.mark.parametrize(
        "birth_date, expected_bucket",
        [
            ("2026-06-15", "0-9"),  # born on the reference date: age 0
            ("2016-06-16", "0-9"),  # turns 10 tomorrow: still 9
            ("2016-06-15", "10-19"),  # 10th birthday on the reference date
            ("2006-06-16", "10-19"),
            ("2006-06-15", "20-29"),
            ("1946-06-16", "70-79"),  # turns 80 tomorrow: still 79
            ("1946-06-15", "80+"),
            ("1920-01-01", "80+"),
            ("06/15/1996", "30-39"),  # alternate supported input format
        ],
    )
    def test_age_bucket_boundaries(self, birth_date, expected_bucket):
        age = _distribution_for([{"BirthDate": birth_date}])[PopulationDistribution.AGE]

        assert age[expected_bucket] == 1
        assert sum(age.values()) == 1

    @pytest.mark.parametrize("birth_date", [None, "", "   ", "None", "not-a-date", "1899-12-31", "2099-01-01"])
    def test_missing_or_invalid_birth_date_is_unknown_age(self, birth_date):
        row = {} if birth_date is None else {"BirthDate": birth_date}

        age = _distribution_for([row])[PopulationDistribution.AGE]

        assert age[UNKNOWN] == 1
        assert sum(age.values()) == 1

    def test_age_reports_every_bucket_in_order_including_zero_counts(self):
        age = _distribution_for([{"BirthDate": "2000-01-01"}])[PopulationDistribution.AGE]

        assert list(age) == ["0-9", "10-19", "20-29", "30-39", "40-49", "50-59", "60-69", "70-79", "80+", UNKNOWN]
        assert age["20-29"] == 1

    def test_gender_preserves_trimmed_source_categories(self):
        rows = [{"Sex": "Male"}, {"Sex": " Male "}, {"Sex": "M"}, {"Sex": "female"}, {"Sex": "Other"}]

        gender = _distribution_for(rows)[PopulationDistribution.GENDER]

        assert gender == {"M": 1, "Male": 2, "Other": 1, "female": 1}

    @pytest.mark.parametrize("sex", [None, "", "   ", "None"])
    def test_missing_gender_is_unknown(self, sex):
        row = {} if sex is None else {"Sex": sex}

        gender = _distribution_for([row])[PopulationDistribution.GENDER]

        assert gender == {UNKNOWN: 1}

    @pytest.mark.parametrize(
        "postal_code, country, prefix",
        [
            ("02138", "US", "0"),  # leading zero preserved
            ("02138-1234", "US", "0"),
            ("021381234", "US", "0"),
            ("980", "US", "9"),  # partial ZIP accepted by PostalCode validation
            ("98052", "US", "9"),
            ("M5V 3L9", "CA", "M"),
            ("m5v3l9", "CA", "M"),  # Canadian letters are reported uppercase
            ("J1X", "CA", "J"),  # partial Canadian postal code
        ],
    )
    def test_valid_postal_codes_use_country_and_first_character(self, postal_code, country, prefix):
        geography = _distribution_for([{"PostalCode": postal_code}])[PopulationDistribution.GEOGRAPHY]

        assert geography == {country: {prefix: 1}}

    def test_geography_does_not_depend_on_postal_implementation_order(self, monkeypatch):
        implementations = PostalCodeAttribute().get_attribute_implementations()[::-1]
        monkeypatch.setattr(PostalCodeAttribute, "get_attribute_implementations", lambda self: implementations)

        geography = _distribution_for([{"PostalCode": "02138"}, {"PostalCode": "m5v3l9"}])[
            PopulationDistribution.GEOGRAPHY
        ]

        assert geography == {"US": {"0": 1}, "CA": {"M": 1}}

    @pytest.mark.parametrize(
        "postal_code, country",
        [
            ("12345", "US"),  # US placeholder
            ("00000", "US"),
            ("H0H 0H0", "CA"),  # Canadian placeholder
            (None, UNKNOWN),
            ("", UNKNOWN),
            ("None", UNKNOWN),
            ("ABCDE", UNKNOWN),
            ("SW1A 1AA", UNKNOWN),  # neither US nor Canadian format
        ],
    )
    def test_invalid_postal_codes_are_unknown_within_identified_country(self, postal_code, country):
        row = {} if postal_code is None else {"PostalCode": postal_code}

        geography = _distribution_for([row])[PopulationDistribution.GEOGRAPHY]

        assert geography == {country: {UNKNOWN: 1}}

    def test_each_distribution_reconciles_to_total_rows(self):
        rows = [
            {"BirthDate": "1990-03-29", "Sex": "Female", "PostalCode": "02138"},
            {"BirthDate": "", "Sex": "", "PostalCode": ""},
            {"BirthDate": "1940-01-01", "Sex": "Male", "PostalCode": "K1A 0B1"},
            {},
        ]

        metadata = _distribution_for(rows)

        assert sum(metadata[PopulationDistribution.AGE].values()) == len(rows)
        assert sum(metadata[PopulationDistribution.GENDER].values()) == len(rows)
        geography_total = sum(
            sum(prefixes.values()) for prefixes in metadata[PopulationDistribution.GEOGRAPHY].values()
        )
        assert geography_total == len(rows)

    def test_observe_counts_each_row_once_while_passing_rows_through(self):
        distribution = PopulationDistribution(reference_date=REFERENCE_DATE)
        rows = [{"Sex": "Female"}, {"Sex": "Female"}]

        assert list(distribution.observe(rows)) == rows
        assert distribution.to_metadata()[PopulationDistribution.GENDER] == {"Female": 2}

    def test_empty_population_reports_zero_age_buckets_and_empty_categories(self):
        metadata = _distribution_for([])

        assert set(metadata[PopulationDistribution.AGE].values()) == {0}
        assert metadata[PopulationDistribution.GENDER] == {}
        assert metadata[PopulationDistribution.GEOGRAPHY] == {}
