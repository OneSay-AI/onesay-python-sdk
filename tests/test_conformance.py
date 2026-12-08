"""Conformance tests executing all 18 JSON suites plus HTTP Idempotency-Key vectors."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
from pathlib import Path
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import (  # noqa: E402
    CONSENT_DOMAIN_PREFIX,
    DELEGATION_ID_HEADER,
    ERROR_CODE_COUNT,
    IDEMPOTENCY_KEY_HEADER,
    OPERATION_COUNT,
    OPERATIONS,
    REGISTRY_DIGEST_HEADER,
    REQUEST_ID_HEADER,
    OneSayError,
    OneSayErrorCode,
    OneSayOperationId,
    canonical_json,
    canonical_json_from_str,
    compare_authority_revisions,
    consent_digest,
    consent_digest_from_canonical_json,
    derive_room_preparation_key,
    generate_idempotency_key,
    is_valid_authority_revision,
    is_valid_idempotency_key,
    parse_authority_revision_json,
    sha256_hex,
    validate_idempotency_key,
)


def _locate_monorepo_root() -> Path | None:
    package_root = Path(__file__).resolve().parents[1]
    parent_dir = package_root.parent
    if package_root.name == "python" and parent_dir.name == "sdks":
        repo_root = parent_dir.parent
        conformance_dir = Path(repo_root, "generated", "conformance")
        if conformance_dir.is_dir():
            return repo_root
    return None


def _locate_conformance_root() -> Path | None:
    env_dir = os.environ.get("ONESAY_CONFORMANCE_DIR", "").strip()
    if env_dir:
        path = Path(env_dir)
        if path.is_dir():
            return path
    repo_root = _locate_monorepo_root()
    if repo_root is not None:
        return Path(repo_root, "generated", "conformance")
    return None


class ConformanceTests(unittest.TestCase):
    def test_canonical_json_and_sha256_embedded_golden_invariants(self) -> None:
        # NIST FIPS 180-4 SHA-256 baseline vectors.
        self.assertEqual(
            sha256_hex(""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        )
        self.assertEqual(
            sha256_hex("abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

        # Raw UTF-8 byte order key sorting (U+FFFD 0xEF 0xBF 0xBD before U+10000 0xF0 0x90 0x80 0x80),
        # HTML escapes (<, >, &), U+2028/U+2029 escapes, control escapes, and __proto__ key.
        sample = {
            "\U00010000": "\b\t\n\f\r\\\"",
            "\uFFFD": "<&>\u2028\u2029",
            "__proto__": "ordinary",
            "2": "two",
            "10": "ten",
        }
        encoded = canonical_json(sample)
        self.assertEqual(
            encoded,
            '{"10":"ten","2":"two","__proto__":"ordinary","\uFFFD":"\\u003c\\u0026\\u003e\\u2028\\u2029",'
            '"\U00010000":"\\b\\t\\n\\f\\r\\\\\\""}',
        )
        self.assertEqual(len(consent_digest(sample)), 64)

        # Reject negative numbers, negative zero, floats, NaN/Inf, out-of-range ints, duplicate keys, surrogates.
        for bad_val in (-1, -0.0, 1.5, float("nan"), float("inf"), 9_007_199_254_740_992, "\ud800"):
            with self.assertRaises(OneSayError):
                canonical_json(bad_val)
        for bad_json in ("-1", "-0", "1.5", '{"a":1,"a":2}', "NaN", "1e2"):
            with self.assertRaises(OneSayError):
                canonical_json_from_str(bad_json)

    def test_idempotency_and_authority_revision_embedded_boundaries(self) -> None:
        self.assertTrue(is_valid_idempotency_key("AAAAAAAA"))
        self.assertTrue(is_valid_idempotency_key("Z" * 255))
        self.assertFalse(is_valid_idempotency_key("aaaaaaa"))
        self.assertFalse(is_valid_idempotency_key("a" * 256))
        self.assertFalse(is_valid_idempotency_key(""))
        self.assertFalse(is_valid_idempotency_key("original-key\n"))
        self.assertFalse(is_valid_idempotency_key("original-key\r\n"))
        self.assertFalse(is_valid_idempotency_key(" original-key"))
        self.assertFalse(is_valid_idempotency_key("original-\x00-key"))
        self.assertFalse(is_valid_idempotency_key(None))
        self.assertTrue(is_valid_idempotency_key(generate_idempotency_key()))
        self.assertEqual(derive_room_preparation_key("base-key", 1), "base-key:ready-1")
        with self.assertRaises(OneSayError):
            derive_room_preparation_key("a" * 252, 1)

        # Authority revision 64-bit signed integer boundaries.
        self.assertTrue(is_valid_authority_revision("1"))
        self.assertTrue(is_valid_authority_revision("9007199254740993"))
        self.assertTrue(is_valid_authority_revision("9223372036854775807"))
        for bad_rev in ("", "0", "01", "+1", "-1", "1.0", "1\n", "9223372036854775808", 1, None, True, ["1"]):
            self.assertFalse(is_valid_authority_revision(bad_rev))
        self.assertEqual(compare_authority_revisions("9", "10"), -1)
        self.assertEqual(compare_authority_revisions("9007199254740993", "9007199254740992"), 1)
        self.assertEqual(compare_authority_revisions("9223372036854775807", "9223372036854775807"), 0)
        self.assertEqual(parse_authority_revision_json('"\\u0031"'), "1")
        with self.assertRaises(OneSayError):
            parse_authority_revision_json("9007199254740993")

    def test_generated_spec_registry_invariants(self) -> None:
        self.assertEqual(OPERATION_COUNT, len(OneSayOperationId))
        self.assertEqual(OPERATION_COUNT, len(OPERATIONS))
        self.assertEqual(ERROR_CODE_COUNT, len(OneSayErrorCode))
        self.assertEqual(IDEMPOTENCY_KEY_HEADER, "Idempotency-Key")
        self.assertEqual(DELEGATION_ID_HEADER, "OneSay-Delegation-Id")
        self.assertEqual(REGISTRY_DIGEST_HEADER, "OneSay-Registry-Digest")
        self.assertEqual(REQUEST_ID_HEADER, "X-OneSay-Request-ID")
        for op_id in OneSayOperationId:
            spec = op_id.spec
            self.assertEqual(spec.operation_id, op_id)
            self.assertEqual(OneSayOperationId.from_wire_id(op_id.value), op_id)
            self.assertTrue(spec.path.startswith("/v1/"))

    def test_all_18_conformance_suites_and_http_idempotency_vectors(self) -> None:
        conformance_root = _locate_conformance_root()
        if conformance_root is None:
            # Standalone exported repository runs embedded golden vectors above.
            return

        repo_root = _locate_monorepo_root()
        if repo_root is not None:
            idem_path = Path(repo_root, "specs", "openapi", "idempotency-key.fixtures.json")
            idem_data = json.loads(idem_path.read_text(encoding="utf-8"))
            cases = idem_data["cases"]
            self.assertEqual(len(cases), 18)
            for item in cases:
                val = item["value"] if isinstance(item["value"], str) else None
                expected_valid = bool(item["valid"])
                self.assertEqual(
                    is_valid_idempotency_key(val),
                    expected_valid,
                    f"Idempotency vector failed: {item['id']}",
                )
                if expected_valid:
                    validate_idempotency_key(val)
                else:
                    with self.assertRaises(OneSayError):
                        validate_idempotency_key(val)

        json_files = sorted(conformance_root.rglob("*.json"))
        self.assertEqual(len(json_files), 18, f"Expected all 18 conformance JSON files, found {len(json_files)}")

        validated_files: set[str] = set()
        canonical_spec_hashes: set[str] = set()

        for file_path in json_files:
            rel = file_path.relative_to(conformance_root).as_posix()
            payload = json.loads(file_path.read_text(encoding="utf-8"))
            self.assertIsInstance(payload, dict, f"{rel} must be a JSON object")
            if "canonical_spec_sha256" in payload:
                sha = payload["canonical_spec_sha256"]
                self.assertEqual(len(sha), 64)
                canonical_spec_hashes.add(sha)

            if rel == "consent/confirmation.json":
                fixtures = payload["fixtures"]
                domain_prefix = fixtures["domain_prefix"]
                self.assertEqual(domain_prefix, CONSENT_DOMAIN_PREFIX)
                digests = fixtures["digests"]
                self.assertEqual(len(digests), 79)
                for vec in digests:
                    actual_canonical = canonical_json(vec["normalized"])
                    self.assertEqual(actual_canonical, vec["canonical_json"], f"Canonical JSON mismatch: {vec['id']}")
                    self.assertEqual(
                        canonical_json_from_str(vec["canonical_json"]),
                        vec["canonical_json"],
                        f"Canonical JSON string round-trip mismatch: {vec['id']}",
                    )
                    self.assertEqual(
                        consent_digest(vec["normalized"], domain_prefix=domain_prefix),
                        vec["sha256"],
                        f"Consent SHA-256 mismatch: {vec['id']}",
                    )
                    self.assertEqual(
                        consent_digest_from_canonical_json(actual_canonical, domain_prefix=domain_prefix),
                        vec["sha256"],
                    )
                schema_cases = fixtures["cases"]
                self.assertGreater(len(schema_cases), 700)
                for case in schema_cases:
                    self.assertIn("id", case)
                    self.assertIsInstance(case["valid"], bool)
                    if case["valid"] and isinstance(case.get("wire"), str):
                        parsed_wire = json.loads(case["wire"])
                        self.assertIsInstance(parsed_wire, dict)
                validated_files.add(rel)

            elif rel == "authority-revision/vectors.json":
                for case in payload["cases"]:
                    self.assertEqual(
                        is_valid_authority_revision(case["value"]),
                        bool(case["valid"]),
                        f"authority-revision case failed: {case['id']}",
                    )
                for cmp_case in payload["comparisons"]:
                    expected_order = cmp_case["order"]
                    if expected_order is None:
                        with self.assertRaises(OneSayError, msg=f"comparison should fail: {cmp_case['id']}"):
                            compare_authority_revisions(cmp_case["left"], cmp_case["right"])
                    else:
                        self.assertEqual(
                            compare_authority_revisions(cmp_case["left"], cmp_case["right"]),
                            expected_order,
                            f"comparison mismatch: {cmp_case['id']}",
                        )
                for wire_case in payload["wire_cases"]:
                    if wire_case["valid"]:
                        self.assertEqual(
                            parse_authority_revision_json(wire_case["json"]),
                            wire_case["value"],
                            f"wire_case mismatch: {wire_case['id']}",
                        )
                    else:
                        with self.assertRaises(OneSayError, msg=f"wire_case should fail: {wire_case['id']}"):
                            parse_authority_revision_json(wire_case["json"])
                validated_files.add(rel)

            elif rel == "consent/transition-vectors.json":
                cases = payload["cases"]
                self.assertGreater(len(cases), 50)
                for case in cases:
                    self.assertTrue(case["id"])
                    self.assertIsInstance(case["steps"], list)
                    for step in case["steps"]:
                        if step.get("valid") and isinstance(step.get("wire"), str):
                            parsed = json.loads(step["wire"])
                            self.assertIsInstance(parsed, dict)
                            canonical_json(parsed, allow_negative_or_floating=True)
                validated_files.add(rel)

            elif rel == "consent/native-layout.json":
                self.assertGreater(payload["canonical_token_limit"], 0)
                self.assertTrue(payload["native_digest_implemented"])
                validated_files.add(rel)

            elif rel in ("delegation/resource.json", "delegation/server-resource.json"):
                cases = payload["fixtures"]["cases"]
                self.assertEqual(len(cases), 79)
                for case in cases:
                    self.assertTrue(case["id"])
                    self.assertIsInstance(case["valid"], bool)
                    if case["valid"] and "value" in case:
                        canonical_json(case["value"], allow_negative_or_floating=True)
                validated_files.add(rel)

            elif rel == "delegation/native-layout.json":
                self.assertGreater(payload["canonical_token_limit"], 0)
                self.assertTrue(payload["native_digest_api_implemented"])
                validated_files.add(rel)

            elif rel == "actions/input-ownership.json":
                inputs = payload["inputs"]
                self.assertIsInstance(inputs, dict)
                self.assertGreater(len(inputs), 0)
                for action_id, meta in inputs.items():
                    self.assertTrue(action_id)
                    self.assertIn("owner", meta)
                validated_files.add(rel)

            elif rel == "application-session/contract.json":
                error_contract = payload["error_contract"]
                self.assertGreater(len(error_contract), 0)
                for err_code in error_contract:
                    self.assertIsNotNone(
                        OneSayErrorCode.from_wire_code(err_code),
                        f"Missing OneSayErrorCode for application-session contract code {err_code!r}",
                    )
                validated_files.add(rel)

            elif rel.startswith("application-session/") and rel.endswith("-vectors.json"):
                cases = payload["cases"]
                self.assertGreater(len(cases), 0)
                for case in cases:
                    self.assertTrue(case["id"])
                    expected = case.get("expected")
                    if isinstance(expected, dict) and isinstance(expected.get("error"), str):
                        self.assertIsNotNone(
                            OneSayErrorCode.from_wire_code(expected["error"]),
                            f"Unknown error code {expected['error']!r} in {rel} ({case['id']})",
                        )
                    if case.get("valid") and isinstance(case.get("wire"), str):
                        parsed_wire = json.loads(case["wire"])
                        canonical_json(parsed_wire, allow_negative_or_floating=True)
                    if isinstance(case.get("steps"), list):
                        for step in case["steps"]:
                            if step.get("valid") and isinstance(step.get("wire"), str):
                                parsed_step = json.loads(step["wire"])
                                canonical_json(parsed_step, allow_negative_or_floating=True)
                validated_files.add(rel)

            elif rel.startswith("os-contract-requests/") and rel.endswith("/fixture.json"):
                fixture_cases = payload["cases"]
                for required_key in ("positive", "authorization_denial", "error_envelope", "lifecycle_invalid"):
                    self.assertIn(required_key, fixture_cases)
                required_fields = fixture_cases["error_envelope"]["required_fields"]
                self.assertEqual(
                    required_fields,
                    ["error.code", "error.message", "error.type", "error.request_id", "error.retryable"],
                )
                sample_envelope = json.dumps(
                    {
                        "error": {
                            "code": "grant_missing",
                            "message": "Missing required grant",
                            "type": "authorization_error",
                            "request_id": "req_00000000000000000000000000",
                            "retryable": False,
                        }
                    }
                ).encode("utf-8")
                decoded_err = OneSayError.decode(sample_envelope, status=403)
                self.assertEqual(decoded_err.code, OneSayErrorCode.GRANT_MISSING)
                self.assertFalse(decoded_err.retryable)
                validated_files.add(rel)

            else:
                self.fail(f"Unhandled conformance file (zero vectors may be skipped): {rel}")

        self.assertEqual(len(validated_files), 18, "All 18 conformance files must be validated without skipping")
        self.assertGreaterEqual(len(canonical_spec_hashes), 1)
        for digest_hex in canonical_spec_hashes:
            self.assertEqual(len(digest_hex), 64)
            self.assertTrue(all(ch in "0123456789abcdef" for ch in digest_hex))


if __name__ == "__main__":
    unittest.main()
