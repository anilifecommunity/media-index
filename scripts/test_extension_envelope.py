"""Offline signature/encoding regressions; keys created here never leave process memory."""

import base64
import copy
import hashlib
import json
from pathlib import Path
import unittest

from coincurve import PrivateKey
from jsonschema import Draft202012Validator, ValidationError

import extension_envelope as wire
from release_lib import canonical_bytes

ROOT = Path(__file__).resolve().parent.parent


class ExtensionEnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.key = PrivateKey()
        self.trusted = {"test-only": self.key.public_key_xonly.format()}
        self.raw = canonical_bytes({"name": "日本語", "packages": []})

    def signed_raw(self, raw, domain=wire.DOMAIN):
        return canonical_bytes({
            "format": wire.FORMAT,
            "keyId": "test-only",
            "payload": base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii"),
            "signature": self.key.sign_schnorr(hashlib.sha256(domain + raw).digest()).hex(),
        })

    def test_public_cross_implementation_vectors(self):
        vectors = json.loads((ROOT / "extensions/fixtures/envelope-v1.json").read_text(encoding="utf-8"))
        keys = {name: bytes.fromhex(value) for name, value in vectors["trustedKeys"].items()}
        self.assertTrue(vectors["vectors"])
        for vector in vectors["vectors"]:
            with self.subTest(vector=vector["id"]):
                data = canonical_bytes(vector["envelope"])
                if not vector["valid"]:
                    with self.assertRaises(ValueError):
                        wire.verify_envelope(data, keys)
                    continue
                verified = wire.verify_envelope(data, keys)
                self.assertEqual(vector["payloadUtf8"].encode("utf-8"), verified.payload_bytes)
                self.assertEqual(vector["payloadSha256"], hashlib.sha256(verified.payload_bytes).hexdigest())
                self.assertEqual(vector["messageSha256"], wire.signing_digest(verified.payload_bytes).hex())

    def test_exact_noncanonical_json_bytes_survive_without_reserialization(self):
        raw = b' { "packages" : [], "name" : "\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e" }\n'
        data = wire.sign_envelope(raw, "test-only", self.key)
        verified = wire.verify_envelope(data, self.trusted)
        self.assertEqual(raw, verified.payload_bytes)
        self.assertEqual(json.loads(self.raw), verified.payload)
        envelope = json.loads(data)
        envelope["payload"] = base64.urlsafe_b64encode(self.raw).rstrip(b"=").decode("ascii")
        with self.assertRaisesRegex(ValueError, "signature"):
            wire.verify_envelope(canonical_bytes(envelope), self.trusted)

    def test_wrong_domain_and_changed_signing_key_are_refused(self):
        with self.assertRaisesRegex(ValueError, "signature"):
            wire.verify_envelope(self.signed_raw(self.raw, b"another-authority\0"), self.trusted)
        data = wire.sign_envelope(self.raw, "test-only", self.key)
        with self.assertRaisesRegex(ValueError, "signature"):
            wire.verify_envelope(data, {"test-only": PrivateKey().public_key_xonly.format()})
        with self.assertRaisesRegex(ValueError, "Unknown signing key"):
            wire.verify_envelope(data, {})
        with self.assertRaisesRegex(ValueError, "public key"):
            wire.verify_envelope(data, {"test-only": b"short"})

    def test_strict_base64url_signature_and_outer_fields(self):
        original = json.loads(wire.sign_envelope(b"{}", "test-only", self.key))
        variants = [
            {"payload": "e30="}, {"payload": "e31"}, {"payload": "e3+"}, {"payload": "-"},
            {"payload": "e30\n"}, {"signature": "a" * 127}, {"signature": "A" * 128},
            {"signature": "0" * 127 + "\n"}, {"keyId": "test-only\n"}, {"keyId": "x" * 65},
            {"format": "anilife.extension-feed.v2"}, {"unsignedExtra": "not accepted"},
        ]
        for change in variants:
            with self.subTest(fields=tuple(change)):
                with self.assertRaises(ValueError):
                    wire.verify_envelope(canonical_bytes({**original, **change}), self.trusted)
        for value in (b'[]', b'{"format":1,"format":2}', b'{"x":NaN}'):
            with self.assertRaises(ValueError):
                wire.verify_envelope(value, self.trusted)

    def test_even_authenticated_json_must_be_unambiguous_finite_utf8(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":{"a":1,"a":2}}', b'{"x":NaN}',
                    b'{"x":1e999}', b'{"x":"\xff"}', b'[]', b'\xef\xbb\xbf{}'):
            with self.subTest(payload=raw):
                with self.assertRaises(ValueError):
                    wire.sign_envelope(raw, "test-only", self.key)
                with self.assertRaises(ValueError):
                    wire.verify_envelope(self.signed_raw(raw), self.trusted)

    def test_payload_interpretation_follows_signature_verification(self):
        envelope = json.loads(self.signed_raw(b"not JSON"))
        envelope["signature"] = "0" * 128
        with self.assertRaisesRegex(ValueError, "signature"):
            wire.verify_envelope(canonical_bytes(envelope), self.trusted)

    def test_size_caps_are_applied_before_parsing_or_signing(self):
        with self.assertRaisesRegex(ValueError, "payload size"):
            wire.sign_envelope(b"a" * (wire.MAX_PAYLOAD_BYTES + 1), "test-only", self.key)
        with self.assertRaisesRegex(ValueError, "envelope size"):
            wire.verify_envelope(b" " * (wire.MAX_ENVELOPE_BYTES + 1), self.trusted)
        with self.assertRaisesRegex(ValueError, "signing key ID"):
            wire.sign_envelope(self.raw, "wrong key", self.key)

    def test_schema_matches_encoding_bounds_and_rejects_trailing_newlines(self):
        schema = json.loads((ROOT / "extensions/schema/envelope-v1.schema.json").read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        original = json.loads(wire.sign_envelope(self.raw, "test-only", self.key))
        validator.validate(original)
        self.assertEqual((wire.MAX_PAYLOAD_BYTES * 4 + 2) // 3, schema["properties"]["payload"]["maxLength"])
        for field in ("keyId", "payload", "signature"):
            bad = copy.deepcopy(original)
            bad[field] += "\n"
            with self.assertRaises(ValidationError):
                validator.validate(bad)


if __name__ == "__main__":
    unittest.main()
