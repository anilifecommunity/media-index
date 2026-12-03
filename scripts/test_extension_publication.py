"""Offline real-source packaging, signed linked-history and atomic failure checks."""

import copy
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from coincurve import PrivateKey

import extension_publication as publication
import publish_extensions as cli
from extension_envelope import verify_envelope
from release_lib import canonical_bytes, sha256_hex
from test_extension_feed import BASE, NOW

REPO = Path(__file__).resolve().parent.parent


class ExtensionPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "extensions"
        self.key = PrivateKey()
        self.keys = {"test-only": self.key.public_key_xonly.format()}

    def publish(self, **kwargs):
        return publication.publish(self.root, REPO, self.key, "test-only", self.keys, now=NOW, **kwargs)

    def verify(self, **kwargs):
        return publication.verify_site(self.root, self.keys, repository_id="anilife-official", base_url=BASE, now=NOW, **kwargs)

    def test_real_pinned_source_has_deterministic_code_licence_and_complete_instructions(self):
        catalog, packages, artifacts = publication.source_artifacts(REPO)
        again = publication.source_artifacts(REPO)
        self.assertEqual((catalog, packages, artifacts), again)
        self.assertEqual({"gutenberg", "mangapill"}, {package["sourceId"] for package in packages})
        package = next(package for package in packages if package["sourceId"] == "gutenberg")
        self.assertEqual("gutenberg", package["sourceId"])
        self.assertEqual("unknown-conservative", package["visibility"])
        self.assertEqual(7, package["minAppVersionCode"])
        self.assertEqual("810e6f2a76b4c8c07debb9bb25ffa53339b4caa266e60fff5001a0e3756250c0", package["package"]["sha256"])
        self.assertEqual("2dab8655c782245d4042de3a794ea7f2272d3f1c40e038a5f24f8db35c65ebfb", sha256_hex(canonical_bytes(package)))
        self.assertEqual(5, len(artifacts))  # Both owned sources share the exact full GPL text.
        raw_provenance = artifacts[package["provenance"]["url"][len(BASE):]]
        provenance = json.loads(raw_provenance)
        self.assertIn("required notices", provenance["documentation"]["README.md"])
        self.assertIn("getChapterContent", provenance["documentation"]["READING-SOURCE-V1.md"])
        licence = artifacts[package["licence"]["artifact"]["url"][len(BASE):]]
        self.assertIn(b"GNU GENERAL PUBLIC LICENSE", licence)
        self.assertIn(b"Version 3, 29 June 2007", licence)
        manga = next(package for package in packages if package["sourceId"] == "mangapill")
        manga_provenance = json.loads(artifacts[manga["provenance"]["url"][len(BASE):]])
        self.assertIn("getPages", manga_provenance["documentation"]["READING-PAGES-V1.md"])
        self.assertNotIn("READING-SOURCE-V1.md", manga_provenance["documentation"])

    def test_publish_and_refresh_keep_immutable_artifacts_and_rebuild_state_from_signed_history(self):
        first = self.publish()
        self.assertEqual(1, first["sequence"])
        self.assertEqual(2, first["packages"])
        _, initial_state = self.verify()
        before = {path: path.read_bytes() for directory in ("packages", "licences", "provenance") for path in (self.root / directory).iterdir()}
        second = self.publish()
        payload, state = self.verify()
        self.assertEqual(2, second["sequence"])
        self.assertEqual(initial_state["payloadSha256"], payload["previous"]["payloadSha256"])
        self.assertEqual(initial_state["packages"], state["packages"])
        self.assertEqual(2, len(list((self.root / "snapshots").iterdir())))
        for path, raw in before.items():
            self.assertEqual(raw, path.read_bytes())
        self.assertFalse((self.root / ".publish.lock").exists())

    def test_corrupt_missing_or_replaced_artifact_cannot_advance_pointer(self):
        self.publish()
        pointer = (self.root / "manifest.json").read_bytes()
        path = next((self.root / "packages").iterdir())
        original = path.read_bytes()
        path.write_bytes(original + b"tampered")
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(pointer, (self.root / "manifest.json").read_bytes())
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()
        path.write_bytes(original)
        self.verify()

    def test_failed_final_swap_preserves_serving_and_retry_ignores_unlinked_signed_snapshot(self):
        self.publish()
        pointer = (self.root / "manifest.json").read_bytes()
        with patch.object(publication.os, "replace", side_effect=OSError("synthetic swap failure")):
            with self.assertRaises(OSError):
                self.publish()
        self.assertEqual(pointer, (self.root / "manifest.json").read_bytes())
        self.assertEqual(1, self.verify()[1]["sequence"])
        self.assertFalse((self.root / ".publish.lock").exists())
        self.assertEqual(2, self.publish()["sequence"])
        self.assertEqual(2, self.verify()[1]["sequence"])
        self.assertFalse(list(self.root.rglob("*.tmp")))

    def test_historical_source_removal_does_not_erase_package_high_water(self):
        self.publish()
        catalog, packages, artifacts = publication.source_artifacts(REPO)
        removed = {**catalog, "packages": []}
        with patch.object(publication, "source_artifacts", return_value=(removed, [], {})):
            self.publish()
        self.assertIn("quickjs:gutenberg", self.verify()[1]["packages"])
        downgraded = copy.deepcopy(packages)
        downgraded[0]["versionCode"] = 2
        with patch.object(publication, "source_artifacts", return_value=(catalog, downgraded, artifacts)):
            with self.assertRaisesRegex(ValueError, "rollback"):
                self.publish()
        self.assertEqual(2, self.verify()[1]["sequence"])

    def test_revocation_is_preserved_and_historical_keys_can_be_audited_after_rotation(self):
        self.publish()
        catalog, packages, _ = publication.source_artifacts(REPO)
        revoked = {**catalog, "packages": [], "revokedPackageHashes": [packages[0]["package"]["sha256"]]}
        replacement = PrivateKey()
        self.keys["replacement-test-only"] = replacement.public_key_xonly.format()
        with patch.object(publication, "source_artifacts", return_value=(revoked, [], {})):
            publication.publish(self.root, REPO, replacement, "replacement-test-only", self.keys, now=NOW + 1,
                                revoked_key_ids=frozenset({"test-only"}))
        latest = verify_envelope((self.root / "manifest.json").read_bytes(), self.keys)
        self.assertEqual("replacement-test-only", latest.key_id)
        self.assertEqual(revoked["revokedPackageHashes"], self.verify()[1]["revokedPackageHashes"])
        with self.assertRaisesRegex(ValueError, "publisher key"):
            self.publish(revoked_key_ids=frozenset({"test-only"}))

    def test_expired_serving_can_refresh_but_clients_and_default_verification_still_refuse_it(self):
        self.publish(lifetime=1)
        with self.assertRaisesRegex(ValueError, "lifetime"):
            publication.verify_site(self.root, self.keys, repository_id="anilife-official", base_url=BASE, now=NOW + 2)
        publication.verify_site(self.root, self.keys, repository_id="anilife-official", base_url=BASE, now=NOW + 2, allow_expired=True)
        self.assertEqual(2, publication.publish(self.root, REPO, self.key, "test-only", self.keys, now=NOW + 2)["sequence"])

    def test_wrong_namespace_busy_lock_extra_files_and_retention_overflow_do_not_change_pointer(self):
        self.root.mkdir()
        (self.root / "metadata.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "nonempty"):
            self.publish()
        self.assertFalse((self.root / ".extension-namespace").exists())
        (self.root / "metadata.json").unlink()
        self.publish()
        pointer = (self.root / "manifest.json").read_bytes()
        with publication.publication_lock(self.root):
            with self.assertRaisesRegex(ValueError, "locked"):
                self.publish()
        with patch.object(publication, "MAX_SITE_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "retention budget"):
                self.publish()
        (self.root / "unexpected.txt").write_text("not publishable")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            self.verify()
        self.assertEqual(pointer, (self.root / "manifest.json").read_bytes())

    def test_links_cannot_escape_or_redirect_source_publication(self):
        outside = Path(self.temporary.name) / "outside"
        outside.mkdir()
        try:
            self.root.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Filesystem symlink privilege is unavailable on this Windows host")
        with self.assertRaisesRegex(ValueError, "filesystem links"):
            self.publish()
        self.assertEqual([], list(outside.iterdir()))

    def test_immutable_same_bytes_reuse_different_bytes_are_refused(self):
        path = self.root / "packages" / ("a" * 64 + ".js")
        publication._atomic_write(path, b"first", immutable=True)
        publication._atomic_write(path, b"first", immutable=True)
        with self.assertRaisesRegex(ValueError, "already differ"):
            publication._atomic_write(path, b"other", immutable=True)
        self.assertEqual(b"first", path.read_bytes())

    def test_cli_uses_only_dedicated_key_and_never_logs_its_value(self):
        public_path = Path(self.temporary.name) / "public-keys.json"
        public_path.write_bytes(canonical_bytes({"activeKeyId": "test-only", "keys": {"test-only": self.keys["test-only"].hex()}, "revokedKeyIds": []}))
        arguments = ["--root", str(self.root), "--keys", str(public_path)]
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors), patch.object(cli.time, "time", return_value=NOW):
            with patch.dict(os.environ, {"EXTENSION_SIGNING_KEY_HEX": self.key.to_hex()}):
                self.assertEqual(0, cli.main(["publish", *arguments]))
                self.assertNotIn("EXTENSION_SIGNING_KEY_HEX", os.environ)
            self.assertEqual(0, cli.main(["verify", *arguments]))
            with patch.dict(os.environ, {"EXTENSION_SIGNING_KEY_HEX": "invalid-not-a-real-secret"}):
                self.assertEqual(1, cli.main(["publish", *arguments]))
        self.assertNotIn(self.key.to_hex(), output.getvalue() + errors.getvalue())
        self.assertNotIn("invalid-not-a-real-secret", output.getvalue() + errors.getvalue())
        self.assertEqual("ValueError", errors.getvalue().split("(")[1].split(")")[0])

    def test_source_fingerprint_changes_are_refused_before_signing(self):
        original = publication._read
        def changed(path, limit=1024 * 1024):
            raw = original(path, limit)
            return raw + b"modified" if path.name == "source.js" else raw
        with patch.object(publication, "_read", side_effect=changed), patch.object(publication, "sign_envelope") as signer:
            with self.assertRaisesRegex(ValueError, "fingerprints differ"):
                self.publish()
            signer.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_public_anchor_configuration_and_revocation_errors_are_checked(self):
        configured, active, revoked = cli.trusted_keys(REPO / "extensions/trusted-keys.json")
        if active is not None:
            self.assertIn(active, configured)
            self.assertNotIn(active, revoked)
        path = Path(self.temporary.name) / "invalid-public-keys.json"
        valid = {"activeKeyId": "test-only", "keys": {"test-only": self.keys["test-only"].hex()}, "revokedKeyIds": []}
        for change in [{"activeKeyId": "missing"}, {"revokedKeyIds": ["test-only"]},
                       {"revokedKeyIds": ["unknown"]}, {"keys": {"test-only": "f" * 64}},
                       {"keys": {"test-only\n": self.keys["test-only"].hex()}}, {"unexpected": True}]:
            with self.subTest(field=next(iter(change))):
                path.write_bytes(canonical_bytes({**valid, **change}))
                with self.assertRaises(ValueError):
                    cli.trusted_keys(path)


if __name__ == "__main__":
    unittest.main()
