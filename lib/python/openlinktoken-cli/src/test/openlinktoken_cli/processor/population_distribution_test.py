# SPDX-License-Identifier: MIT

from datetime import date

import pytest

from openlinktoken_cli.processor.population_distribution import PopulationDistribution

REFERENCE_DATE = date(2026, 6, 15)
AGE_BUCKETS = ["0-9", "10-19", "20-29", "30-39", "40-49", "50-59", "60-69", "70-79", "80+"]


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
    def test_missing_or_invalid_birth_date_is_not_counted(self, birth_date):
        row = {} if birth_date is None else {"BirthDate": birth_date}

        age = _distribution_for([row])[PopulationDistribution.AGE]

        assert sum(age.values()) == 0

    def test_age_reports_every_bucket_in_order_including_zero_counts(self):
        age = _distribution_for([{"BirthDate": "2000-01-01"}])[PopulationDistribution.AGE]

        assert list(age) == AGE_BUCKETS
        assert age["20-29"] == 1

    def test_gender_uses_sex_attribute_validation_and_normalization(self):
        rows = [
            {"Sex": "Male"},
            {"Sex": " Male "},
            {"Sex": "M"},
            {"Sex": "m"},
            {"Sex": "Female"},
            {"Sex": "female"},
            {"Sex": "F"},
            {"Sex": "f"},
            {"Sex": "Other"},
            {"Sex": "MALE"},
        ]

        gender = _distribution_for(rows)[PopulationDistribution.GENDER]

        assert gender == {"Female": 4, "Male": 4}

    @pytest.mark.parametrize("sex", [None, "", "   ", "None", "Other", "MALE"])
    def test_missing_gender_is_not_counted(self, sex):
        row = {} if sex is None else {"Sex": sex}

        gender = _distribution_for([row])[PopulationDistribution.GENDER]

        assert gender == {}

    @pytest.mark.parametrize(
        "postal_code, prefix",
        [
            ("02138", "0"),  # leading zero preserved
            ("02138-1234", "0"),
            ("021381234", "0"),
            ("980", "9"),  # partial ZIP accepted by PostalCode validation
            ("98052", "9"),
            ("M5V 3L9", "M"),
            ("m5v3l9", "M"),  # Canadian letters are reported uppercase
            ("J1X", "J"),  # partial Canadian postal code
        ],
    )
    def test_valid_postal_codes_use_first_character(self, postal_code, prefix):
        geography = _distribution_for([{"PostalCode": postal_code}])[PopulationDistribution.GEOGRAPHY]

        assert geography == {prefix: 1}

    @pytest.mark.parametrize("postal_code", ["12345", "00000", "H0H 0H0", None, "", "None", "ABCDE", "SW1A 1AA"])
    def test_missing_or_invalid_postal_codes_are_not_counted(self, postal_code):
        row = {} if postal_code is None else {"PostalCode": postal_code}

        geography = _distribution_for([row])[PopulationDistribution.GEOGRAPHY]

        assert geography == {}

    def test_empty_population_reports_zero_age_buckets_and_empty_categories(self):
        metadata = _distribution_for([])

        assert set(metadata[PopulationDistribution.AGE].values()) == {0}
        assert metadata[PopulationDistribution.GENDER] == {}
        assert metadata[PopulationDistribution.GEOGRAPHY] == {}
