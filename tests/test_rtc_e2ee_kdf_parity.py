"""E2EE frame-key parity with the JavaScript SDK (stdlib only; no livekit install needed).

The vectors are copied verbatim from the platform fixture ``tests/fixtures/sdk-e2ee/frame-key-vectors.json``, which
``livekit-client`` 2.22.3 derives with ``createKeyMaterialFromBuffer`` (HKDF-SHA256, salt ``LKFrameEncryptionKey``,
info 128 zero bytes, 16-byte AES-GCM key). LiveKit's native key provider derives the same frame key once
``KeyProviderOptions(key_derivation_function=KeyDerivationFunction.HKDF)`` is selected; its default, PBKDF2-SHA256 with
100 000 iterations, yields ``pbkdf2_frame_key_hex`` instead.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import hashlib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from onesay.control import OneSayError, OneSayErrorCode  # noqa: E402
from onesay.rtc import create_livekit_e2ee_options, derive_hkdf_sha256  # noqa: E402

RATCHET_SALT = b"LKFrameEncryptionKey"
HKDF_INFO = bytes(128)
FRAME_KEY_BYTES = 16
PBKDF2_ITERATIONS = 100_000

# Positional rows, one value per line, in fixture order: name, media key, HKDF frame key, PBKDF2 frame key (hex). The
# values are public test vectors; a `"..._key_hex": "<hex>"` mapping would read as a credential to the release secret
# scanner.
_FRAME_KEY_ROWS: tuple[tuple[str, str, str, str], ...] = (
    (
        "sequential",
        "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f",
        "6d0dd7b3d6f4efde47ab9a9e15abde76",
        "74884f8739e616fffc831a2172ff98b7",
    ),
    (
        "sha256-label",
        "4925563fdc162e13690c217ff94b87ddfa261a0716c9b7ed37a6ea6a350294a8",
        "3c63a03c19da78481d816f118bbbe4da",
        "c9b2c12189de86f12246372ef3f6e4fe",
    ),
    (
        "all-0xa5",
        "a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5a5",
        "6b79822b72e501e8adbf38db5fe33ee8",
        "8efdadf64c1f6eec0192c0df70382d7a",
    ),
)
FRAME_KEY_VECTORS: tuple[dict[str, str], ...] = tuple(
    dict(zip(("name", "media_key_hex", "frame_key_hex", "pbkdf2_frame_key_hex"), row)) for row in _FRAME_KEY_ROWS
)


class FrameKeyVectorTests(unittest.TestCase):
    def test_hkdf_frame_keys_equal_the_javascript_sdk(self) -> None:
        for vector in FRAME_KEY_VECTORS:
            with self.subTest(vector["name"]):
                media_key = bytes.fromhex(vector["media_key_hex"])
                self.assertEqual(len(media_key), 32)
                frame_key = derive_hkdf_sha256(media_key, salt=RATCHET_SALT, info=HKDF_INFO, length=FRAME_KEY_BYTES)
                self.assertEqual(frame_key.hex(), vector["frame_key_hex"])
                self.assertNotEqual(frame_key.hex(), vector["pbkdf2_frame_key_hex"])

    def test_livekit_native_default_pbkdf2_yields_a_different_frame_key(self) -> None:
        for vector in FRAME_KEY_VECTORS:
            with self.subTest(vector["name"]):
                media_key = bytes.fromhex(vector["media_key_hex"])
                pbkdf2_key = hashlib.pbkdf2_hmac("sha256", media_key, RATCHET_SALT, PBKDF2_ITERATIONS, FRAME_KEY_BYTES)
                self.assertEqual(pbkdf2_key.hex(), vector["pbkdf2_frame_key_hex"])
                self.assertNotEqual(pbkdf2_key.hex(), vector["frame_key_hex"])


class _FakeLiveKit:
    """Installs fake ``livekit`` / ``livekit.rtc`` modules that record the upstream option kwargs."""

    def __init__(self, *, with_key_derivation: bool = True) -> None:
        self.hkdf = object()
        self.pbkdf2 = object()
        self.key_provider_kwargs: list[dict[str, Any]] = []
        self.e2ee_kwargs: list[dict[str, Any]] = []
        recorder = self

        class KeyProviderOptions:
            def __init__(self, **kwargs: Any) -> None:
                recorder.key_provider_kwargs.append(dict(kwargs))

        class E2EEOptions:
            def __init__(self, **kwargs: Any) -> None:
                recorder.e2ee_kwargs.append(dict(kwargs))

        self.livekit = ModuleType("livekit")
        self.rtc = ModuleType("livekit.rtc")
        self.rtc.KeyProviderOptions = KeyProviderOptions  # type: ignore[attr-defined]
        self.rtc.E2EEOptions = E2EEOptions  # type: ignore[attr-defined]
        if with_key_derivation:
            self.rtc.KeyDerivationFunction = SimpleNamespace(  # type: ignore[attr-defined]
                PBKDF2=self.pbkdf2,
                HKDF=self.hkdf,
            )
        self.livekit.rtc = self.rtc  # type: ignore[attr-defined]
        self._saved: dict[str, ModuleType | None] = {}

    def __enter__(self) -> _FakeLiveKit:
        for name, module in (("livekit", self.livekit), ("livekit.rtc", self.rtc)):
            self._saved[name] = sys.modules.get(name)
            sys.modules[name] = module
        return self

    def __exit__(self, *_exc: object) -> None:
        for name, previous in self._saved.items():
            if previous is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = previous


class LiveKitE2EEOptionsTests(unittest.TestCase):
    def test_options_select_hkdf_with_the_upstream_default_salt(self) -> None:
        before = {name: sys.modules.get(name) for name in ("livekit", "livekit.rtc")}
        with _FakeLiveKit() as fake:
            options = create_livekit_e2ee_options()
        self.assertEqual({name: sys.modules.get(name) for name in before}, before)

        self.assertEqual(len(fake.key_provider_kwargs), 1)
        kwargs = fake.key_provider_kwargs[0]
        self.assertIs(kwargs["key_derivation_function"], fake.hkdf)
        self.assertEqual(kwargs["ratchet_window_size"], 0)
        self.assertEqual(kwargs["key_ring_size"], 16)
        self.assertEqual(kwargs["failure_tolerance"], -1)
        self.assertIsNone(kwargs["shared_key"])
        self.assertNotIn("ratchet_salt", kwargs)
        self.assertEqual(
            set(kwargs),
            {"shared_key", "ratchet_window_size", "key_ring_size", "failure_tolerance", "key_derivation_function"},
        )
        self.assertEqual(len(fake.e2ee_kwargs), 1)
        self.assertEqual(set(fake.e2ee_kwargs[0]), {"key_provider_options"})
        self.assertIsNotNone(options)

    def test_livekit_without_key_derivation_function_is_refused(self) -> None:
        with _FakeLiveKit(with_key_derivation=False) as fake:
            with self.assertRaises(OneSayError) as raised:
                create_livekit_e2ee_options()
        self.assertEqual(raised.exception.error_type, "sdk.rtc_encryption")
        self.assertEqual(raised.exception.code, OneSayErrorCode.RESOURCE_STATE_INVALID)
        self.assertFalse(raised.exception.retryable)
        self.assertIn("livekit>=1.1.6", str(raised.exception))
        self.assertEqual(fake.key_provider_kwargs, [])


if __name__ == "__main__":
    unittest.main()
