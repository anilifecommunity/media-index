"""Offline signed-feed policy and package-integrity tests; no network or saved keys."""

import copy
import json
from pathlib import Path
import unittest

from coincurve import PrivateKey

import extension_feed as feed
from extension_envelope import sign_envelope
from release_lib import canonical_bytes, sha256_hex

BASE = "https://anilifecommunity.github.io/media-index/extensions/"
NOW = 1800000000
ROOT = Path(__file__).resolve().parent.parent


def sample_package():
    return {
        "engine": "quickjs", "language": "javascript", "sourceId": "fixture", "name": "Test novel source",
        "version": "1.0.0", "versionCode": 1, "hostApi": 1, "minAppVersionCode": 1,
        "minAndroidApi": 22, "abis": [], "capabilities": ["search", "detail", "chapters", "text"],
        "contentKinds": ["NOVEL"], "humanLanguages": ["en"], "visibility": "unknown-conservative",
        "package": feed.artifact_record(b"function getInfo() { return {}; }", BASE, "package"),
        "licence": {"id": "GPL-3.0-only", "artifact": feed.artifact_record(b"Test licence fixture", BASE, "licence")},
        "provenance": feed.artifact_record(b'{"origin":"synthetic"}', BASE, "provenance"),
        "sourceRevision": "0" * 40,
    }


def sample_payload():
    return {
        "contract": "anilife.extension-feed.v1", "repository": {"id": "anilife-official", "name": "Anilife Sources"},
        "sequence": 1, "issuedAt": NOW - 60, "expiresAt": NOW + 86400, "previous": None,
        "packages": [sample_package()], "revokedPackageHashes": [],
    }


def next_payload(payload, **changes):
    return {**copy.deepcopy(payload), "sequence": payload["sequence"] + 1, "issuedAt": payload["issuedAt"] + 1,
            "previous": {"sequence": payload["sequence"], "payloadSha256": sha256_hex(canonical_bytes(payload))}, **changes}


class ExtensionFeedTests(unittest.TestCase):
    def setUp(self):
        self.key = PrivateKey()
        self.trusted = {"test-only": self.key.public_key_xonly.format()}
        self.payload = sample_payload()

    def accept(self, payload, previous=None, **kwargs):
        data = sign_envelope(canonical_bytes(payload), "test-only", self.key)
        return feed.accept_feed(data, self.trusted, repository_id="anilife-official", base_url=BASE,
                                now=NOW, previous_state=previous, **kwargs)

    def test_valid_idempotent_and_rotated_independently_trusted_key(self):
        _, state = self.accept(self.payload)
        before = copy.deepcopy(state)
        _, repeated = self.accept(self.payload, state)
        self.assertEqual(state, repeated)
        self.assertIsNot(state, repeated)
        successor = next_payload(self.payload)
        rotated = PrivateKey()
        data = sign_envelope(canonical_bytes(successor), "rotated-test-only", rotated)
        keys = {**self.trusted, "rotated-test-only": rotated.public_key_xonly.format()}
        _, updated = feed.accept_feed(data, keys, repository_id="anilife-official", base_url=BASE,
                                     now=NOW, previous_state=state)
        self.assertEqual(2, updated["sequence"])
        self.assertEqual(before, state)
        with self.assertRaisesRegex(ValueError, "Unknown signing key"):
            feed.accept_feed(data, self.trusted, repository_id="anilife-official", base_url=BASE, now=NOW)
        with self.assertRaisesRegex(ValueError, "Unknown signing key"):
            self.accept(self.payload, revoked_key_ids=frozenset({"test-only"}))

    def test_replay_fork_chain_mismatch_and_expiry_do_not_modify_state(self):
        _, state = self.accept(self.payload)
        successor = next_payload(self.payload)
        _, latest = self.accept(successor, state)
        original = copy.deepcopy(latest)
        invalid = [self.payload, {**successor, "expiresAt": NOW + 3600},
                   {**next_payload(successor), "previous": {"sequence": 2, "payloadSha256": "0" * 64}},
                   {**next_payload(successor), "issuedAt": successor["issuedAt"] - 1}]
        for payload in invalid:
            with self.subTest(sequence=payload["sequence"]):
                with self.assertRaises(ValueError):
                    self.accept(payload, latest)
                self.assertEqual(original, latest)
        expired = {**self.payload, "expiresAt": NOW}
        with self.assertRaisesRegex(ValueError, "lifetime"):
            self.accept(expired)

    def test_sleeping_clients_can_skip_generations_but_package_high_water_still_applies(self):
        self.payload["packages"][0]["versionCode"] = 5
        _, state = self.accept(self.payload)
        skipped = {**next_payload(self.payload), "sequence": 10,
                   "previous": {"sequence": 9, "payloadSha256": "a" * 64}}
        _, updated = self.accept(skipped, state)
        self.assertEqual(10, updated["sequence"])
        skipped["packages"][0]["versionCode"] = 4
        with self.assertRaisesRegex(ValueError, "Package version rollback"):
            self.accept(skipped, state)

    def test_removed_sources_keep_version_history_and_same_version_metadata_is_immutable(self):
        self.payload["packages"][0]["versionCode"] = 5
        _, state = self.accept(self.payload)
        removed = next_payload(self.payload, packages=[])
        _, after_removal = self.accept(removed, state)
        self.assertIn("quickjs:fixture", after_removal["packages"])
        restored = next_payload(removed, packages=copy.deepcopy(self.payload["packages"]))
        restored["packages"][0]["versionCode"] = 4
        with self.assertRaisesRegex(ValueError, "Package version rollback"):
            self.accept(restored, after_removal)
        restored["packages"][0]["versionCode"] = 5
        restored["packages"][0]["name"] = "Changed metadata"
        with self.assertRaisesRegex(ValueError, "immutable version"):
            self.accept(restored, after_removal)
        restored["packages"][0]["versionCode"] = 6
        self.assertEqual(6, self.accept(restored, after_removal)[1]["packages"]["quickjs:fixture"]["versionCode"])

    def test_package_revocations_are_cumulative_and_revoked_bytes_cannot_be_installed(self):
        digest = self.payload["packages"][0]["package"]["sha256"]
        revoked = next_payload(self.payload, packages=[], revokedPackageHashes=[digest])
        _, state = self.accept(revoked)
        with self.assertRaisesRegex(ValueError, "history was removed"):
            self.accept(next_payload(revoked, revokedPackageHashes=[]), state)
        with self.assertRaisesRegex(ValueError, "Revoked package is active"):
            self.accept(next_payload(revoked, packages=self.payload["packages"]), state)

    def test_times_sequences_and_schema_types_are_bounded(self):
        invalid = [{"issuedAt": NOW + feed.CLOCK_SKEW + 1}, {"expiresAt": NOW + feed.MAX_LIFETIME},
                   {"expiresAt": self.payload["issuedAt"]}, {"sequence": 0}, {"sequence": True},
                   {"sequence": 1.0}, {"issuedAt": float(NOW - 60)}, {"expiresAt": float(NOW + 1)},
                   {"sequence": feed.SAFE_INTEGER + 1}, {"sequence": 2},
                   {"previous": {"sequence": 1, "payloadSha256": "a" * 64}},
                   {"repository": {"id": "other", "name": "Anilife Sources"}}, {"unknownField": 1},
                   {"revokedPackageHashes": ["a" * 64] * 2}, {"packages": self.payload["packages"] * 2}]
        for change in invalid:
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    self.accept({**self.payload, **change})

    def test_runtime_requirements_and_metadata_do_not_silently_expand(self):
        invalid = [{"engine": "unreviewed"}, {"language": "dart"}, {"hostApi": 0}, {"hostApi": 1.0},
                   {"minAndroidApi": 21}, {"abis": ["x86"]}, {"minAppVersionCode": True},
                   {"sourceId": "../escape"}, {"name": "Hidden\nlabel"}, {"name": "\ud800"},
                   {"visibility": "safe"}, {"contentKinds": ["MANGA"]}, {"capabilities": ["text"]},
                   {"humanLanguages": ["en\n"]}, {"contentKinds": ["NOVEL", "NOVEL"]}]
        for change in invalid:
            with self.subTest(field=next(iter(change))):
                bad = copy.deepcopy(self.payload)
                bad["packages"][0].update(change)
                with self.assertRaises((ValueError, UnicodeEncodeError)):
                    self.accept(bad)

    def test_unsupported_requirements_remain_listable_but_cannot_be_installed(self):
        package = self.payload["packages"][0]
        context = dict(app_version_code=5, android_api=22, abi="armeabi-v7a")
        self.assertIsNone(feed.compatibility_reason(package, **context))
        for field, value, reason in [("hostApi", 2, "host-api"), ("minAppVersionCode", 6, "app-version"),
                                     ("minAndroidApi", 23, "android-api"), ("abis", ["arm64-v8a"], "abi")]:
            with self.subTest(field=field):
                payload = copy.deepcopy(self.payload)
                payload["packages"][0][field] = value
                verified, _ = self.accept(payload)
                self.assertEqual(reason, feed.compatibility_reason(verified.payload["packages"][0], **context))
        with self.assertRaises(ValueError):
            feed.compatibility_reason(package, **{**context, "android_api": True})

    def test_artifact_paths_hash_sizes_and_exact_bytes(self):
        for kind in feed.ARTIFACT_PATHS:
            raw = b"reviewed exact bytes\n"
            record = feed.artifact_record(raw, BASE, kind)
            feed.verify_artifact(raw, record, BASE, kind)
            for replacement in (raw[:-1], raw + b"x"):
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    feed.verify_artifact(replacement, record, BASE, kind)
        for url in ["http://evil.invalid/file.js", BASE + "../file.js", BASE + "%2e%2e/file.js",
                    self.payload["packages"][0]["package"]["url"] + "?token=secret",
                    self.payload["packages"][0]["package"]["url"] + "#fragment"]:
            bad = copy.deepcopy(self.payload)
            bad["packages"][0]["package"]["url"] = url
            with self.assertRaisesRegex(ValueError, "URL"):
                self.accept(bad)
        for size in [0, True, 1.0, 1048577]:
            bad = copy.deepcopy(self.payload)
            bad["packages"][0]["package"]["bytes"] = size
            with self.assertRaises(ValueError):
                self.accept(bad)
        for base in ["http://localhost/extensions/", BASE + "../", BASE + "?q=1", "https://user@example.org/extensions/"]:
            with self.assertRaises(ValueError):
                feed.artifact_record(b"a", base, "package")
        with self.assertRaises(ValueError):
            feed.verify_artifact(b"a", {**feed.artifact_record(b"a", BASE, "package"), "bytes": True}, BASE, "package")
        with self.assertRaises(ValueError):
            feed.artifact_record(b"a" * 1048577, BASE, "package")

    def test_persisted_state_damage_identity_and_history_limits_are_not_a_trust_reset(self):
        _, state = self.accept(self.payload)
        for change in [{"repositoryId": "other"}, {"baseUrl": "https://other.invalid/extensions/"},
                       {"sequence": True}, {"payloadSha256": "bad"}, {"packages": []},
                       {"revokedPackageHashes": ["bad"]}, {"packages": {"quickjs:x": {"versionCode": 1}}}]:
            with self.subTest(change=change):
                with self.assertRaisesRegex(ValueError, "persisted"):
                    self.accept(next_payload(self.payload), {**state, **change})

    def test_published_signed_policy_vectors(self):
        fixtures = json.loads((ROOT / "extensions/fixtures/feed-policy-v1.json").read_text(encoding="utf-8"))
        keys = {name: bytes.fromhex(value) for name, value in fixtures["trustedKeys"].items()}
        for vector in fixtures["vectors"]:
            with self.subTest(vector=vector["id"]):
                args = dict(repository_id=fixtures["repositoryId"], base_url=fixtures["baseUrl"], now=vector["now"],
                            previous_state=vector["previousState"], revoked_key_ids=frozenset(vector["revokedKeyIds"]))
                raw = canonical_bytes(vector["envelope"])
                if vector["valid"]:
                    verified, state = feed.accept_feed(raw, keys, **args)
                    self.assertEqual(vector["payloadSha256"], sha256_hex(verified.payload_bytes))
                    self.assertEqual(vector["expectedState"], state)
                    if "expectedCompatibility" in vector:
                        for package in verified.payload["packages"]:
                            self.assertEqual(vector["expectedCompatibility"], feed.compatibility_reason(
                                package, app_version_code=1, android_api=22, abi="armeabi-v7a"))
                else:
                    with self.assertRaises(ValueError):
                        feed.accept_feed(raw, keys, **args)


if __name__ == "__main__":
    unittest.main()
