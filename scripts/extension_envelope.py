"""Exact-byte BIP340 envelopes for the separate extension publisher authority.

This verifies the envelope only. Callers must validate feed policy and package metadata
after signature verification, before accepting a generation or executing any code.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Mapping

from coincurve import PrivateKey, PublicKeyXOnly
from release_lib import canonical_bytes

FORMAT = "anilife.extension-feed.v1"
DOMAIN = FORMAT.encode("utf-8") + b"\0"
MAX_PAYLOAD_BYTES = 1024 * 1024
MAX_ENVELOPE_BYTES = 2 * 1024 * 1024
KEY_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
SIGNATURE = re.compile(r"[0-9a-f]{128}")


@dataclass(frozen=True)
class VerifiedEnvelope:
    key_id: str
    payload: dict[str, Any]
    payload_bytes: bytes


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite JSON number")
    return result


def _json_object(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                           parse_float=_finite_float, parse_constant=_finite_float)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError("Invalid UTF-8 JSON object") from None
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def signing_digest(payload: bytes) -> bytes:
    return hashlib.sha256(DOMAIN + payload).digest()


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def sign_envelope(payload: bytes, key_id: str, private_key: PrivateKey) -> bytes:
    """Sign exact UTF-8 payload bytes with a caller-supplied, dedicated key.

    Coincurve supplies fresh auxiliary randomness; no key files or environment variables
    are read here. Reuse a published envelope for an unchanged generation.
    """
    if not isinstance(payload, bytes) or not 0 < len(payload) <= MAX_PAYLOAD_BYTES:
        raise ValueError("Invalid payload size")
    if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
        raise ValueError("Invalid signing key ID")
    _json_object(payload)
    return canonical_bytes({
        "format": FORMAT,
        "keyId": key_id,
        "payload": _base64url(payload),
        "signature": private_key.sign_schnorr(signing_digest(payload)).hex(),
    })


def verify_envelope(data: bytes, trusted_keys: Mapping[str, bytes]) -> VerifiedEnvelope:
    """Authenticate exact decoded bytes before interpreting their JSON content."""
    if not isinstance(data, bytes) or not 0 < len(data) <= MAX_ENVELOPE_BYTES:
        raise ValueError("Invalid envelope size")
    envelope = _json_object(data)
    if set(envelope) != {"format", "keyId", "payload", "signature"} or envelope["format"] != FORMAT:
        raise ValueError("Unsupported envelope format")
    key_id = envelope["keyId"]
    if not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id):
        raise ValueError("Invalid signing key ID")
    public_key = trusted_keys.get(key_id)
    if public_key is None:
        raise ValueError("Unknown signing key")
    if not isinstance(public_key, bytes) or len(public_key) != 32:
        raise ValueError("Invalid trusted public key")
    encoded, signature = envelope["payload"], envelope["signature"]
    if not isinstance(encoded, str) or len(encoded) > (MAX_PAYLOAD_BYTES * 4 + 2) // 3 or not BASE64URL.fullmatch(encoded):
        raise ValueError("Invalid base64url payload")
    if not isinstance(signature, str) or not SIGNATURE.fullmatch(signature):
        raise ValueError("Invalid signature encoding")
    try:
        payload = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
    except ValueError:
        raise ValueError("Invalid base64url payload") from None
    if not 0 < len(payload) <= MAX_PAYLOAD_BYTES or _base64url(payload) != encoded:
        raise ValueError("Non-canonical base64url payload")
    try:
        valid = PublicKeyXOnly(public_key).verify(bytes.fromhex(signature), signing_digest(payload))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Invalid envelope signature")
    return VerifiedEnvelope(key_id, _json_object(payload), payload)
