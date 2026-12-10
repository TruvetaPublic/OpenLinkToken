---
layout: default
---

# Open Link Token Specification

## Overview

Open Link Token is a privacy-preserving token generation system for deterministic record linkage across datasets. This specification defines the scope, inputs, processing steps, and outputs of the token generation pipeline.

**Purpose:** Generate cryptographically secure tokens from person attributes such that:

- Identical inputs always produce identical deterministic matching values (normal `tokenize`, `tokenize --mode hash-only`, or decrypted)
- One-way tokenized values do not expose the source attributes; encrypted
  package values can be opened only by a holder of the transport key
- Matching can occur on different attribute combinations via default token rules
  (T1–T5) and an optional ONNX-backed ML1 rule; the CLI enables ML1 by default
  when its AI provider is available

**Applicability:** This specification applies to both Java and Python implementations. Cross-language deterministic outputs (tokenized, `--mode hash-only`, and decrypted values where supported) must be byte-identical for the same normalized inputs and secrets.

---

## Scope and Goals

### In Scope

1. **Person attribute normalization**: Transformation of raw input data into canonical forms
2. **Token rule definitions**: Five default rules (T1–T5) combining attributes
   in distinct ways, plus optional ML1 inference (enabled by default by the CLI
   when its provider is available)
3. **Token generation pipeline**: Deterministic transformation of normalized attributes → final tokens
4. **Metadata tracking**: Processing statistics and system info for
   troubleshooting and reproducibility
5. **Error handling**: Behavior when attributes fail validation
6. **Output formats**: CSV and Parquet serialization

### Out of Scope

- User authentication or access control
- Network transport or API specification (see implementation-specific documentation)
- Data backup, archival, or long-term storage strategy
- Performance tuning or optimization parameters (see [Configuration](config/configuration.md))
- Distributed/parallel processing details (handled by PySpark implementation separately)

---

## Input Expectations

### File Formats

**Supported input formats:**

- CSV (comma-separated values, with header row)
- Parquet (columnar binary format)

### Size and Processing Model

Open Link Token is designed for **streaming-style** processing: it reads
records, normalizes/validates, emits up to 6 tokens (T1–T5 plus ML1 when
enabled and valid), and writes output without needing to hold the full dataset
in memory.

**Practical constraints:**

- There is **no fixed maximum file size** imposed by Open Link Token itself; limits are driven by your machine/cluster resources (CPU, memory, disk) and the underlying CSV/Parquet libraries.
- Output size is roughly **up to 6× the number of input rows** (T1–T5 plus
  ML1 when enabled and valid) plus metadata.
- For Parquet, performance and memory usage depend on row group sizing and the reader implementation.

**Recommendations:**

- Prefer **Parquet** for large jobs (faster parsing, smaller I/O, better parallelism).
- Ensure disk space for outputs (tokens + `.metadata.json`).
- For very large datasets, use the **PySpark** integration to scale horizontally.

### Required Attributes

All of the following must be provided per record:

| Attribute      | Type   | Constraints                                  | Examples                                      | Normalization                                                                                                    |
| -------------- | ------ | -------------------------------------------- | --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| **FirstName**  | String | Non-empty after normalization                | "John", "José", "JoAnn"                       | Remove titles/suffixes; remove diacritics and transliterate supported Latin Extended letters to ASCII; uppercase |
| **LastName**   | String | Non-empty after normalization                | "Smith", "O'Brien", "García"                  | Remove suffixes; remove diacritics and transliterate supported Latin Extended letters to ASCII; uppercase        |
| **BirthDate**  | Date   | 1910-01-01 to today                          | "1980-01-15", "01/15/1980", "15.01.1980"      | ISO 8601 YYYY-MM-DD                                                                                              |
| **Sex**        | String | "Male" or "Female" (case-insensitive)        | "M", "F", "male", "FEMALE"                    | Normalize M/male → Male and F/female → Female; token expressions uppercase these values                          |
| **PostalCode** | String | Valid US ZIP or Canadian postal code         | "98004", "K1A 1A1", "98004-1234"              | Remove dashes; pad ZIP to 5 digits                                                                               |
| **SSN**        | String | 9 numeric digits (US Social Security Number) | "123-45-6789" (digits-only inputs normalized) | Remove dashes                                                                                                    |

### Optional Attributes

- **RecordId**: Unique identifier per record (defaults to UUID if omitted)

### Validation Rules

Attributes are validated **after normalization**. See [Concepts: Normalization and Validation](concepts/normalization-and-validation.md) for detailed rules:

- **FirstName/LastName**: At least one alphabetic character after diacritic removal and supported Latin Extended transliteration
- **BirthDate**: Valid date within allowed range
- **Sex**: Exactly "Male" or "Female" after normalization
- **PostalCode**: Valid US ZIP-5 or Canadian postal code format
- **SSN**: Area code ≠ 000/666/900–999; group ≠ 00; serial ≠ 0000; reject common placeholders

If any attribute fails validation, the record is marked invalid in metadata, and affected token rules produce blank tokens.

---

## Processing Steps

### 1. Input Parsing

- Read CSV or Parquet file with header
- Validate schema (all required columns present)
- Stream or batch records (implementation-dependent)

### 2. Attribute Normalization

Each attribute is normalized according to its type:

- **Names** (FirstName, LastName): Remove titles/suffixes, remove diacritics and transliterate supported Latin Extended letters to ASCII, then uppercase
- **BirthDate**: Parse input format (multiple formats supported) → ISO 8601 YYYY-MM-DD
- **Sex**: Parse variants (M/male/Male → Male; F/female/Female → Female)
- **PostalCode**: Remove dashes, zero-pad ZIP codes to 5 digits, uppercase Canadian postal codes
- **SSN**: Remove dashes, validate 9-digit format

**Details:** See [Concepts: Normalization and Validation](concepts/normalization-and-validation.md)

### 3. Attribute Validation

Normalized attributes are validated against business rules:

- Non-empty names
- Valid date ranges
- Valid postal code formats
- SSN validation (area/group/serial constraints)

Invalid records are flagged and tracked in metadata; blank tokens are generated for affected rules.

### 4. Token Rule Application

Apply each enabled token rule independently:

| Rule    | Attributes                                                            | Notes                                                                   |
| ------- | --------------------------------------------------------------------- | ----------------------------------------------------------------------- |
| **T1**  | U(LastName) \| U(FirstName[0]) \| U(Sex) \| BirthDate                 | Standard match; higher recall                                           |
| **T2**  | U(LastName) \| U(FirstName) \| BirthDate \| PostalCode[0:3]           | Geographic variation; uses ZIP-3                                        |
| **T3**  | U(LastName) \| U(FirstName) \| U(Sex) \| BirthDate                    | Higher precision match; full name + sex                                 |
| **T4**  | SocialSecurityNumber \| U(Sex) \| BirthDate                           | Authoritative; uses SSN                                                 |
| **T5**  | U(LastName) \| U(FirstName[0:3]) \| U(Sex)                            | Quick search; no birth date                                             |
| **ML1** | ONNX CLS embedding from PostalCode/Birthdate/GivenName/Surname/Gender | Optional model-based rule; the CLI enables it by default when available |

(U = Uppercase, [0] = first char, [0:3] = first 3 chars)

**Details:** See [Concepts: Token Rules](concepts/token-rules.md) and
[ML1 Model and Rotation](concepts/ml1-model-and-rotation.md).

### 5. Token Encryption / Hash Transformation

Each token rule signature is transformed through the cryptographic pipeline.

ML1 is a special case: with rotation enabled, its provider hashes each
quantized projection with a T1-derived blocking value before returning the
single `ML1` signature. It does not use the standard T1-T5 HMAC pipeline.
See [ML1 Model and Rotation](concepts/ml1-model-and-rotation.md) for the exact
formula and the behavior when T1 cannot be computed.

**Default mode (encrypted):**

```
Signature → SHA-256 → HMAC-SHA256 → AES-256-GCM transform
           → JWE (AES-256-GCM) → Prefix `olt.V1.`
```

Encrypted `olt.V1` token strings are intentionally non-deterministic due to randomized IVs.

**Default `tokenize` mode (optional encryption):**

```
Signature → SHA-256 → HMAC-SHA256 → Base64
```

**`tokenize --mode hash-only`:**

```
Signature → SHA-256 → Lowercase hex
```

**Parameters required:**

- `hashing_secret`: String (8+ characters recommended) used for HMAC
- `encryption_key`: String exactly 32 characters long (or byte array 32 bytes) used for AES-256 encryption

**Details:** See [Security: Cryptographic Building Blocks](security.md#cryptographic-building-blocks)

### 6. Metadata Generation

During processing, Open Link Token tracks:

- **Counts**: Total rows, invalid attributes per type, blank tokens per rule
- **Population distribution** (standard tokenization only): aggregate age,
  gender, and postal-geography counts for every input record
- **System Info**: Platform, producer runtime version, and library version

The CLI writes metadata for `package` and `tokenize` only. CSV and Parquet
outputs receive a `.metadata.json` sidecar; ZIP package output embeds the
metadata file. `encrypt` and `decrypt` do not write metadata. Current CLI
metadata does not contain secret hashes, timestamps, or input/output paths.

**Details:** See [Reference: Metadata Format](reference/metadata-format.md)

---

## Outputs

### Token Output (CSV)

**Schema:**

```
RecordId,RuleId,Token
```

**Columns:**

- `RecordId`: From input (or auto-generated if omitted)
- `RuleId`: Built-in rules (`T1`–`T5`), optional `ML1`, or a configured custom rule
- `Token`: Encrypted `olt.V1.<JWE>` token in encrypted mode; standard T1–T5
  rules produce a Base64 HMAC token in default `tokenize`/decrypted mode; or
  a 64-character lowercase SHA-256 hex token in `tokenize --mode hash-only`
  mode (or an empty string when no token is generated)

**Rows per input record:** Up to five built-in rules plus ML1 when the provider
is enabled and valid; configured rule sets can produce a different number.

**Example (`package` encrypted output):**

```csv
RecordId,RuleId,Token
ID001,T1,olt.V1.<JWE compact serialization>
ID001,T2,olt.V1.<JWE compact serialization>
ID001,T3,olt.V1.<JWE compact serialization>
ID001,T4,olt.V1.<JWE compact serialization>
ID001,T5,olt.V1.<JWE compact serialization>
ID001,ML1,olt.V1.<JWE compact serialization>
```

### Token Output (Parquet)

Same schema as CSV but with native Parquet types:

```
RecordId (string)
RuleId (string)
Token (string)
```

Parquet format includes compression and is suitable for large datasets.

### Metadata Output

**Filename:** `<output_basename>.metadata.json`

**Contents:**

- Processing statistics (record counts, invalid attributes, blank tokens)
- Aggregate population distribution for standard tokenization
  (`PopulationDistribution`)
- System information (platform, Python version, and library version in the
  current Python CLI)
- No secret hashes, timestamps, or input/output paths in current CLI metadata

**Example:**

```json
{
  "Platform": "Python",
  "PythonVersion": "3.11.5",
  "Version": "2.2.1",
  "TotalRows": 100,
  "TotalRowsWithInvalidAttributes": 3,
  "InvalidAttributesByType": {
    "BirthDate": 2,
    "PostalCode": 1
  },
  "BlankTokensByRule": {
    "T1": 2,
    "T2": 1,
    "ML1": 0
  }
}
```

**Details:** See [Reference: Metadata Format](reference/metadata-format.md)

---

## Versioning Notes

### Current Version

**Open Link Token Specification v1.0** (as of 2024)

- 5 token rules (T1–T5) finalized
- Attribute set: FirstName, LastName, BirthDate, Sex, PostalCode, SSN
- Normalization rules documented
- Cryptographic pipeline: SHA-256 → HMAC-SHA256 → AES-256-GCM

### Compatibility

- **Java**: JDK 21+
- **Python**: 3.10+
- **Cross-language parity**: Java and Python implementations MUST produce byte-identical deterministic values (tokenized/`--mode hash-only`/decrypted where supported) for the same normalized inputs

### Future Considerations

This section is **non-normative** (informational) and describes likely evolution areas:

- Extension mechanism for new token rules (ML1+) with explicit cross-language parity requirements
- Support for additional attribute types (e.g., middle name, phone, email) behind versioned schemas
- Metadata schema versioning for forward compatibility
- Formal specification versioning and migration guidance
- Published performance guidance (methodology, baselines by environment)

### Breaking Changes

Any changes to:

- Normalization rules
- Token rule definitions
- Cryptographic algorithms
- Metadata schema

...will require a major version bump and clear migration path.

---

## Cross-References

For deeper information, see:

- **Token Rules**: [Concepts: Token Rules](concepts/token-rules.md)
- **Normalization**: [Concepts: Normalization and Validation](concepts/normalization-and-validation.md)
- **Cryptography & Security**: [Security](security.md)
- **Metadata Fields**: [Reference: Metadata Format](reference/metadata-format.md)
- **Configuration**: [Configuration](config/configuration.md)
- **CLI Usage**: [Running Open Link Token](running-openlinktoken/index.md)
- **Operations**: [Running Batch Jobs](operations/running-batch-jobs.md)

---

## Document History

| Date       | Version | Changes                             |
| ---------- | ------- | ----------------------------------- |
| 2024-01-15 | 1.0     | Initial specification               |
| Planned    | 1.1     | Formalize version field in metadata |
