# SPDX-License-Identifier: MIT

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple, Type

from openlinktoken.attributes.attribute import Attribute
from openlinktoken.attributes.general.record_id_attribute import RecordIdAttribute
from openlinktoken.core.ai.tokens.ml1_inference_config import ML1InferenceConfig
from openlinktoken.crypto.crypto_suite import CryptoSuite
from openlinktoken.tokens.base_token_definition import BaseTokenDefinition
from openlinktoken.tokens.token_definition import TokenDefinition
from openlinktoken.tokens.token_generator import TokenGenerator
from openlinktoken.tokens.token_generator_result import TokenGeneratorResult
from openlinktoken.tokens.tokenizer.sha256_tokenizer import SHA256Tokenizer
from openlinktoken.tokens.tokenizer.tokenizer import Tokenizer
from openlinktoken.tokentransformer.jwe_match_token_formatter import JweMatchTokenFormatter
from openlinktoken.tokentransformer.token_transformer import TokenTransformer
from openlinktoken_cli.io.person_attributes_reader import PersonAttributesReader
from openlinktoken_cli.io.person_attributes_writer import PersonAttributesWriter
from openlinktoken_cli.processor.population_distribution import PopulationDistribution
from openlinktoken_cli.processor.token_constants import TokenConstants
from openlinktoken_cli.util.record_id_hasher import RecordIdHasher

logger = logging.getLogger(__name__)


@dataclass
class _PendingRow:
    """Hold a row whose token output is waiting for a later write operation."""

    row: Dict[str, str]
    row_counter: int
    token_generator_result: TokenGeneratorResult


@dataclass(frozen=True)
class PersonAttributesProcessingSummary:
    """Summary counters for a token generation run."""

    total_rows: int
    total_rows_with_invalid_attributes: int
    invalid_attributes_by_type: Dict[str, int]
    blank_tokens_by_rule: Dict[str, int]
    population_distribution: Optional[Dict[str, Any]] = None


class PersonAttributesProcessor:
    """Process all person attributes.

    This class is used to read person attributes from input source,
    generate tokens for each person record and write the tokens back
    to the output data source.

    Constructor:
        Takes no arguments and returns a new ``PersonAttributesProcessor`` instance.
    """

    TOTAL_ROWS = "TotalRows"
    TOTAL_ROWS_WITH_INVALID_ATTRIBUTES = "TotalRowsWithInvalidAttributes"
    INVALID_ATTRIBUTES_BY_TYPE = "InvalidAttributesByType"
    BLANK_TOKENS_BY_RULE_KEY = "BlankTokensByRule"
    POPULATION_DISTRIBUTION = "PopulationDistribution"

    def __init__(self):
        """Initialize a processor instance without storing instance state.

        Args:
            None.

        Returns:
            None.
        """

    @staticmethod
    def process(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        token_transformer_list: List[TokenTransformer],
        metadata_map: Dict[str, Any] = None,
        encryption_key: str = None,
        ring_id: str = None,
        hash_record_ids: bool = False,
        token_definition: BaseTokenDefinition = None,
        progress_callback=None,
        crypto_suite: CryptoSuite | str | None = None,
    ) -> PersonAttributesProcessingSummary:
        """Read person attributes, generate tokens, and write the result.

        Tokens can optionally be transformed before writing and wrapped in JWE format when a ring ID is provided.
        Record IDs are SHA-256 hashed in the output when hash_record_ids is True.

        Args:
            reader: The reader initialized with the input data source.
            writer: The writer initialized with the output data source.
            token_transformer_list: A list of token transformers.
            metadata_map: Optional metadata map to update with processing statistics.
            encryption_key: Optional encryption key for JWE wrapping (None to skip JWE).
            ring_id: Optional ring ID for JWE wrapping (None to skip JWE).
            hash_record_ids: When True, each record ID is SHA-256 hashed before writing
                             to the output. This is a one-way operation with no traceability.
            token_definition: Optional token definition; the default definition is used when omitted.
            progress_callback: Optional callback for reporting row-processing progress.
            crypto_suite: Optional crypto-suite object or suite ID string selecting the token digest and MAC.

        Returns:
            A summary containing row, invalid-attribute, and blank-token counts.
        """
        token_definition = token_definition or TokenDefinition()
        selected_suite = CryptoSuite.from_id(crypto_suite) if isinstance(crypto_suite, str) else crypto_suite
        return PersonAttributesProcessor._process_with_tokenizer(
            reader,
            writer,
            SHA256Tokenizer(token_transformer_list, crypto_suite=selected_suite),
            token_definition,
            metadata_map,
            encryption_key,
            ring_id,
            hash_record_ids,
            progress_callback,
            selected_suite,
        )

    @staticmethod
    def process_with_tokenizer(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        tokenizer: Tokenizer,
        metadata_map: Dict[str, Any] = None,
        token_definition: BaseTokenDefinition = None,
        progress_callback=None,
    ) -> PersonAttributesProcessingSummary:
        """Read person attributes, generate tokens with the provided tokenizer, and write the result.

        Use this overload when full control over the tokenization strategy is needed,
        for example passing a PassthroughTokenizer for demo mode.

        Args:
            reader: The reader initialized with the input data source.
            writer: The writer initialized with the output data source.
            tokenizer: The tokenizer to use (e.g. SHA256Tokenizer or PassthroughTokenizer).
            metadata_map: Optional metadata map to update with processing statistics.
            token_definition: Optional token definition; the default definition is used when omitted.
            progress_callback: Optional callback for reporting row-processing progress.

        Returns:
            A summary containing row, invalid-attribute, and blank-token counts.
        """
        token_definition = token_definition or TokenDefinition()
        return PersonAttributesProcessor._process_with_tokenizer(
            reader,
            writer,
            tokenizer,
            token_definition,
            metadata_map,
            progress_callback=progress_callback,
        )

    @staticmethod
    def _process_with_tokenizer(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        tokenizer: Tokenizer,
        token_definition: BaseTokenDefinition,
        metadata_map: Dict[str, Any] = None,
        encryption_key: str = None,
        ring_id: str = None,
        hash_record_ids: bool = False,
        progress_callback=None,
        crypto_suite: CryptoSuite | None = None,
    ) -> PersonAttributesProcessingSummary:
        """Core row-processing logic shared by all process() overloads.

        Args:
            reader: The reader initialized with the input data source.
            writer: The writer initialized with the output data source.
            tokenizer: The tokenizer instance to use.
            token_definition: The token definition instance.
            metadata_map: Optional metadata map to update with processing statistics.
            encryption_key: Optional encryption key for JWE wrapping.
            ring_id: Optional ring ID for JWE wrapping.
            hash_record_ids: When True, each record ID is SHA-256 hashed before writing.
            progress_callback: Optional callback for reporting row-processing progress.
            crypto_suite: Optional crypto-suite object selecting the JWE token format.

        Returns:
            A summary containing row, invalid-attribute, and blank-token counts.
        """
        field_registry = getattr(token_definition, "field_registry", None)
        token_generator = TokenGenerator(token_definition, tokenizer, field_registry=field_registry)

        row_counter = 0
        invalid_attribute_count: Dict[str, int] = PersonAttributesProcessor._initialize_invalid_attribute_count(
            token_definition
        )
        blank_tokens_by_rule_count: Dict[str, int] = PersonAttributesProcessor._initialize_blank_tokens_by_rule_count(
            token_definition
        )

        # Cache JWE formatters if encryption is enabled
        jwe_formatters = PersonAttributesProcessor._initialize_jwe_formatters(
            token_definition,
            encryption_key,
            ring_id,
            crypto_suite,
        )

        # Population distributions describe the standard T1-T5 input population only;
        # config-driven (custom) token definitions are excluded.
        population_distribution = (
            PopulationDistribution(field_registry=token_generator.field_registry)
            if isinstance(token_definition, TokenDefinition)
            else None
        )

        try:
            row_counter, total_invalid_rows = PersonAttributesProcessor._process_rows(
                reader,
                writer,
                token_generator,
                invalid_attribute_count,
                blank_tokens_by_rule_count,
                encryption_key,
                ring_id,
                jwe_formatters,
                hash_record_ids,
                progress_callback,
                population_distribution,
            )

        except Exception as error:
            logger.error("Error processing records: %s", error)
            raise

        logger.info(f"Processed a total of {row_counter:,} records")

        # Log invalid attribute statistics in alphabetical order
        for attribute_name, count in sorted(invalid_attribute_count.items()):
            logger.info(f"Total invalid Attribute count for [{attribute_name}]: {count:,}")

        logger.info(f"Total number of rows with invalid attributes: {total_invalid_rows:,}")

        # Log blank token statistics in alphabetical order
        for rule_id, count in sorted(blank_tokens_by_rule_count.items()):
            logger.info(f"Total blank tokens for rule [{rule_id}]: {count:,}")

        total_blank_tokens = sum(blank_tokens_by_rule_count.values())
        logger.info(f"Total blank tokens generated: {total_blank_tokens:,}")

        population_metadata = population_distribution.to_metadata() if population_distribution else None

        # Update metadata if provided
        if metadata_map is not None:
            metadata_map[PersonAttributesProcessor.TOTAL_ROWS] = row_counter
            metadata_map[PersonAttributesProcessor.TOTAL_ROWS_WITH_INVALID_ATTRIBUTES] = total_invalid_rows
            # Alphabetize attribute and token rule keys for deterministic metadata output
            metadata_map[PersonAttributesProcessor.INVALID_ATTRIBUTES_BY_TYPE] = dict(
                sorted(invalid_attribute_count.items())
            )
            metadata_map[PersonAttributesProcessor.BLANK_TOKENS_BY_RULE_KEY] = dict(
                sorted(blank_tokens_by_rule_count.items())
            )
            if population_metadata is not None:
                metadata_map[PersonAttributesProcessor.POPULATION_DISTRIBUTION] = population_metadata

        return PersonAttributesProcessingSummary(
            total_rows=row_counter,
            total_rows_with_invalid_attributes=total_invalid_rows,
            invalid_attributes_by_type=dict(sorted(invalid_attribute_count.items())),
            blank_tokens_by_rule=dict(sorted(blank_tokens_by_rule_count.items())),
            population_distribution=population_metadata,
        )

    @staticmethod
    def _write_tokens(
        writer: PersonAttributesWriter,
        row: Dict[object, str],
        row_counter: int,
        token_generator_result: TokenGeneratorResult,
        encryption_key: str = None,
        ring_id: str = None,
        jwe_formatters: Dict[str, JweMatchTokenFormatter] = None,
        hash_record_ids: bool = False,
    ) -> None:
        """Write tokens to the output writer, optionally wrapping them in JWE format.

        Record IDs are hashed when ``hash_record_ids`` is True.

        Args:
            writer: The writer to write tokens to.
            row: The original row data.
            row_counter: The current row number.
            token_generator_result: The result from token generation.
            encryption_key: Optional encryption key for JWE wrapping (None to skip JWE).
            ring_id: Optional ring ID for JWE wrapping (None to skip JWE).
            jwe_formatters: Optional cached JWE formatters.
            hash_record_ids: When True, each record ID is SHA-256 hashed before writing.

        Returns:
            None.
        """
        # Sort token IDs for consistent output
        token_ids = sorted(token_generator_result.tokens.keys())

        # In config-driven mode the row is keyed by unique RecordIdAttribute subclasses,
        # so scan for any subclass key before falling back to a random UUID.
        record_id = row.get(RecordIdAttribute) or row.get("RecordId")
        if record_id is None or record_id == "":
            for key in row:
                if isinstance(key, type) and issubclass(key, RecordIdAttribute):
                    record_id = row[key]
                    break
        if record_id is None or record_id == "":
            record_id = str(uuid.uuid4())

        # Hash the record ID when requested (no mapping file — intentionally no traceability)
        if hash_record_ids:
            record_id = RecordIdHasher.hash(record_id)

        for token_id in token_ids:
            token = token_generator_result.tokens[token_id]

            # Apply JWE wrapping if encryption key and ring ID are provided
            if encryption_key and ring_id and token:
                jwe_formatter = (jwe_formatters or {}).get(token_id)
                if jwe_formatter:
                    try:
                        token = jwe_formatter.transform(token)
                    except Exception as e:
                        error_msg = f"Error wrapping token in JWE format for row {row_counter:,}, rule {token_id}"
                        logger.error(error_msg)
                        raise RuntimeError(error_msg) from e

            row_result = {
                TokenConstants.RULE_ID: token_id,
                TokenConstants.TOKEN: token,
                TokenConstants.RECORD_ID: record_id,
            }

            try:
                writer.write_attributes(row_result)
            except IOError:
                logger.error("Error writing attributes to file for row %s", f"{row_counter:,}")

    @staticmethod
    def _initialize_jwe_formatters(
        token_definition: TokenDefinition,
        encryption_key: str,
        ring_id: str,
        crypto_suite: CryptoSuite | None = None,
    ) -> Dict[str, JweMatchTokenFormatter]:
        """Initialize per-token JWE formatters when encryption is configured.

        Args:
            token_definition: Token definition containing the token identifiers to format.
            encryption_key: Key used to encrypt formatted tokens.
            ring_id: Ring identifier included in each formatted token.
            crypto_suite: Optional crypto suite selecting the JWE token format.

        Returns:
            A mapping from token identifiers to initialized JWE formatters.
            The mapping is empty when encryption is disabled.
        """
        jwe_formatters: Dict[str, JweMatchTokenFormatter] = {}
        if not (encryption_key and ring_id):
            return jwe_formatters

        for token_id in token_definition.get_token_identifiers():
            try:
                jwe_formatters[token_id] = JweMatchTokenFormatter(
                    encryption_key,
                    ring_id,
                    token_id,
                    "org.openlinktoken",
                    crypto_suite=crypto_suite,
                )
            except Exception as e:
                error_msg = f"Failed to initialize JWE formatter for token rule {token_id}"
                logger.error(error_msg)
                raise RuntimeError(error_msg) from e

        return jwe_formatters

    @staticmethod
    def _process_rows(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        token_generator: TokenGenerator,
        invalid_attribute_count: Dict[str, int],
        blank_tokens_by_rule_count: Dict[str, int],
        encryption_key: str,
        ring_id: str,
        jwe_formatters: Dict[str, JweMatchTokenFormatter],
        hash_record_ids: bool = False,
        progress_callback=None,
        population_distribution: Optional[PopulationDistribution] = None,
    ) -> Tuple[int, int]:
        """
        Process rows with either batched or standard token generation based on ML1 configuration.

        Args:
            reader: Reader that supplies input person-attribute rows.
            writer: Writer that receives processed token rows.
            token_generator: TokenGenerator used to create token signatures and token values.
            invalid_attribute_count: Number of invalid attribute items.
            blank_tokens_by_rule_count: Number of blank tokens by rule items.
            encryption_key: Key used to encrypt or decrypt the payload.
            ring_id: Identifier of the key or token ring to retrieve.
            jwe_formatters: Mapping from token rule identifiers to the JWE formatters used to wrap tokens.
            hash_record_ids: Whether record identifiers should be hashed in the output.
            progress_callback: Callback invoked with updates as processing advances.
            population_distribution: Optional collector sharing each row's field results.

        Returns:
            Processed rows with either batched or standard token generation based on ML1 configuration.
        """
        if ML1InferenceConfig.is_enabled():
            return PersonAttributesProcessor._process_rows_with_batched_ml1(
                reader,
                writer,
                token_generator,
                invalid_attribute_count,
                blank_tokens_by_rule_count,
                encryption_key,
                ring_id,
                jwe_formatters,
                hash_record_ids,
                progress_callback,
                population_distribution,
            )
        return PersonAttributesProcessor._process_rows_without_batched_ml1(
            reader,
            writer,
            token_generator,
            invalid_attribute_count,
            blank_tokens_by_rule_count,
            encryption_key,
            ring_id,
            jwe_formatters,
            hash_record_ids,
            progress_callback,
            population_distribution,
        )

    @staticmethod
    def _process_rows_without_batched_ml1(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        token_generator: TokenGenerator,
        invalid_attribute_count: Dict[str, int],
        blank_tokens_by_rule_count: Dict[str, int],
        encryption_key: str,
        ring_id: str,
        jwe_formatters: Dict[str, JweMatchTokenFormatter],
        hash_record_ids: bool = False,
        progress_callback=None,
        population_distribution: Optional[PopulationDistribution] = None,
    ) -> Tuple[int, int]:
        """
        Process rows in standard per-row token generation mode.

        Args:
            reader: Reader that supplies input person-attribute rows.
            writer: Writer that receives processed token rows.
            token_generator: TokenGenerator used to create token signatures and token values.
            invalid_attribute_count: Number of invalid attribute items.
            blank_tokens_by_rule_count: Number of blank tokens by rule items.
            encryption_key: Key used to encrypt or decrypt the payload.
            ring_id: Identifier of the key or token ring to retrieve.
            jwe_formatters: Mapping from token rule identifiers to the JWE formatters used to wrap tokens.
            hash_record_ids: Whether record identifiers should be hashed in the output.
            progress_callback: Callback invoked with updates as processing advances.
            population_distribution: Optional collector sharing each row's field results.

        Returns:
            Processed rows in standard per-row token generation mode.
        """
        row_counter = 0
        invalid_row_count = 0
        last_reported_count = 0
        for row in reader:
            row_counter += 1
            token_generator_result = token_generator.get_all_tokens_via_field_id(row)
            if population_distribution is not None:
                population_distribution.add(row, token_generator_result)
            if PersonAttributesProcessor._keep_track_of_invalid_attributes(
                token_generator_result,
                row_counter,
                invalid_attribute_count,
            ):
                invalid_row_count += 1
            PersonAttributesProcessor._keep_track_of_blank_tokens(
                token_generator_result,
                row_counter,
                blank_tokens_by_rule_count,
            )
            PersonAttributesProcessor._write_tokens(
                writer,
                row,
                row_counter,
                token_generator_result,
                encryption_key,
                ring_id,
                jwe_formatters,
                hash_record_ids,
            )
            if row_counter % 10000 == 0:
                logger.info(f"Processed {row_counter:,} records")
            if row_counter % 10 == 0:
                if progress_callback is not None:
                    progress_callback(row_counter)
                    last_reported_count = row_counter
        if progress_callback is not None and row_counter != last_reported_count:
            progress_callback(row_counter)
        return row_counter, invalid_row_count

    @staticmethod
    def _process_rows_with_batched_ml1(
        reader: PersonAttributesReader,
        writer: PersonAttributesWriter,
        token_generator: TokenGenerator,
        invalid_attribute_count: Dict[str, int],
        blank_tokens_by_rule_count: Dict[str, int],
        encryption_key: str,
        ring_id: str,
        jwe_formatters: Dict[str, JweMatchTokenFormatter],
        hash_record_ids: bool = False,
        progress_callback=None,
        population_distribution: Optional[PopulationDistribution] = None,
    ) -> Tuple[int, int]:
        """
        Process rows using batched ML1 ONNX inference while retaining streaming output behavior.

        Args:
            reader: Reader that supplies input person-attribute rows.
            writer: Writer that receives processed token rows.
            token_generator: TokenGenerator used to create token signatures and token values.
            invalid_attribute_count: Number of invalid attribute items.
            blank_tokens_by_rule_count: Number of blank tokens by rule items.
            encryption_key: Key used to encrypt or decrypt the payload.
            ring_id: Identifier of the key or token ring to retrieve.
            jwe_formatters: Mapping from token rule identifiers to the JWE formatters used to wrap tokens.
            hash_record_ids: Whether record identifiers should be hashed in the output.
            progress_callback: Callback invoked with updates as processing advances.
            population_distribution: Optional collector sharing each row's field results.

        Returns:
            Processed rows using batched ML1 ONNX inference while retaining streaming output behavior.
        """
        row_counter = 0
        invalid_row_count = 0
        last_reported_count = 0
        ml1_batch_size = ML1InferenceConfig.get_batch_size()
        pending_rows: List[_PendingRow] = []

        for row in reader:
            row_counter += 1
            token_generator_result = token_generator.generate_tokens_excluding_via_field_id(row, {"ML1"})
            if population_distribution is not None:
                population_distribution.add(row, token_generator_result)
            pending_rows.append(
                _PendingRow(
                    row=row,
                    row_counter=row_counter,
                    token_generator_result=token_generator_result,
                )
            )

            if len(pending_rows) >= ml1_batch_size:
                ml1_signatures = PersonAttributesProcessor._infer_ml1_batch(pending_rows)
                invalid_row_count += PersonAttributesProcessor._flush_pending_rows(
                    writer,
                    token_generator,
                    invalid_attribute_count,
                    blank_tokens_by_rule_count,
                    encryption_key,
                    ring_id,
                    jwe_formatters,
                    pending_rows,
                    ml1_signatures,
                    hash_record_ids,
                )
                # Callback fires after writes have been flushed.
                if progress_callback is not None:
                    progress_callback(row_counter)
                last_reported_count = row_counter

            if row_counter % 10000 == 0:
                logger.info(f"Processed {row_counter:,} records")

        if pending_rows:
            ml1_signatures = PersonAttributesProcessor._infer_ml1_batch(pending_rows)
            invalid_row_count += PersonAttributesProcessor._flush_pending_rows(
                writer,
                token_generator,
                invalid_attribute_count,
                blank_tokens_by_rule_count,
                encryption_key,
                ring_id,
                jwe_formatters,
                pending_rows,
                ml1_signatures,
                hash_record_ids,
            )

        if progress_callback is not None and row_counter != last_reported_count:
            progress_callback(row_counter)

        return row_counter, invalid_row_count

    @staticmethod
    def _infer_ml1_batch(pending_rows: List[_PendingRow]) -> List[Optional[str]]:
        """
        Generate ML1 signatures for pending rows without writing output.

        Args:
            pending_rows: Sequence of pending rows values to process.

        Returns:
            Generated ML1 signatures for pending rows without writing output.
        """
        signatures: List[Optional[str]] = [None] * len(pending_rows)
        inference_provider = TokenGenerator.get_inference_provider()
        if inference_provider is None or not inference_provider.is_enabled():
            return signatures

        rows = [pending_row.row for pending_row in pending_rows]
        batch_result = inference_provider.generate_batch(rows)
        return [
            batch_result.signatures[i] if i < len(batch_result.signatures) else None for i in range(len(pending_rows))
        ]

    @staticmethod
    def _flush_pending_rows(
        writer: PersonAttributesWriter,
        token_generator: TokenGenerator,
        invalid_attribute_count: Dict[str, int],
        blank_tokens_by_rule_count: Dict[str, int],
        encryption_key: str,
        ring_id: str,
        jwe_formatters: Dict[str, JweMatchTokenFormatter],
        pending_rows: List[_PendingRow],
        ml1_signatures: List[Optional[str]],
        hash_record_ids: bool = False,
    ) -> int:
        """
        Apply ML1 results, update statistics, and write pending rows.

        Args:
            writer: Writer that receives processed token rows.
            token_generator: TokenGenerator used to create token signatures and token values.
            invalid_attribute_count: Number of invalid attribute items.
            blank_tokens_by_rule_count: Number of blank tokens by rule items.
            encryption_key: Key used to encrypt or decrypt the payload.
            ring_id: Identifier of the key or token ring to retrieve.
            jwe_formatters: Mapping from token rule identifiers to the JWE formatters used to wrap tokens.
            pending_rows: Sequence of pending rows values to process.
            ml1_signatures: Sequence of ml1 signatures values to process.
            hash_record_ids: Whether record identifiers should be hashed in the output.

        Returns:
            Applied ML1 results, update statistics, and write pending rows.
        """
        invalid_row_count = 0
        for i, pending_row in enumerate(pending_rows):
            ml1_signature = ml1_signatures[i] if i < len(ml1_signatures) else None
            if ml1_signature:
                token_generator.store_raw_token(
                    pending_row.token_generator_result,
                    "ML1",
                    ml1_signature,
                )

            if PersonAttributesProcessor._keep_track_of_invalid_attributes(
                pending_row.token_generator_result,
                pending_row.row_counter,
                invalid_attribute_count,
            ):
                invalid_row_count += 1
            PersonAttributesProcessor._keep_track_of_blank_tokens(
                pending_row.token_generator_result,
                pending_row.row_counter,
                blank_tokens_by_rule_count,
            )
            PersonAttributesProcessor._write_tokens(
                writer,
                pending_row.row,
                pending_row.row_counter,
                pending_row.token_generator_result,
                encryption_key,
                ring_id,
                jwe_formatters,
                hash_record_ids,
            )

        pending_rows.clear()
        return invalid_row_count

    @staticmethod
    def _keep_track_of_invalid_attributes(
        token_generator_result: TokenGeneratorResult,
        row_counter: int,
        invalid_attribute_count: Dict[str, int],
    ) -> bool:
        """Keep track of invalid attributes for logging purposes.

        Args:
            token_generator_result: The result from token generation.
            row_counter: The current row number.
            invalid_attribute_count: Dictionary to track invalid attribute counts.

        Returns:
            ``True`` when invalid attributes are present, or ``False`` otherwise.
        """
        if token_generator_result.invalid_attributes:
            logger.info(f"Invalid Attributes for row {row_counter:,}: {token_generator_result.invalid_attributes}")

            for invalid_attribute in token_generator_result.invalid_attributes:
                invalid_attribute_count.setdefault(invalid_attribute, 0)
                invalid_attribute_count[invalid_attribute] += 1
            return True
        return False

    @staticmethod
    def _keep_track_of_blank_tokens(
        token_generator_result: TokenGeneratorResult,
        row_counter: int,
        blank_token_count_by_rule: Dict[str, int],
    ) -> None:
        """Keep track of blank tokens for logging purposes.

        Args:
            token_generator_result: The result from token generation.
            row_counter: The current row number.
            blank_token_count_by_rule: Dictionary to track blank token counts by rule.

        Returns:
            None.
        """
        if token_generator_result.blank_tokens_by_rule:
            logger.debug(f"Blank tokens for row {row_counter:,}: {token_generator_result.blank_tokens_by_rule}")

            for rule_id in token_generator_result.blank_tokens_by_rule:
                blank_token_count_by_rule[rule_id] = blank_token_count_by_rule.get(rule_id, 0) + 1

    @staticmethod
    def _initialize_invalid_attribute_count(
        token_definition: TokenDefinition,
    ) -> Dict[str, int]:
        """Initialize the invalid attribute count dictionary with attributes used in the token definition set to 0.
        This ensures that all attribute types used in token generation appear in the metadata
        even in happy path scenarios.

        Args:
            token_definition: The token definition containing all token rules and their attribute expressions

        Returns:
            A dictionary with all attribute names used in token definitions initialized to 0

        """
        invalid_attribute_count: Dict[str, int] = {}
        attribute_classes: Set[Type[Attribute]] = set()

        # Collect all unique attribute classes from all token definitions
        for token_id in token_definition.get_token_identifiers():
            expressions = token_definition.get_token_definition(token_id)
            if expressions:
                for expr in expressions:
                    attribute_classes.add(expr.attribute_class)

        # Create instances and get names
        for attr_class in attribute_classes:
            try:
                attribute = attr_class()
                invalid_attribute_count[attribute.get_name()] = 0
            except Exception as e:
                logger.warning(f"Failed to instantiate attribute class: {attr_class.__name__}: {e}")

        return invalid_attribute_count

    @staticmethod
    def _initialize_blank_tokens_by_rule_count(
        token_definition: TokenDefinition,
    ) -> Dict[str, int]:
        """Initialize the blank tokens by rule count dictionary with all token identifiers set to 0.
        This ensures that all token rules appear in the metadata even in happy path scenarios.

        Args:
            token_definition: The token definition containing all token identifiers

        Returns:
            A dictionary with all token identifiers initialized to 0

        """
        blank_tokens_by_rule_count: Dict[str, int] = {}
        for token_id in token_definition.get_token_identifiers():
            blank_tokens_by_rule_count[token_id] = 0
        return blank_tokens_by_rule_count
