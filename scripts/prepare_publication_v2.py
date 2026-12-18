"""Bound a static v2 site while preserving its current/previous releases and identity history."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import jsonschema
import media_contract_v2 as contract
import release_v2 as v2
from release_lib import canonical_bytes

MAX_SITE_BYTES = 750 * 1024 * 1024
SCHEMA = Path(__file__).resolve().parent.parent / "schema/publication-v2.schema.json"
SITE_INDEX = Path(__file__).resolve().parent.parent / "site/index.html"


def validate_status(validator, status):
    validator.validate(status)
    for field in ("checkedAt", "inputUpdatedAt", "servedGeneratedAt"):
        value = status[field]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})", value):
            raise ValueError("Invalid publication timestamp")
        if datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is None:
            raise ValueError("Publication timestamp requires an offset")


def preserves_identity_history(before, after):
    """Bindings must survive retention; a pending alias may disappear only when a newer
    binding to one of its historical candidates supersedes it."""
    if canonical_bytes(before["bindings"]) != canonical_bytes(after["bindings"]):
        return False
    bound = {v2.binding_key(entry): entry["target"] for entry in after["bindings"]}
    after_pending = {v2.binding_key(entry) for entry in after["unresolvedAliases"]}
    for entry in before["unresolvedAliases"]:
        key = v2.binding_key(entry)
        if key in after_pending:
            continue
        target = bound.get(key)
        if target is None or target not in entry["candidates"]:
            return False
    return True


def prepare(root, previous_release, input_updated_at, *, max_site_bytes=MAX_SITE_BYTES):
    root = Path(root)
    if root.is_symlink() or root.is_junction():
        raise ValueError("Publication root cannot be a filesystem link")
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")),
        format_checker=jsonschema.FormatChecker())
    with v2.publication_lock(root) as root:
        allowed = {"releases", "manifest.json", ".v2-namespace", ".publish.lock", "publication.json"}
        if any(path.name not in allowed for path in root.iterdir()):
            raise ValueError("Unexpected file in publication namespace")
        checks = contract.validators()
        current = v2.verify(root, checks=checks)["manifest"]
        release_id = current["releaseId"]
        status_path = root / "publication.json"
        old_status = None
        if status_path.exists():
            if status_path.is_symlink() or status_path.stat().st_size > 4096:
                raise ValueError("Invalid publication status file")
            old_status = json.loads(status_path.read_bytes())
            validate_status(validator, old_status)
            if old_status["previousReleaseId"] == old_status["releaseId"]:
                raise ValueError("Previous generation must differ from current generation")
            if old_status["releaseId"] != previous_release:
                raise ValueError("Previous pointer does not match publication history")
        generations = sorted(path.name for path in (root / "releases").iterdir())
        if previous_release is not None and previous_release not in generations:
            raise ValueError("Previous release is not retained")
        previous = previous_release
        if previous == release_id:
            previous = old_status["previousReleaseId"] if old_status else None
        if previous is None and len(generations) > 1:
            raise ValueError("Previous serving generation is unknown")
        retained = sorted({release_id} | ({previous} if previous else set()))
        before = v2.retained_history(root, checks)
        after = v2.retained_history(root, checks, retained)
        if not preserves_identity_history(before, after):
            raise ValueError("Retention would discard assigned identity history")
        status = {"schemaVersion": "1.0.0", "recordType": "publication-status", "releaseId": release_id,
            "previousReleaseId": previous, "checkedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "inputUpdatedAt": input_updated_at, "servedGeneratedAt": current["generatedAt"],
            "dataChanged": previous_release != release_id}
        validate_status(validator, status)
        raw = canonical_bytes(status)
        public_files = [root / "manifest.json", root / ".v2-namespace"]
        for item in retained:
            public_files.extend(path for path in v2._path(root, f"releases/{item}").rglob("*") if path.is_file())
        total = sum(path.stat().st_size for path in public_files) + len(raw) + SITE_INDEX.stat().st_size
        if total > max_site_bytes:
            raise ValueError("Static publication exceeds its byte budget")
        removed = []
        release_root = (root / "releases").resolve()
        for item in sorted(set(generations) - set(retained)):
            target = v2._path(root, f"releases/{item}")
            if (not re.fullmatch(r"rel-[0-9a-f]{16}", item) or target.is_symlink() or target.is_junction()
                    or target.resolve().parent != release_root or not target.resolve().is_relative_to(root)):
                raise ValueError("Unsafe release retention path")
            shutil.rmtree(target)
            removed.append(item)
        descriptor, name = tempfile.mkstemp(prefix=".publication-", suffix=".tmp", dir=root)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, status_path)
        finally:
            temporary.unlink(missing_ok=True)
        return {"releaseId": release_id, "retained": retained, "removed": removed,
            "siteBytes": total, "dataChanged": status["dataChanged"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--previous-release")
    parser.add_argument("--input-updated-at", required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(prepare(args.root, args.previous_release, args.input_updated_at)))
        return 0
    except (ValueError, OSError, KeyError, jsonschema.ValidationError) as error:
        reason = "Invalid publication status fields" if isinstance(error, jsonschema.ValidationError) else str(error)
        print(f"Publication preparation refused: {reason}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
