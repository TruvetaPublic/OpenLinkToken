"""Interoperability tests for Open Link Token Java core library and Python CLI.

These tests validate token, exchange, and ML1 parity surfaces:
- the Python library reproduces the deterministic fixture values already asserted by
  the Java core-library integration test
- the Python CLI `tokenize` output with ML1 disabled matches a thin Java harness
  that uses the Java core library directly
- Java and Python exchange envelope helpers decrypt each other's legacy and
  version-two envelopes
- the Python ML1 provider and Python CLI output agree, while the provider is
  compared directly with the Java ML1 harness
"""

import base64
import csv
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict

# Add Python library to path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "lib/python/openlinktoken/src/main"))
sys.path.insert(0, str(PROJECT_ROOT / "lib/python/openlinktoken-core-ai/src/main"))

from openlinktoken.core.ai.tokens.ml1_inference_config import ML1InferenceConfig  # noqa: E402
from openlinktoken.core.ai.tokens.ml1_onnx_signature_provider import ML1OnnxSignatureProvider  # noqa: E402
from openlinktoken.core.ai.tokens.rotation_config import RotationConfig  # noqa: E402
from openlinktoken.crypto.crypto_suite import CryptoSuite  # noqa: E402
from openlinktoken.ec_key_utils import generate_key_pair  # noqa: E402
from openlinktoken.exchange_config import (  # noqa: E402
    derive_transport_encryption_key,
    resolve_exchange_config,
)
from openlinktoken.exchange_jwe import build_exchange_envelope  # noqa: E402
from openlinktoken.exchange_kem import (  # noqa: E402
    build_exchange_envelope_v2,
)
from openlinktoken.exchange_key_bundle import generate_exchange_key_bundle  # noqa: E402

# These fixture values are intentionally kept aligned with the Java
# TokenGeneratorIntegrationTest so this interop job verifies the same
# deterministic library-level behavior from the Python side.
EXPECTED_TOKENS = {
    "T1": "02292af14559b4c2a28a772536b81760ad7b8ebac8ce49e8450ca0fa5044e37f",
    "T2": "0000000000000000000000000000000000000000000000000000000000000000",
    "T3": "a76c3bff664bec8d0f77b4b47ad555d212dc671949ed3cf1c1edef68733835b2",
    "T4": "21c3cf1fdb4fd45197e5def14d0228d26c56bcec1b8641079f9b9ec24f9a6a0b",
    "T5": "3756556f2323148cb57e1e13b1abcd457e1c1706a84ae83d522a3fc0ad43506d",
}

EXPECTED_SAMPLE_METADATA = {
    "TotalRows": 2,
    "TotalRowsWithInvalidAttributes": 2,
    "InvalidAttributesByType": {
        "BirthDate": 1,
        "FirstName": 0,
        "LastName": 0,
        "PostalCode": 0,
        "Sex": 0,
        "SocialSecurityNumber": 1,
    },
    "BlankTokensByRule": {
        "T1": 1,
        "T2": 1,
        "T3": 1,
        "T4": 2,
        "T5": 0,
    },
}

EXCHANGE_HASHING_SECRET = b"0123456789abcdef0123456789abcdef"
EXCHANGE_ROTATION_IV = b"interop-rotation-iv"
EXCHANGE_CREATED_AT = "2026-03-12T00:00:00Z"
EXCHANGE_DIMENSION_BIAS = [0.1, -0.2]


class InteroperabilityTooling:
    """Provide shared paths and test credentials for interoperability checks.

    Args:
        None; the constructor takes no arguments.

    Returns:
        An instance initialized with the repository root and sample CSV path.
    """

    HASHING_KEY = "TestHashingKey123456789012345678"
    JAVA_MAIN_CLASS = "org.openlinktoken.tools.TokenizeInteropHarness"

    def __init__(self):
        """Initialize shared repository paths used by interoperability tools.

        Args:
            None; this initializer takes no arguments beyond ``self``.

        Returns:
            None.
        """
        self.project_root = PROJECT_ROOT
        self.sample_csv = self.project_root / "resources/interoperability_sample.csv"


class PythonCLI(InteroperabilityTooling):
    """Wrap the Python Open Link Token CLI for interoperability checks.

    Args:
        None; the inherited constructor takes no arguments.

    Returns:
        A Python CLI wrapper initialized with shared repository paths.
    """

    @staticmethod
    def _python_executable() -> str:
        """Use the active virtualenv interpreter when available."""
        virtual_env = os.environ.get("VIRTUAL_ENV")
        if virtual_env:
            virtual_env_python = Path(virtual_env) / "bin/python"
            if virtual_env_python.exists():
                return str(virtual_env_python)
        return sys.executable

    def _build_env(self, home_dir: Path | None = None) -> Dict[str, str]:
        """Build the environment needed to execute the Python CLI module."""
        pythonpath_entries = [
            str(self.project_root / "lib/python/openlinktoken/src/main"),
            str(self.project_root / "lib/python/openlinktoken-cli/src/main"),
        ]
        existing_pythonpath = os.environ.get("PYTHONPATH")
        if existing_pythonpath:
            pythonpath_entries.append(existing_pythonpath)

        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(pythonpath_entries),
        }
        if home_dir is not None:
            env["HOME"] = str(home_dir)
        return env

    def run(self, *args: str, home_dir: Path | None = None) -> subprocess.CompletedProcess:
        """Run the Python CLI through its module entrypoint."""
        cmd = [
            self._python_executable(),
            "-m",
            "openlinktoken_cli.main",
            "--no-update-check",
            *args,
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=self.project_root,
            env=self._build_env(home_dir=home_dir),
            check=False,
        )

        if result.returncode != 0:
            print(f"Open Link Token-Python stderr: {result.stderr}")
            print(f"Open Link Token-Python stdout: {result.stdout}")
            raise RuntimeError(f"Open Link Token-Python failed with return code {result.returncode}: {result.stderr}")

        return result

    def _bootstrap_exchange_config(
        self,
        workspace_root: Path,
        crypto_suite: CryptoSuite = CryptoSuite.default(),
        rotation_iv: str | None = None,
    ) -> tuple[Path, Path]:
        """Create exchange artifacts for the current CLI tokenize contract.

        Args:
            workspace_root: Directory in which to create the exchange and local keys.
            crypto_suite: Suite used to generate the keys and exchange config; defaults to the default suite.
            rotation_iv: Optional rotation IV to include in the exchange config.

        Returns:
            Paths to the generated exchange config and sender private key.
        """
        suite_suffix = crypto_suite.suite_id.replace("-", "_")
        recipient_name = f"interop-recipient-{suite_suffix}"
        sender_name = f"interop-sender-{suite_suffix}"
        key_suffix = "bundle.json" if crypto_suite.exchange_config_version == 2 else "pem"
        recipient_public_key = workspace_root / ".openlinktoken" / f"{recipient_name}.public.{key_suffix}"
        sender_private_key = workspace_root / ".openlinktoken" / f"{sender_name}.private.{key_suffix}"
        exchange_config = workspace_root / f"{crypto_suite.suite_id}.interop.exchange.json"

        self.run(
            "generate-key-pair",
            "--name",
            recipient_name,
            "--crypto-suite",
            crypto_suite.suite_id,
            home_dir=workspace_root,
        )
        initiate_exchange_args = [
            "initiate-exchange",
            "--crypto-suite",
            crypto_suite.suite_id,
            "--name",
            sender_name,
            "--public-key",
            str(recipient_public_key),
            "--output",
            str(exchange_config),
            "--hashingsecret",
            self.HASHING_KEY,
        ]
        if rotation_iv is not None:
            initiate_exchange_args.extend(["--rotation-iv", rotation_iv])
        self.run(
            *initiate_exchange_args,
            home_dir=workspace_root,
        )

        return exchange_config, sender_private_key

    def generate_tokenized_output(
        self,
        input_file: Path,
        output_file: Path,
        crypto_suite: CryptoSuite = CryptoSuite.default(),
        enable_inferencing: bool = False,
    ) -> subprocess.CompletedProcess:
        """Run the Python CLI `tokenize` command and write CSV output.

        Args:
            input_file: CSV file to tokenize.
            output_file: Destination path for the tokenized CSV.
            crypto_suite: Suite used for the exchange and tokenization; defaults to the default suite.
            enable_inferencing: Whether to enable inference and include its rotation IV.

        Returns:
            Completed subprocess result for the Python CLI invocation.
        """
        workspace_root = output_file.parent
        exchange_config, private_key = self._bootstrap_exchange_config(
            workspace_root,
            crypto_suite=crypto_suite,
            rotation_iv=RotationConfig.DEFAULT_IV if enable_inferencing else None,
        )
        tokenize_args = [
            "tokenize",
            "-i",
            str(input_file),
            "-o",
            str(output_file),
        ]
        if not enable_inferencing:
            tokenize_args.append("--disable-inferencing")
        tokenize_args.extend(
            [
                "--exchange-config",
                str(exchange_config),
                "--private-key",
                str(private_key),
            ]
        )
        return self.run(*tokenize_args, home_dir=workspace_root)


class JavaLibraryHarness(InteroperabilityTooling):
    """Run a thin Java harness built on the Java core library API.

    Args:
        None; the inherited constructor takes no arguments.

    Returns:
        A Java library harness initialized with shared repository paths.
    """

    def generate_tokenized_output(
        self,
        input_file: Path,
        output_file: Path,
        crypto_suite: CryptoSuite = CryptoSuite.default(),
    ) -> subprocess.CompletedProcess:
        """Run the Java harness that emits tokenize-compatible CSV output.

        Args:
            input_file: CSV file to tokenize.
            output_file: Destination path for the tokenized CSV.
            crypto_suite: Suite used for tokenization; defaults to the default suite.

        Returns:
            Completed subprocess result for the Java harness invocation.
        """
        cmd = [
            "mvn",
            "-pl",
            "openlinktoken",
            "-DskipTests",
            "test-compile",
            "org.codehaus.mojo:exec-maven-plugin:3.5.0:java",
            f"-Dexec.mainClass={self.JAVA_MAIN_CLASS}",
            "-Dexec.classpathScope=test",
            f"-Dexec.args={input_file} {output_file} {self.HASHING_KEY} {crypto_suite.suite_id}",
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=self.project_root / "lib/java",
            check=False,
        )

        if result.returncode != 0:
            print(f"Open Link Token-Java stderr: {result.stderr}")
            print(f"Open Link Token-Java stdout: {result.stdout}")
            raise RuntimeError(f"Open Link Token-Java failed with return code {result.returncode}: {result.stderr}")

        return result


class JavaExchangeHarness(InteroperabilityTooling):
    """Run the test-only Java exchange envelope harness.

    Args:
        None; the constructor takes no arguments.

    Returns:
        A harness instance configured to compile the Java test harness on first use.
    """

    JAVA_MAIN_CLASS = "org.openlinktoken.tools.ExchangeInteropHarness"

    def __init__(self):
        """Initialize the harness and defer compilation until it is first used.

        Args:
            None; this initializer takes no arguments beyond ``self``.

        Returns:
            None.
        """
        super().__init__()
        self._compiled = False

    def _ensure_compiled(self) -> None:
        """Compile the Java test harness once for the exchange parity checks.

        Args:
            None; this method takes no caller-supplied arguments.

        Returns:
            None.
        """
        if self._compiled:
            return

        compile_result = subprocess.run(
            [
                "mvn",
                "-pl",
                "openlinktoken",
                "-DskipTests",
                "test-compile",
            ],
            capture_output=True,
            text=True,
            cwd=self.project_root / "lib/java",
            check=False,
        )
        if compile_result.returncode != 0:
            raise RuntimeError(
                f"Java exchange harness compilation failed:\n"
                f"stdout:\n{compile_result.stdout}\nstderr:\n{compile_result.stderr}"
            )
        self._compiled = True

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        """Run the compiled Java exchange harness through Maven.

        Args:
            args: String arguments passed to the Java exchange harness.

        Returns:
            Completed subprocess result for the Java harness invocation.
        """
        self._ensure_compiled()
        exec_args = " ".join(str(argument) for argument in args)
        result = subprocess.run(
            [
                "mvn",
                "-pl",
                "openlinktoken",
                "-DskipTests",
                "org.codehaus.mojo:exec-maven-plugin:3.5.0:java",
                f"-Dexec.mainClass={self.JAVA_MAIN_CLASS}",
                "-Dexec.classpathScope=test",
                f"-Dexec.args={exec_args}",
            ],
            capture_output=True,
            text=True,
            cwd=self.project_root / "lib/java",
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"Java exchange harness failed:\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}")
        return result

    def build(self, crypto_suite: CryptoSuite, output_dir: Path) -> tuple[Path, Path]:
        """Build a Java envelope and return its envelope and sender key paths.

        Args:
            crypto_suite: Suite used to build the exchange envelope.
            output_dir: Directory in which to write the envelope and private key.

        Returns:
            Paths to the exchange envelope and matching sender private key.
        """
        self._run("build", crypto_suite.suite_id, str(output_dir))
        private_name = (
            "sender.private.pem" if crypto_suite.exchange_config_version == 1 else "sender.private.bundle.json"
        )
        return output_dir / "exchange.json", output_dir / private_name

    def decrypt(
        self,
        crypto_suite: CryptoSuite,
        exchange_config: Path,
        private_key: Path,
        output_file: Path,
    ) -> Dict[str, Any]:
        """Decrypt an envelope with Java and load its normalized result.

        Args:
            crypto_suite: Suite used to decrypt the exchange envelope.
            exchange_config: Path to the serialized exchange envelope.
            private_key: Path to the matching sender private key.
            output_file: Path where the Java harness writes the normalized result.

        Returns:
            Normalized exchange result loaded from the Java harness output.
        """
        self._run(
            "decrypt",
            crypto_suite.suite_id,
            str(exchange_config),
            str(private_key),
            str(output_file),
        )
        with output_file.open("r", encoding="utf-8") as file_handle:
            return json.load(file_handle)


class ML1JavaLibraryHarness(InteroperabilityTooling):
    """Runs the Java ML1 interoperability harness through Maven."""

    JAVA_MAIN_CLASS = "org.openlinktoken.core.ai.tools.Ml1InteropHarness"

    def generate_signatures(self, input_file: Path, output_file: Path) -> Dict[str, str | None]:
        """Generate RecordId-to-ML1 mappings with the Java core-AI module."""
        java_dir = self.project_root / "lib/java"
        compile_cmd = [
            "mvn",
            "-pl",
            "openlinktoken-core-ai",
            "-am",
            "-DskipTests",
            "-q",
            "install",
        ]
        compile_result = subprocess.run(
            compile_cmd,
            capture_output=True,
            text=True,
            cwd=java_dir,
            check=False,
        )
        if compile_result.returncode != 0:
            raise RuntimeError(f"Java ML1 module install failed: {compile_result.stderr}")

        execute_cmd = [
            "mvn",
            "-pl",
            "openlinktoken-core-ai",
            "-DskipTests",
            "org.codehaus.mojo:exec-maven-plugin:3.5.0:java",
            f"-Dexec.mainClass={self.JAVA_MAIN_CLASS}",
            "-Dexec.classpathScope=test",
            f"-Dexec.args={input_file} {output_file}",
        ]
        execute_result = subprocess.run(
            execute_cmd,
            capture_output=True,
            text=True,
            cwd=java_dir,
            check=False,
        )
        if execute_result.returncode != 0:
            raise RuntimeError(
                f"Java ML1 harness failed:\nstdout:\n{execute_result.stdout}\nstderr:\n{execute_result.stderr}"
            )

        with output_file.open("r", encoding="utf-8") as file_handle:
            return json.load(file_handle)


class TokenValidator:
    """Utility class for validating and comparing tokens."""

    @staticmethod
    def load_csv_tokens(file_path: Path) -> Dict[str, Dict[str, str]]:
        """Load tokens from a CSV file, indexed by record and rule identifier."""
        tokens: Dict[str, Dict[str, str]] = {}

        with open(file_path, "r", encoding="utf-8") as file_handle:
            reader = csv.DictReader(file_handle)
            for row in reader:
                record_id = row.get("RecordId", "")
                rule_id = row.get("RuleId", "")
                token = row.get("Token", "")

                if record_id not in tokens:
                    tokens[record_id] = {}
                tokens[record_id][rule_id] = token

        return tokens

    @staticmethod
    def compare_token_files(file1: Path, file2: Path) -> Dict[str, Any]:
        """Compare two token CSV files and return detailed comparison results."""
        tokens1 = TokenValidator.load_csv_tokens(file1)
        tokens2 = TokenValidator.load_csv_tokens(file2)

        all_record_ids = set(tokens1.keys()) | set(tokens2.keys())

        comparison_results = {
            "total_records": len(all_record_ids),
            "matching_records": 0,
            "mismatched_records": [],
            "missing_in_file1": [],
            "missing_in_file2": [],
            "detailed_mismatches": {},
        }

        for record_id in all_record_ids:
            if record_id not in tokens1:
                comparison_results["missing_in_file1"].append(record_id)
                continue
            if record_id not in tokens2:
                comparison_results["missing_in_file2"].append(record_id)
                continue

            all_rule_ids = set(tokens1[record_id].keys()) | set(tokens2[record_id].keys())
            record_matches = True
            record_mismatches = {}

            for rule_id in all_rule_ids:
                token1 = tokens1[record_id].get(rule_id, "")
                token2 = tokens2[record_id].get(rule_id, "")

                if token1 != token2:
                    record_matches = False
                    record_mismatches[rule_id] = {
                        "file1_token": token1,
                        "file2_token": token2,
                    }

            if record_matches:
                comparison_results["matching_records"] += 1
            else:
                comparison_results["mismatched_records"].append(record_id)
                comparison_results["detailed_mismatches"][record_id] = record_mismatches

        return comparison_results


class TestTokenCompatibility:
    """Test token parity between the Java core library and the Python CLI.

    Args:
        None; the constructor takes no arguments.

    Returns:
        A test case instance.
    """

    def setup_method(self):
        """Set up environment for each method."""
        self.python_cli = PythonCLI()
        self.java_harness = JavaLibraryHarness()
        self.validator = TokenValidator()

    @staticmethod
    def _write_ml1_fixture(input_file: Path) -> None:
        """Write the shared valid and invalid rows used by ML1 parity tests."""
        with input_file.open("w", encoding="utf-8", newline="") as file_handle:
            writer = csv.writer(file_handle)
            writer.writerow(["RecordId", "BirthDate", "FirstName", "LastName", "PostalCode", "Sex"])
            writer.writerow(["ml1-valid", "1989-05-25", "Chelsea", "Meister", "06582", "Female"])
            writer.writerow(["ml1-invalid", "not-a-date", "Chelsea", "Meister", "06582", "Female"])

    @staticmethod
    def _exchange_suites() -> tuple[CryptoSuite, ...]:
        """Return every registered suite supported by an exchange envelope.

        Args:
            None; this method takes no arguments.

        Returns:
            All registered exchange crypto suites.
        """
        return CryptoSuite.all()

    @staticmethod
    def _build_python_exchange(
        crypto_suite: CryptoSuite,
        output_dir: Path,
    ) -> tuple[Path, Path]:
        """Build a Python exchange envelope and persist its sender key material.

        Args:
            crypto_suite: Registered suite to use for the exchange.
            output_dir: Directory in which to write the envelope and sender key.

        Returns:
            Paths to the serialized envelope and matching sender private key.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        exchange_name = f"interop-exchange-{crypto_suite.suite_id}"
        exchange_id = f"interop-{crypto_suite.suite_id}"
        envelope_path = output_dir / "exchange.json"

        if crypto_suite.exchange_config_version == 1:
            sender_private, sender_public = generate_key_pair("P-256")
            _, recipient_public = generate_key_pair("P-256")
            envelope = build_exchange_envelope(
                exchange_name=exchange_name,
                hashing_secret=EXCHANGE_HASHING_SECRET,
                sender_public_pem=sender_public,
                recipient_public_pem=recipient_public,
                curve="P-256",
                created_at=EXCHANGE_CREATED_AT,
                exchange_id=exchange_id,
                rotation_iv=EXCHANGE_ROTATION_IV,
                rotation_count=3,
                bin_width=0.05,
                dimension_bias=EXCHANGE_DIMENSION_BIAS,
                crypto_suite=crypto_suite,
            )
            private_key_path = output_dir / "sender.private.pem"
            private_key_path.write_bytes(sender_private)
        else:
            sender_bundle = generate_exchange_key_bundle(crypto_suite.suite_id)
            recipient_bundle = generate_exchange_key_bundle(crypto_suite.suite_id)
            envelope = build_exchange_envelope_v2(
                exchange_name=exchange_name,
                hashing_secret=EXCHANGE_HASHING_SECRET,
                sender_bundle=sender_bundle,
                recipient_bundle=recipient_bundle,
                created_at=EXCHANGE_CREATED_AT,
                exchange_id=exchange_id,
                rotation_iv=EXCHANGE_ROTATION_IV,
                rotation_count=3,
                bin_width=0.05,
                dimension_bias=EXCHANGE_DIMENSION_BIAS,
            )
            private_key_path = output_dir / "sender.private.bundle.json"
            private_key_path.write_bytes(sender_bundle.to_json(include_private=True))

        envelope_path.write_text(json.dumps(envelope, sort_keys=True), encoding="utf-8")
        return envelope_path, private_key_path

    @staticmethod
    def _decrypt_python_exchange(
        crypto_suite: CryptoSuite,
        private_key_path: Path,
        envelope_path: Path,
    ) -> Dict[str, Any]:
        """Resolve an envelope with Python and report the suite identified by its reader.

        Args:
            crypto_suite: Expected registered suite for the exchange.
            private_key_path: Path to the matching sender private key.
            envelope_path: Path to the serialized exchange envelope.

        Returns:
            Resolved version, suite, payload, and transport key fields.
        """
        resolved = resolve_exchange_config(envelope_path, private_key_path.read_bytes())
        assert resolved.crypto_suite == crypto_suite
        transport_key = derive_transport_encryption_key(resolved)
        return {
            "version": resolved.version,
            "cryptoSuite": resolved.crypto_suite.suite_id,
            "payload": dict(resolved.payload),
            "transportKey": base64.urlsafe_b64encode(transport_key).decode("ascii").rstrip("="),
        }

    @staticmethod
    def _assert_exchange_results(
        crypto_suite: CryptoSuite,
        expected: Dict[str, Any],
        actual: Dict[str, Any],
    ) -> None:
        """Compare deterministic decrypted fields and ignore randomized JWE members.

        Args:
            crypto_suite: Registered suite expected in both results.
            expected: Result produced by the first language implementation.
            actual: Result produced by the second language implementation.

        Returns:
            None.
        """
        assert actual["version"] == expected["version"] == crypto_suite.exchange_config_version
        assert actual["cryptoSuite"] == expected["cryptoSuite"] == crypto_suite.suite_id
        assert actual["payload"] == expected["payload"]
        assert actual["transportKey"] == expected["transportKey"]

        identity_fields = ("exchangeName", "exchangeId", "createdAt")
        for field_name in identity_fields:
            assert actual["payload"][field_name] == expected["payload"][field_name]

        if crypto_suite.exchange_config_version == 1:
            assert "cryptoSuite" not in actual["payload"]
            key_fields = ("senderKeyFingerprint", "recipientKeyFingerprint")
        else:
            assert actual["payload"]["cryptoSuite"] == expected["payload"]["cryptoSuite"] == crypto_suite.suite_id
            key_fields = ("senderKeyId", "recipientKeyId")
            for field_name, bundle_field in (
                ("senderKeyId", "senderKeyBundle"),
                ("recipientKeyId", "recipientKeyBundle"),
            ):
                assert actual["payload"][field_name] == actual["payload"][bundle_field]["kid"]
        for field_name in key_fields:
            assert actual["payload"][field_name] == expected["payload"][field_name]

    def test_java_python_exchange_envelopes_interoperate(self):
        """Compare Java and Python decryption for every registered exchange suite.

        Args:
            None; this method takes no caller-supplied arguments.

        Returns:
            None.
        """
        print("\nTesting Java/Python exchange envelope interoperability")
        print("-" * 30)

        java_exchange = JavaExchangeHarness()
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            for crypto_suite in self._exchange_suites():
                python_dir = temp_path / f"python_{crypto_suite.suite_id}"
                python_envelope_path, python_private_key = self._build_python_exchange(
                    crypto_suite,
                    python_dir,
                )
                python_result = self._decrypt_python_exchange(
                    crypto_suite,
                    python_private_key,
                    python_envelope_path,
                )
                java_result = java_exchange.decrypt(
                    crypto_suite,
                    python_envelope_path,
                    python_private_key,
                    python_dir / "java-decrypted.json",
                )
                self._assert_exchange_results(crypto_suite, python_result, java_result)

                java_dir = temp_path / f"java_{crypto_suite.suite_id}"
                java_envelope_path, java_private_key = java_exchange.build(crypto_suite, java_dir)
                python_result = self._decrypt_python_exchange(
                    crypto_suite,
                    java_private_key,
                    java_envelope_path,
                )
                java_result = java_exchange.decrypt(
                    crypto_suite,
                    java_envelope_path,
                    java_private_key,
                    java_dir / "java-decrypted.json",
                )
                self._assert_exchange_results(crypto_suite, python_result, java_result)

                print(f"✅ {crypto_suite.suite_id}: Java and Python exchange envelopes interoperate!")
            print("-" * 30)

    def test_python_library_matches_known_java_fixture_values(self):
        """Verify the Python library matches the deterministic Java fixture tokens."""
        from openlinktoken.attributes.person.birth_date_attribute import BirthDateAttribute
        from openlinktoken.attributes.person.first_name_attribute import FirstNameAttribute
        from openlinktoken.attributes.person.last_name_attribute import LastNameAttribute
        from openlinktoken.attributes.person.sex_attribute import SexAttribute
        from openlinktoken.attributes.person.social_security_number_attribute import SocialSecurityNumberAttribute
        from openlinktoken.tokens.token_definition import TokenDefinition
        from openlinktoken.tokens.token_generator import TokenGenerator

        token_generator = TokenGenerator.from_transformers(TokenDefinition(), [])
        person_attributes = {
            FirstNameAttribute: "Alice",
            LastNameAttribute: "Wonderland",
            SocialSecurityNumberAttribute: "345-54-6795",
            SexAttribute: "F",
            BirthDateAttribute: "1993-08-10",
        }

        tokens = token_generator.get_all_tokens(person_attributes).tokens
        core_tokens = {token_id: tokens.get(token_id) for token_id in EXPECTED_TOKENS}
        assert core_tokens == EXPECTED_TOKENS

    def test_python_cli_module_entrypoint_tokenize_flow(self):
        """Verify the Python CLI tokenize flow works through the module entrypoint."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            python_output = temp_path / "python_module_output.csv"

            result = self.python_cli.generate_tokenized_output(self.python_cli.sample_csv, python_output)

            assert result.args[1:3] == ["-m", "openlinktoken_cli.main"], result.args
            assert python_output.exists(), f"Python CLI output file {python_output} not found"

            python_tokens = self.validator.load_csv_tokens(python_output)
            assert python_tokens, "Python CLI output should contain token rows"
            assert len(python_tokens) == EXPECTED_SAMPLE_METADATA["TotalRows"], python_tokens

            python_metadata = python_output.with_suffix(".metadata.json")
            assert python_metadata.exists(), f"Python metadata file {python_metadata} not found"

            with open(python_metadata, "r", encoding="utf-8") as file_handle:
                python_meta = json.load(file_handle)

            assert python_meta["Platform"] == "Python", python_meta
            assert python_meta["Version"], python_meta
            assert python_meta["TotalRows"] == EXPECTED_SAMPLE_METADATA["TotalRows"], python_meta
            assert (
                python_meta["TotalRowsWithInvalidAttributes"]
                == EXPECTED_SAMPLE_METADATA["TotalRowsWithInvalidAttributes"]
            ), python_meta
            assert python_meta["InvalidAttributesByType"] == EXPECTED_SAMPLE_METADATA["InvalidAttributesByType"]
            for rule_id, expected_count in EXPECTED_SAMPLE_METADATA["BlankTokensByRule"].items():
                assert python_meta["BlankTokensByRule"][rule_id] == expected_count

    def test_java_library_harness_matches_python_cli_tokenize_output(self):
        """Compare Java and Python token output for every registered crypto suite.

        Args:
            None; this method takes no caller-supplied arguments.

        Returns:
            None.
        """
        print("\nTesting Java library harness against Python CLI tokenize output")
        print("-" * 30)

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            for crypto_suite in CryptoSuite.all():
                java_output = temp_path / f"java_{crypto_suite.suite_id}.csv"
                python_output = temp_path / f"python_{crypto_suite.suite_id}.csv"

                self.java_harness.generate_tokenized_output(
                    self.java_harness.sample_csv,
                    java_output,
                    crypto_suite=crypto_suite,
                )
                self.python_cli.generate_tokenized_output(
                    self.python_cli.sample_csv,
                    python_output,
                    crypto_suite=crypto_suite,
                )

                comparison = self.validator.compare_token_files(java_output, python_output)

                assert not comparison["missing_in_file1"], (
                    f"{crypto_suite.suite_id}: missing in Java output: {comparison['missing_in_file1']}"
                )
                assert not comparison["missing_in_file2"], (
                    f"{crypto_suite.suite_id}: missing in Python output: {comparison['missing_in_file2']}"
                )
                assert not comparison["mismatched_records"], (
                    f"{crypto_suite.suite_id}: token mismatches: {comparison['detailed_mismatches']}"
                )
                assert comparison["total_records"] == comparison["matching_records"], comparison

                print(f"✅ {crypto_suite.suite_id}: Java and Python token outputs match!")
            print("-" * 30)

    def test_java_ml1_harness_matches_python_provider(self):
        """Compare Java and Python ML1 signatures, including invalid-row handling."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            input_file = temp_path / "ml1_input.csv"
            java_output = temp_path / "ml1_java_output.json"

            self._write_ml1_fixture(input_file)

            java_tokens = ML1JavaLibraryHarness().generate_signatures(input_file, java_output)

            python_rows = [
                {
                    "BirthDate": "1989-05-25",
                    "FirstName": "Chelsea",
                    "LastName": "Meister",
                    "PostalCode": "06582",
                    "Sex": "Female",
                },
                {
                    "BirthDate": "not-a-date",
                    "FirstName": "Chelsea",
                    "LastName": "Meister",
                    "PostalCode": "06582",
                    "Sex": "Female",
                },
            ]
            ML1InferenceConfig.configure(
                True,
                ML1InferenceConfig.DEFAULT_MODEL_PATH,
                ML1InferenceConfig.DEFAULT_TOKENIZER_PATH,
                ML1InferenceConfig.DEFAULT_MAX_SEQUENCE_LENGTH,
            )
            RotationConfig.configure(
                True,
                RotationConfig.DEFAULT_IV,
                RotationConfig.DEFAULT_ROTATION_COUNT,
                RotationConfig.DEFAULT_HASH_DIMENSION,
                RotationConfig.DEFAULT_BIN_WIDTH,
                RotationConfig.DEFAULT_MIN_VAL,
                RotationConfig.DEFAULT_MAX_VAL,
            )
            python_result = ML1OnnxSignatureProvider().generate_batch(python_rows)
            python_tokens = {
                record_id: signature
                for record_id, signature in zip(("ml1-valid", "ml1-invalid"), python_result.signatures)
            }

            assert java_tokens == python_tokens

    def test_python_cli_ml1_matches_python_provider(self):
        """Compare Python CLI ML1 output with the direct provider when inferencing is enabled."""
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            input_file = temp_path / "ml1_input.csv"
            python_output = temp_path / "ml1_python_output.csv"

            self._write_ml1_fixture(input_file)
            self.python_cli.generate_tokenized_output(input_file, python_output, enable_inferencing=True)

            python_tokens = self.validator.load_csv_tokens(python_output)
            valid_python_token = python_tokens["ml1-valid"].get("ML1")
            invalid_python_token = python_tokens["ml1-invalid"].get("ML1")

            python_rows = [
                {
                    "BirthDate": "1989-05-25",
                    "FirstName": "Chelsea",
                    "LastName": "Meister",
                    "PostalCode": "06582",
                    "Sex": "Female",
                },
                {
                    "BirthDate": "not-a-date",
                    "FirstName": "Chelsea",
                    "LastName": "Meister",
                    "PostalCode": "06582",
                    "Sex": "Female",
                },
            ]
            ML1InferenceConfig.configure(
                True,
                ML1InferenceConfig.DEFAULT_MODEL_PATH,
                ML1InferenceConfig.DEFAULT_TOKENIZER_PATH,
                ML1InferenceConfig.DEFAULT_MAX_SEQUENCE_LENGTH,
            )
            RotationConfig.configure(
                True,
                RotationConfig.DEFAULT_IV,
                RotationConfig.DEFAULT_ROTATION_COUNT,
                RotationConfig.DEFAULT_HASH_DIMENSION,
                RotationConfig.DEFAULT_BIN_WIDTH,
                RotationConfig.DEFAULT_MIN_VAL,
                RotationConfig.DEFAULT_MAX_VAL,
            )
            provider_result = ML1OnnxSignatureProvider().generate_batch(python_rows)
            provider_tokens = {
                record_id: signature
                for record_id, signature in zip(("ml1-valid", "ml1-invalid"), provider_result.signatures)
            }

            assert valid_python_token, "Python CLI should emit a non-blank ML1 token for the valid row"
            assert valid_python_token == provider_tokens["ml1-valid"], (
                f"ML1 mismatch for ml1-valid: Provider={provider_tokens['ml1-valid']!r}, CLI={valid_python_token!r}"
            )
            assert provider_tokens["ml1-invalid"] is None
            assert invalid_python_token in (None, ""), (
                f"Python CLI should not emit an ML1 token for ml1-invalid, got {invalid_python_token!r}"
            )

    def test_metadata_consistency(self):
        """Test that the Python CLI produces metadata files with expected fields."""
        print("\nTesting Metadata Consistency")
        print("-" * 30)

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            python_output = temp_path / "python_metadata_test.csv"

            self.python_cli.generate_tokenized_output(self.python_cli.sample_csv, python_output)

            python_metadata = python_output.with_suffix(".metadata.json")
            assert python_metadata.exists(), f"Python metadata file {python_metadata} not found"

            with open(python_metadata, "r", encoding="utf-8") as file_handle:
                python_meta = json.load(file_handle)

            expected_fields = {
                "Platform",
                "PythonVersion",
                "Version",
                "TotalRows",
                "TotalRowsWithInvalidAttributes",
                "InvalidAttributesByType",
                "BlankTokensByRule",
                "PopulationDistribution",
            }
            assert set(python_meta) == expected_fields, python_meta

            assert python_meta["Platform"] == "Python", f"Expected Platform 'Python', got '{python_meta['Platform']}'"
            for rule_id, expected_count in EXPECTED_SAMPLE_METADATA["BlankTokensByRule"].items():
                assert python_meta["BlankTokensByRule"][rule_id] == expected_count

            print("✅ Metadata consistency verified!")
            print("-" * 30)

    def test_package_command_zip_output(self):
        """Verify that the package command bundles tokens, metadata, and exchange config into a zip."""
        print("\nTesting package command zip output")
        print("-" * 30)

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            output_zip = temp_path / "output.zip"

            exchange_config, private_key = self.python_cli._bootstrap_exchange_config(temp_path)

            self.python_cli.run(
                "package",
                "-i",
                str(self.python_cli.sample_csv),
                "-o",
                str(output_zip),
                "--exchange-config",
                str(exchange_config),
                "--private-key",
                str(private_key),
                home_dir=temp_path,
            )

            assert output_zip.exists(), "Package zip output file was not created"
            assert output_zip.stat().st_size > 0, "Package zip output file is empty"

            with zipfile.ZipFile(output_zip) as archive:
                names = archive.namelist()

            assert "output.parquet" in names, f"ZIP missing tokens Parquet; got: {names}"
            assert "output.metadata.json" in names, f"ZIP missing metadata JSON; got: {names}"
            exchange_config_name = exchange_config.name
            assert exchange_config_name in names, f"ZIP missing exchange config '{exchange_config_name}'; got: {names}"
            assert len(names) == 3, f"ZIP should contain exactly 3 files, got: {names}"

            with zipfile.ZipFile(output_zip) as archive:
                assert len(archive.read("output.parquet")) > 0, "Tokens Parquet inside ZIP is empty"
                assert len(archive.read("output.metadata.json")) > 0, "Metadata JSON inside ZIP is empty"
                assert len(archive.read(exchange_config_name)) > 0, "Exchange config inside ZIP is empty"

                meta = json.loads(archive.read("output.metadata.json"))
                assert meta.get("TotalRows") == EXPECTED_SAMPLE_METADATA["TotalRows"], meta

            print("✅ package zip output verified!")
            print("-" * 30)

    def test_encrypt_command_zip_output(self):
        """Verify that the encrypt command bundles encrypted tokens and exchange config into a zip."""
        print("\nTesting encrypt command zip output")
        print("-" * 30)

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)
            tokenized_csv = temp_path / "tokenized.csv"
            output_zip = temp_path / "encrypted.zip"

            exchange_config, private_key = self.python_cli._bootstrap_exchange_config(temp_path)

            self.python_cli.run(
                "tokenize",
                "-i",
                str(self.python_cli.sample_csv),
                "-o",
                str(tokenized_csv),
                "--exchange-config",
                str(exchange_config),
                "--private-key",
                str(private_key),
                home_dir=temp_path,
            )

            assert tokenized_csv.exists(), "Tokenize step did not produce output"

            self.python_cli.run(
                "encrypt",
                "-i",
                str(tokenized_csv),
                "-o",
                str(output_zip),
                "--exchange-config",
                str(exchange_config),
                "--private-key",
                str(private_key),
                home_dir=temp_path,
            )

            assert output_zip.exists(), "Encrypt zip output file was not created"
            assert output_zip.stat().st_size > 0, "Encrypt zip output file is empty"

            with zipfile.ZipFile(output_zip) as archive:
                names = archive.namelist()

            assert "encrypted.csv" in names, f"ZIP missing encrypted tokens CSV; got: {names}"
            exchange_config_name = exchange_config.name
            assert exchange_config_name in names, f"ZIP missing exchange config '{exchange_config_name}'; got: {names}"
            assert "encrypted.metadata.json" not in names, f"Encrypt ZIP should not contain metadata; got: {names}"
            assert len(names) == 2, f"ZIP should contain exactly 2 files, got: {names}"

            with zipfile.ZipFile(output_zip) as archive:
                assert len(archive.read("encrypted.csv")) > 0, "Encrypted tokens CSV inside ZIP is empty"
                assert len(archive.read(exchange_config_name)) > 0, "Exchange config inside ZIP is empty"

            print("✅ encrypt zip output verified!")
            print("-" * 30)


if __name__ == "__main__":
    test = TestTokenCompatibility()
    test.setup_method()

    try:
        test.test_python_library_matches_known_java_fixture_values()
        test.test_python_cli_module_entrypoint_tokenize_flow()
        test.test_java_library_harness_matches_python_cli_tokenize_output()
        test.test_java_python_exchange_envelopes_interoperate()
        test.test_java_ml1_harness_matches_python_provider()
        test.test_python_cli_ml1_matches_python_provider()
        test.test_metadata_consistency()
        test.test_package_command_zip_output()
        test.test_encrypt_command_zip_output()
        print("\n✅ ALL TESTS PASSED!")
    except Exception as error:
        print(f"\n❌ TEST FAILED: {str(error)}")
        import traceback

        traceback.print_exc()
        sys.exit(1)
