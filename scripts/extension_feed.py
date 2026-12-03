"""Signed official JS feed policy. Pure checks: no network, keys on disk or code execution."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
from typing import Mapping

from jsonschema import Draft202012Validator, ValidationError

from extension_envelope import VerifiedEnvelope, verify_envelope
from release_lib import canonical_bytes, sha256_hex

SCHEMA = json.loads((Path(__file__).resolve().parent.parent / "extensions/schema/feed-v1.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
MAX_LIFETIME = 31 * 24 * 60 * 60
CLOCK_SKEW = 5 * 60
MAX_HISTORY = 10000
SAFE_INTEGER = 9007199254740991
HASH = re.compile(r"[0-9a-f]{64}")
SOURCE_IDENTITY = re.compile(r"quickjs:[a-z0-9][a-z0-9._-]{0,63}")
BASE_URL = re.compile(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}/(?:[A-Za-z0-9_-]+/)*extensions/")
ARTIFACT_PATHS = {"package": ("packages", ".js"), "licence": ("licences", ".txt"), "provenance": ("provenance", ".json")}


def _integer(value, minimum=1):
    return type(value) is int and minimum <= value <= SAFE_INTEGER


def artifact_record(data: bytes, base_url: str, kind: str) -> dict:
    """Describe already reviewed artifact bytes; this does not publish or execute them."""
    if not isinstance(base_url, str) or not BASE_URL.fullmatch(base_url) or kind not in ARTIFACT_PATHS:
        raise ValueError("Invalid extension artifact namespace")
    if not isinstance(data, bytes) or not 0 < len(data) <= 1024 * 1024:
        raise ValueError("Invalid extension artifact size")
    directory, suffix = ARTIFACT_PATHS[kind]
    digest = sha256_hex(data)
    return {"url": f"{base_url}{directory}/{digest}{suffix}", "bytes": len(data), "sha256": digest}


def verify_artifact(data: bytes, record: dict, base_url: str, kind: str) -> None:
    """Call after a bounded download, before installing code or trusting notices."""
    if not isinstance(record, dict) or type(record.get("bytes")) is not int or record != artifact_record(data, base_url, kind):
        raise ValueError("Extension artifact size, hash or URL mismatch")


def validate_payload(payload: dict, repository_id: str, base_url: str, now: int) -> None:
    if not _integer(now):
        raise ValueError("Invalid verification clock")
    if not isinstance(base_url, str) or not BASE_URL.fullmatch(base_url):
        raise ValueError("Invalid extension base URL")
    try:
        VALIDATOR.validate(payload)
    except ValidationError:
        raise ValueError("Invalid extension feed schema") from None
    if payload["repository"]["id"] != repository_id:
        raise ValueError("Extension repository identity mismatch")
    if repository_id == "anilife-official" and payload["repository"]["name"] != "Anilife Sources":
        raise ValueError("Official repository name mismatch")
    if not all(_integer(payload[field]) for field in ("sequence", "issuedAt", "expiresAt")):
        raise ValueError("Feed counters must be integer literals")
    issued, expires = payload["issuedAt"], payload["expiresAt"]
    if not 0 < expires - issued <= MAX_LIFETIME or issued > now + CLOCK_SKEW or expires <= now:
        raise ValueError("Expired or invalid feed lifetime")
    previous = payload["previous"]
    if previous is not None and not _integer(previous["sequence"]):
        raise ValueError("Previous sequence must be an integer literal")
    if ((payload["sequence"] == 1 and previous is not None)
            or (payload["sequence"] > 1 and (previous is None or previous["sequence"] != payload["sequence"] - 1))):
        raise ValueError("Invalid previous generation reference")
    identities = set()
    revoked = set(payload["revokedPackageHashes"])
    for package in payload["packages"]:
        if not all(_integer(package[field]) for field in ("versionCode", "hostApi", "minAppVersionCode", "minAndroidApi")):
            raise ValueError("Package counters must be integer literals")
        identity = f'{package["engine"]}:{package["sourceId"]}'
        if identity in identities:
            raise ValueError("Duplicate package identity")
        identities.add(identity)
        if package["package"]["sha256"] in revoked:
            raise ValueError("Revoked package is active")
        kinds, capabilities = set(package["contentKinds"]), set(package["capabilities"])
        required = {"search", "detail"}
        if kinds & {"ANIME", "MOVIE", "TV"}:
            required |= {"episodes", "streams"}
        if kinds & {"MANGA", "COMIC"}:
            required |= {"chapters", "pages"}
        if "NOVEL" in kinds:
            required |= {"chapters", "text"}
        if not required <= capabilities:
            raise ValueError("Content kind lacks required capabilities")
        for kind, (directory, suffix) in ARTIFACT_PATHS.items():
            artifact = package[kind]["artifact"] if kind == "licence" else package[kind]
            if not _integer(artifact["bytes"]):
                raise ValueError("Artifact size must be an integer literal")
            expected = f'{base_url}{directory}/{artifact["sha256"]}{suffix}'
            if artifact["url"] != expected:
                raise ValueError("Noncanonical extension artifact URL")


def _validate_state(state: dict, repository_id: str, base_url: str) -> None:
    """Reject damaged local high-water data rather than silently reset trust."""
    fields = {"repositoryId", "baseUrl", "sequence", "payloadSha256", "issuedAt", "packages", "revokedPackageHashes"}
    if (not isinstance(state, dict) or set(state) != fields or state["repositoryId"] != repository_id
            or state["baseUrl"] != base_url or not _integer(state["sequence"]) or not _integer(state["issuedAt"])
            or not isinstance(state["payloadSha256"], str) or not HASH.fullmatch(state["payloadSha256"])
            or not isinstance(state["packages"], dict) or len(state["packages"]) > MAX_HISTORY
            or not isinstance(state["revokedPackageHashes"], list) or len(state["revokedPackageHashes"]) > 2048):
        raise ValueError("Invalid persisted feed state")
    for identity, version in state["packages"].items():
        if (not isinstance(identity, str) or not SOURCE_IDENTITY.fullmatch(identity)
                or not isinstance(version, dict) or set(version) != {"versionCode", "entrySha256"}
                or not _integer(version["versionCode"]) or not isinstance(version["entrySha256"], str)
                or not HASH.fullmatch(version["entrySha256"])):
            raise ValueError("Invalid persisted package history")
    revoked = state["revokedPackageHashes"]
    if any(not isinstance(value, str) or not HASH.fullmatch(value) for value in revoked) or len(set(revoked)) != len(revoked):
        raise ValueError("Invalid persisted revocation history")


def compatibility_reason(package: dict, *, app_version_code: int, android_api: int,
                         abi: str, host_api: int = 1) -> str | None:
    """Check a validated entry before installation; unsupported entries remain listable."""
    if not all(_integer(value) for value in (app_version_code, android_api, host_api)) or not isinstance(abi, str):
        raise ValueError("Invalid runtime compatibility context")
    if package["hostApi"] != host_api:
        return "host-api"
    if package["minAppVersionCode"] > app_version_code:
        return "app-version"
    if package["minAndroidApi"] > android_api:
        return "android-api"
    if package["abis"] and abi not in package["abis"]:
        return "abi"
    return None


def accept_feed(data: bytes, trusted_keys: Mapping[str, bytes], *, repository_id: str,
                base_url: str, now: int, previous_state: dict | None = None,
                revoked_key_ids: frozenset[str] = frozenset()) -> tuple[VerifiedEnvelope, dict]:
    """Return verified bytes and new state; persist atomically before using a generation.

    Rejections never modify prior state. Trusted key provisioning/revocation is an
    independent app/publisher authority, never an instruction accepted from a feed.
    """
    verified = verify_envelope(data, {key: value for key, value in trusted_keys.items() if key not in revoked_key_ids})
    payload = verified.payload
    validate_payload(payload, repository_id, base_url, now)
    digest = sha256_hex(verified.payload_bytes)
    history = {}
    if previous_state is not None:
        _validate_state(previous_state, repository_id, base_url)
        previous = previous_state
        if payload["sequence"] < previous["sequence"] or payload["issuedAt"] < previous["issuedAt"]:
            raise ValueError("Feed generation rollback")
        if payload["sequence"] == previous["sequence"]:
            if digest != previous["payloadSha256"]:
                raise ValueError("Changed bytes at the same feed sequence")
            return verified, copy.deepcopy(previous)
        if payload["sequence"] == previous["sequence"] + 1 and payload["previous"]["payloadSha256"] != previous["payloadSha256"]:
            raise ValueError("Previous generation hash mismatch")
        if not set(previous["revokedPackageHashes"]) <= set(payload["revokedPackageHashes"]):
            raise ValueError("Revocation history was removed")
        history = copy.deepcopy(previous["packages"])
    for package in payload["packages"]:
        identity = f'{package["engine"]}:{package["sourceId"]}'
        version = {"versionCode": package["versionCode"], "entrySha256": sha256_hex(canonical_bytes(package))}
        previous_version = history.get(identity)
        if previous_version and (version["versionCode"] < previous_version["versionCode"]
                                 or (version["versionCode"] == previous_version["versionCode"] and version != previous_version)):
            raise ValueError("Package version rollback or changed immutable version")
        history[identity] = version
    state = {"repositoryId": repository_id, "baseUrl": base_url, "sequence": payload["sequence"],
             "payloadSha256": digest, "issuedAt": payload["issuedAt"], "packages": history,
             "revokedPackageHashes": sorted(payload["revokedPackageHashes"])}
    _validate_state(state, repository_id, base_url)
    return verified, state
