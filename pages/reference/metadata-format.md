---
layout: default
---

# Metadata Format

Metadata is a JSON run summary written by the CLI. It records processing
counts and runtime information; it is not a complete audit log.

## When metadata is written

The `package` and `tokenize` commands write metadata:

- CSV and Parquet outputs get a `<output-stem>.metadata.json` sidecar.
- ZIP output embeds `<output-stem>.metadata.json` in the archive.

`package` ZIP archives also contain the exchange configuration. The `encrypt`
and `decrypt` commands do not write metadata.

The current CLI metadata does not include record-level person data,
timestamps, user identity, input/output paths, or secret hashes. Standard
tokenization runs include aggregate population counts. Library callers can add
their own fields, so protect metadata according to the same operational policy
as the associated token output.

## Schema

The Python CLI emits fields like these:

```json
{
  "Platform": "Python",
  "PythonVersion": "3.11.5",
  "Version": "2.2.1",
  "TotalRows": 101,
  "TotalRowsWithInvalidAttributes": 9,
  "InvalidAttributesByType": {
    "BirthDate": 3,
    "FirstName": 1
  },
  "BlankTokensByRule": {
    "T1": 5,
    "T2": 12
  }
}
```

`Platform` and `Version` identify the producer. Python metadata uses
`PythonVersion`; the Java metadata helper uses `JavaVersion`.

## Field descriptions

| Field                            | Meaning                                                           |
| -------------------------------- | ----------------------------------------------------------------- |
| `Platform`                       | Producer platform, such as `Python` or `Java`                     |
| `PythonVersion` / `JavaVersion`  | Runtime version for the producer platform                         |
| `Version`                        | Open Link Token library/CLI version                               |
| `TotalRows`                      | Number of input records processed                                 |
| `TotalRowsWithInvalidAttributes` | Number of distinct records with one or more invalid attributes    |
| `InvalidAttributesByType`        | Counts of invalid attribute observations, keyed by attribute name |
| `BlankTokensByRule`              | Counts of blank token outputs, keyed by active rule ID            |
| `PopulationDistribution`         | Age, gender, and postal-geography counts for valid input values   |

The runtime fields vary by producer. The processing counters are populated by
the CLI processing path. `PopulationDistribution` is written only for standard
tokenization; runs that use a custom `--config` tokenization file omit it.

## Interpreting the counters

### Invalid attributes

```text
Valid records = TotalRows - TotalRowsWithInvalidAttributes
```

`TotalRowsWithInvalidAttributes` counts each affected record once. A record
with two invalid attributes contributes once to that field and once to each
corresponding `InvalidAttributesByType` count. Therefore, the sum of
`InvalidAttributesByType` values can be greater than
`TotalRowsWithInvalidAttributes`.

The keys in `InvalidAttributesByType` are the attribute names used by the
active token definition; healthy runs can therefore contain zero values.

### Blank tokens

`BlankTokensByRule` counts records for which a rule produced a blank token,
usually because a required value was missing or invalid. The dictionary is
initialized from the active rule definition, so it can contain zero-valued
entries. Rule IDs may be built-in (`T1`–`T5`), optional (`ML1`), or custom.

Disabling ML1 inferencing stops ML1 generation. If an ML1 definition is still
registered by the installed provider, its metadata key may remain with a zero
count.

### Population distribution

`PopulationDistribution` summarizes the composition of the input records sent
to standard tokenization, including records that do not produce valid tokens.
It contains three independent distributions. Each record contributes to a
distribution only when its value for that distribution is present and valid;
missing or invalid values are not counted, so a distribution can sum to less
than `TotalRows`.

| Distribution | Buckets                                                                                                                                                                                                  |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Age`        | `0-9`, `10-19`, … `70-79`, `80+`. Age is completed years on the run's UTC date, computed from `BirthDate`. Birth dates that fail `BirthDate` validation are not counted. All buckets are always present. |
| `Gender`     | Source `Sex`/`Gender` values with surrounding whitespace removed. Values are not normalized, so `M` and `Male` are separate categories. Empty values and the `None` sentinel are not counted.            |
| `Geography`  | First character of a valid postal code: the first ZIP digit (leading zeroes preserved) or the uppercase first letter of a Canadian code. Invalid postal codes are not counted.                           |

Validity follows the same `BirthDate` and `PostalCode` rules used for
tokenization, so partial postal codes such as ZIP-3 values are counted by
their first character. Population counts reuse T1-T5 field validation and
normalization results for each row; fields skipped by token rules are checked
independently without changing token-error statistics.
The distribution contains aggregate counts only, with
no record-level values or identifiers, and does not suppress low-count
buckets. Protect it like the rest of the metadata.

```json
"PopulationDistribution": {
  "Age": {
    "0-9": 6,
    "10-19": 9,
    "20-29": 11,
    "30-39": 19,
    "40-49": 14,
    "50-59": 10,
    "60-69": 9,
    "70-79": 11,
    "80+": 13
  },
  "Gender": {
    "Female": 43,
    "M": 1,
    "Male": 57,
    "f": 1,
    "female": 2,
    "m": 1
  },
  "Geography": {
    "0": 10,
    "1": 11,
    "2": 9,
    "3": 8,
    "4": 12,
    "5": 9,
    "6": 8,
    "7": 7,
    "8": 14,
    "9": 11,
    "H": 1,
    "K": 1,
    "M": 1,
    "T": 1
  }
}
```

## Example

```json
{
  "Platform": "Python",
  "PythonVersion": "3.11.5",
  "Version": "2.2.1",
  "TotalRows": 3,
  "TotalRowsWithInvalidAttributes": 1,
  "InvalidAttributesByType": {
    "BirthDate": 1,
    "PostalCode": 1
  },
  "BlankTokensByRule": {
    "T1": 1,
    "T2": 1,
    "T3": 1,
    "T4": 1,
    "T5": 0
  }
}
```

Store metadata with the corresponding token output when you need processing
statistics for troubleshooting or reproducibility. Metadata cannot decrypt
tokens or reconstruct the source values, but its counts and runtime details
may still be operationally sensitive.

## Related documentation

- [Concepts: Metadata and Audit](../concepts/metadata-and-audit.md)
- [Concepts: Token Rules](../concepts/token-rules.md)
- [Normalization and Validation](../concepts/normalization-and-validation.md)
- [CLI Reference](cli.md)
