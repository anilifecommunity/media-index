"""Retention must preserve rollback, immutable bytes and every assigned identity."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import jsonschema

import prepare_publication_v2 as publication
import release_v2 as v2
from test_release_v2 import DETAILS, PAGES, STAMP


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="anilife-publication-")
        self.base = Path(self.temporary.name)
        self.root = self.base / "v2"

    def tearDown(self):
        self.temporary.cleanup()

    def build(self, label, root=None, details=None):
        details = copy.deepcopy(DETAILS if details is None else details)
        details[0]["titles"]["display"] = label
        targets = {(item["ref"]["kind"], item["ref"]["mediaKey"]) for item in details}
        pages = [page for page in PAGES if (page["ref"]["kind"], page["ref"]["mediaKey"]) in targets]
        return v2.write_release(root or self.root, details, pages, STAMP, publish=True)["manifest"]["releaseId"]

    def three(self):
        return [self.build(label) for label in ("first", "second", "third")]

    def test_retention_noop_and_rollback_preserve_history_and_immutable_bytes(self):
        first, second, third = self.three()
        checks = v2.contract.validators()
        history = v2.retained_history(self.root, checks)
        pointer = (self.root / "manifest.json").read_bytes()
        result = publication.prepare(self.root, second, STAMP)
        self.assertEqual([first], result["removed"])
        self.assertEqual({second, third}, set(result["retained"]))
        self.assertTrue(result["dataChanged"])
        self.assertEqual(history, v2.retained_history(self.root, checks))
        self.assertEqual(pointer, (self.root / "manifest.json").read_bytes())
        self.assertFalse(publication.prepare(self.root, third, STAMP)["dataChanged"])
        self.assertEqual({second, third}, {p.name for p in (self.root / "releases").iterdir()})
        v2.promote(self.root, second)
        publication.prepare(self.root, third, STAMP)
        self.assertEqual(history, v2.retained_history(self.root, checks))
        status = json.loads((self.root / "publication.json").read_bytes())
        self.assertEqual(second, status["releaseId"])
        self.assertEqual(third, status["previousReleaseId"])
        self.assertEqual(STAMP, status["servedGeneratedAt"])

    def test_budget_failure_keeps_all_generations_and_pointer(self):
        releases = self.three()
        pointer = (self.root / "manifest.json").read_bytes()
        with self.assertRaisesRegex(ValueError, "byte budget"):
            publication.prepare(self.root, releases[-2], STAMP, max_site_bytes=1)
        self.assertEqual(set(releases), {p.name for p in (self.root / "releases").iterdir()})
        self.assertEqual(pointer, (self.root / "manifest.json").read_bytes())
        self.assertFalse((self.root / "publication.json").exists())

    def test_status_rejects_self_previous_pointer_and_naive_timestamps(self):
        release = self.build("initial")
        publication.prepare(self.root, release, STAMP)
        status_path = self.root / "publication.json"
        status = json.loads(status_path.read_bytes())
        status["previousReleaseId"] = release
        status_path.write_text(json.dumps(status), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "must differ"):
            publication.prepare(self.root, release, STAMP)
        status["previousReleaseId"] = None
        status["checkedAt"] = "2026-11-27T00:00:00"
        status_path.write_text(json.dumps(status), encoding="utf-8")
        with self.assertRaises((ValueError, jsonschema.ValidationError)):
            publication.prepare(self.root, release, STAMP)
        self.assertEqual(release, v2.verify(self.root)["manifest"]["releaseId"])

    def test_corrupt_retained_generation_cannot_be_pruned_away(self):
        releases = self.three()
        payload = next((self.root / "releases" / releases[0] / "media").rglob("*.json"))
        payload.write_bytes(payload.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            publication.prepare(self.root, releases[-2], STAMP)
        self.assertEqual(3, len(list((self.root / "releases").iterdir())))

    def test_retention_cannot_erase_a_binding_missing_from_newer_generations(self):
        original = self.base / "original"
        first = self.build("original", root=original)
        victim = next(item for item in DETAILS if any(alias["verified"] for alias in item["ref"]["aliases"]))
        target = (victim["ref"]["kind"], victim["ref"]["mediaKey"])
        reduced = [item for item in DETAILS if (item["ref"]["kind"], item["ref"]["mediaKey"]) != target]
        self.assertEqual(len(DETAILS) - 1, len(reduced))
        second = self.build("second", details=reduced)
        self.build("third", details=reduced)
        shutil.copytree(original / "releases" / first, self.root / "releases" / first)
        with self.assertRaisesRegex(ValueError, "identity history"):
            publication.prepare(self.root, second, STAMP)
        self.assertEqual(3, len(list((self.root / "releases").iterdir())))


    def test_retention_allows_pruning_a_pending_alias_resolved_by_a_newer_binding(self):
        base = copy.deepcopy(DETAILS)
        index = next(i for i, item in enumerate(base) if item["ref"]["kind"] == "ANIME")
        claim = {"namespace": "mal:anime", "id": 987654, "provenance": {"source": "contract-test"}}
        pending = copy.deepcopy(base)
        pending[index]["ref"]["aliases"].append({**claim, "verified": False})
        resolved = copy.deepcopy(base)
        resolved[index]["ref"]["aliases"].append({**claim, "verified": True})

        first = self.build("first", details=pending)
        second = self.build("second", details=resolved)
        third = self.build("third", details=resolved)

        result = publication.prepare(self.root, second, STAMP)
        self.assertEqual([first], result["removed"])
        self.assertEqual({second, third}, set(result["retained"]))
        bindings = v2.retained_history(self.root, v2.contract.validators())["bindings"]
        self.assertTrue(any(
            entry.get("alias", {}).get("namespace") == "mal:anime"
            and entry.get("alias", {}).get("id") == 987654
            for entry in bindings
        ))


if __name__ == "__main__":
    unittest.main()
