"""Reviewed-source packaging and atomic signed extension snapshots, without JS execution."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import tempfile

from extension_envelope import _json_object, sign_envelope, verify_envelope
import extension_feed as feed
from release_lib import canonical_bytes, sha256_hex

MAGIC = b"anilife.extensions.v1\n"
MAX_SITE_BYTES = 64 * 1024 * 1024
MAX_SNAPSHOTS = 4096
MAX_FILES = 20000
SNAPSHOT = re.compile(r"[0-9]{16}-[0-9a-f]{64}\.json")
DIRECTORIES = {"packages", "licences", "provenance", "snapshots"}
DERIVED_FIELDS = {"package", "licence", "provenance", "sourceRevision"}
CATALOG_FIELDS = {"repository", "baseUrl", "packages", "revokedPackageHashes"}


def _no_links(path: Path) -> None:
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Extension paths cannot contain filesystem links")


def _read(path: Path, limit=1024 * 1024) -> bytes:
    _no_links(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        raise ValueError("Invalid extension file type or size")
    with path.open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Extension file exceeds byte bound")
    return raw


def source_artifacts(repo: Path) -> tuple[dict, list[dict], dict[str, bytes]]:
    """Only hash/read source files. Offline source execution belongs in a key-free job."""
    repo = Path(repo).absolute()
    source_root = repo / "extensions/sources"
    catalog = _json_object(_read(source_root / "catalog.json"))
    if set(catalog) != CATALOG_FIELDS or not isinstance(catalog["packages"], list) or len(catalog["packages"]) > 1000:
        raise ValueError("Invalid reviewed source catalog")
    packages, artifacts = [], {}
    expected_fields = set(feed.SCHEMA["$defs"]["package"]["required"]) - DERIVED_FIELDS
    for entry in catalog["packages"]:
        if (not isinstance(entry, dict) or set(entry) != expected_fields or not isinstance(entry.get("sourceId"), str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", entry["sourceId"])):
            raise ValueError("Invalid reviewed package metadata")
        root = source_root / entry["sourceId"]
        code, licence = _read(root / "source.js"), _read(root / "LICENSE")
        provenance = _json_object(_read(root / "provenance.json"))
        if (provenance.get("sourceId") != entry["sourceId"] or provenance.get("version") != entry["version"]
                or provenance.get("adaptedSha256") != sha256_hex(code) or provenance.get("licenceSha256") != sha256_hex(licence)):
            raise ValueError("Reviewed source/provenance fingerprints differ")
        code.decode("utf-8")
        documentation = {"README.md": _read(root / "README.md").decode("utf-8")}
        for capability, filename in (("text", "READING-SOURCE-V1.md"), ("pages", "READING-PAGES-V1.md")):
            if capability in entry["capabilities"]:
                documentation[filename] = _read(repo / "docs" / filename).decode("utf-8")
        provenance["documentation"] = documentation
        provenance_bytes = canonical_bytes(provenance)
        package = {**entry, "package": feed.artifact_record(code, catalog["baseUrl"], "package"),
                   "licence": {"id": provenance.get("licence"), "artifact": feed.artifact_record(licence, catalog["baseUrl"], "licence")},
                   "provenance": feed.artifact_record(provenance_bytes, catalog["baseUrl"], "provenance"),
                   "sourceRevision": provenance.get("sourceRevision")}
        for kind, raw in (("package", code), ("licence", licence), ("provenance", provenance_bytes)):
            record = package[kind]["artifact"] if kind == "licence" else package[kind]
            relative = record["url"][len(catalog["baseUrl"]):]
            if relative in artifacts and artifacts[relative] != raw:
                raise ValueError("Artifact identity collision")
            artifacts[relative] = raw
        packages.append(package)
    return catalog, packages, artifacts


def snapshot_path(payload: dict, digest: str) -> str:
    return f'snapshots/{payload["sequence"]:016d}-{digest}.json'


def _check_tree(root: Path) -> None:
    _no_links(root)
    if _read(root / ".extension-namespace", len(MAGIC)) != MAGIC:
        raise ValueError("Wrong extension namespace marker")
    total, count = 0, 0
    for path in root.rglob("*"):
        _no_links(path)
        if path.is_dir():
            if path.parent != root or path.name not in DIRECTORIES:
                raise ValueError("Unexpected extension directory")
            continue
        relative = path.relative_to(root)
        if len(relative.parts) == 1:
            if path.name not in {"manifest.json", ".extension-namespace", ".publish.lock"}:
                raise ValueError("Unexpected extension root file")
        elif len(relative.parts) != 2 or relative.parts[0] not in DIRECTORIES:
            raise ValueError("Unexpected extension artifact path")
        elif relative.parts[0] == "snapshots":
            if not SNAPSHOT.fullmatch(path.name):
                raise ValueError("Invalid extension snapshot filename")
        else:
            suffix = {"packages": ".js", "licences": ".txt", "provenance": ".json"}[relative.parts[0]]
            if not re.fullmatch(r"[0-9a-f]{64}" + re.escape(suffix), path.name):
                raise ValueError("Invalid immutable artifact filename")
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Invalid extension tree file type")
        total += info.st_size
        count += 1
        if total > MAX_SITE_BYTES or count > MAX_FILES:
            raise ValueError("Extension site exceeds its bounded retention budget")


def verify_site(root: Path, known_keys: dict[str, bytes], *, repository_id: str,
                base_url: str, now: int, allow_expired=False, manifest: bytes | None = None) -> tuple[dict, dict]:
    """Rebuild high-water state from the signed linked history, not an unsigned state file.

    Known historical keys remain available for audit after rotation/revocation.
    Installers use only currently trusted keys; serving an expired snapshot never
    grants a client an expiry exception.
    """
    root = Path(root).absolute()
    if type(now) is not int or not 1 <= now <= feed.SAFE_INTEGER:
        raise ValueError("Invalid serving verification clock")
    _check_tree(root)
    raw = _read(root / "manifest.json", 2 * 1024 * 1024) if manifest is None else manifest
    chain = []
    while True:
        verified = verify_envelope(raw, known_keys)
        payload = verified.payload
        feed.validate_payload(payload, repository_id, base_url, payload.get("issuedAt"))
        digest = sha256_hex(verified.payload_bytes)
        snapshot = _read(root / snapshot_path(payload, digest), 2 * 1024 * 1024)
        if raw != snapshot:
            raise ValueError("Serving envelope differs from its immutable snapshot")
        chain.append(raw)
        if len(chain) > MAX_SNAPSHOTS:
            raise ValueError("Extension history exceeds snapshot bound")
        if payload["previous"] is None:
            break
        previous = payload["previous"]
        raw = _read(root / snapshot_path(previous, previous["payloadSha256"]), 2 * 1024 * 1024)
    state, latest = None, None
    for raw in reversed(chain):
        authenticated = verify_envelope(raw, known_keys)
        latest, state = feed.accept_feed(raw, known_keys, repository_id=repository_id, base_url=base_url,
                                        now=authenticated.payload["issuedAt"], previous_state=state)
        for package in latest.payload["packages"]:
            for kind in feed.ARTIFACT_PATHS:
                record = package[kind]["artifact"] if kind == "licence" else package[kind]
                relative = record["url"][len(base_url):]
                feed.verify_artifact(_read(root / relative), record, base_url, kind)
    if not allow_expired:
        feed.validate_payload(latest.payload, repository_id, base_url, now)
    elif type(now) is not int or latest.payload["issuedAt"] > now + feed.CLOCK_SKEW:
        raise ValueError("Invalid serving verification clock")
    return latest.payload, state


def _atomic_write(path: Path, raw: bytes, *, immutable: bool) -> None:
    _no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if immutable and path.exists():
        if _read(path, max(len(raw), 1)) != raw:
            raise ValueError("Immutable extension bytes already differ")
        return
    descriptor, name = tempfile.mkstemp(prefix=".extension-", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if immutable:
            os.link(temporary, path)
        else:
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def publication_lock(root: Path):
    root = Path(root).absolute()
    _no_links(root)
    root.mkdir(parents=True, exist_ok=True)
    marker = root / ".extension-namespace"
    if not marker.exists():
        if any(root.iterdir()):
            raise ValueError("Refusing to initialize a nonempty extension namespace")
        _atomic_write(marker, MAGIC, immutable=True)
    _check_tree(root)
    lock = root / ".publish.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        raise ValueError("Extension publication is already locked") from None
    try:
        os.close(descriptor)
        yield root
    finally:
        lock.unlink(missing_ok=True)


def publish(root: Path, repo: Path, private_key, key_id: str, known_keys: dict[str, bytes], *, now: int,
            lifetime=14 * 24 * 60 * 60, revoked_key_ids=frozenset()) -> dict:
    catalog, packages, artifacts = source_artifacts(repo)
    if (key_id in revoked_key_ids or known_keys.get(key_id) != private_key.public_key_xonly.format()
            or type(lifetime) is not int or not 0 < lifetime <= feed.MAX_LIFETIME):
        raise ValueError("Invalid extension publisher key or lifetime")
    with publication_lock(root) as root:
        previous = None
        if (root / "manifest.json").exists():
            _, previous = verify_site(root, known_keys, repository_id=catalog["repository"]["id"],
                                      base_url=catalog["baseUrl"], now=now, allow_expired=True)
        payload = {"contract": "anilife.extension-feed.v1", "repository": catalog["repository"],
                   "sequence": previous["sequence"] + 1 if previous else 1, "issuedAt": now, "expiresAt": now + lifetime,
                   "previous": {"sequence": previous["sequence"], "payloadSha256": previous["payloadSha256"]} if previous else None,
                   "packages": packages, "revokedPackageHashes": catalog["revokedPackageHashes"]}
        feed.validate_payload(payload, catalog["repository"]["id"], catalog["baseUrl"], now)
        payload_bytes = canonical_bytes(payload)
        snapshot = root / snapshot_path(payload, sha256_hex(payload_bytes))
        if snapshot.exists():
            raw = _read(snapshot, 2 * 1024 * 1024)
            pending = verify_envelope(raw, known_keys)
            if pending.payload_bytes != payload_bytes or pending.key_id != key_id:
                raise ValueError("Pending snapshot publisher differs; retry at a later issuance time")
        else:
            raw = sign_envelope(payload_bytes, key_id, private_key)
        _, state = feed.accept_feed(raw, known_keys, repository_id=catalog["repository"]["id"], base_url=catalog["baseUrl"],
                                          now=now, previous_state=previous, revoked_key_ids=revoked_key_ids)
        for relative, data in artifacts.items():
            _atomic_write(root / relative, data, immutable=True)
        _atomic_write(snapshot, raw, immutable=True)
        _, checked = verify_site(root, known_keys, repository_id=catalog["repository"]["id"], base_url=catalog["baseUrl"], now=now, manifest=raw)
        if checked != state:
            raise ValueError("Staged extension history differs from accepted state")
        _atomic_write(root / "manifest.json", raw, immutable=False)
        return {"sequence": state["sequence"], "payloadSha256": state["payloadSha256"],
                "envelopeSha256": sha256_hex(raw), "packages": len(packages), "artifacts": len(artifacts)}
