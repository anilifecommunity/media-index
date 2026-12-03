"""CLI for the independent extension authority; never evaluates provider JavaScript."""

import argparse
import json
import os
from pathlib import Path
import sys
import time

from coincurve import PrivateKey, PublicKeyXOnly

from extension_envelope import KEY_ID, _json_object
from extension_publication import _read, publish, source_artifacts, verify_site

REPO = Path(__file__).resolve().parent.parent


def trusted_keys(path: Path) -> tuple[dict[str, bytes], str | None, frozenset[str]]:
    record = _json_object(_read(path, 16384))
    if set(record) != {"activeKeyId", "keys", "revokedKeyIds"} or not isinstance(record["keys"], dict) or len(record["keys"]) > 64:
        raise ValueError("Invalid extension public-key configuration")
    keys = {}
    for name, value in record["keys"].items():
        if (not isinstance(name, str) or not KEY_ID.fullmatch(name) or not isinstance(value, str)
                or len(value) != 64 or any(char not in "0123456789abcdef" for char in value)):
            raise ValueError("Invalid extension public-key encoding")
        public_key = bytes.fromhex(value)
        PublicKeyXOnly(public_key)
        keys[name] = public_key
    revoked = record["revokedKeyIds"]
    if not isinstance(revoked, list) or any(not isinstance(name, str) or name not in keys for name in revoked) or len(set(revoked)) != len(revoked):
        raise ValueError("Invalid extension revoked-key list")
    active = record["activeKeyId"]
    if active is not None and (not isinstance(active, str) or active not in keys or active in revoked):
        raise ValueError("Invalid active extension signing key")
    return keys, active, frozenset(revoked)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("inspect", "publish", "verify"))
    parser.add_argument("--root", type=Path, help="Separate serving extensions directory")
    parser.add_argument("--repo", type=Path, default=REPO)
    parser.add_argument("--keys", type=Path, default=REPO / "extensions/trusted-keys.json")
    parser.add_argument("--allow-expired-serving", action="store_true", help="Verify retained server bytes only; never permits client installation")
    args = parser.parse_args(argv)
    if args.allow_expired_serving and args.command != "verify":
        parser.error("--allow-expired-serving is only valid for server verification")
    if args.command != "inspect" and args.root is None:
        parser.error("--root is required for publish/verify")
    try:
        catalog, packages, _ = source_artifacts(args.repo)
        now = int(time.time())
        if args.command == "inspect":
            from extension_feed import validate_payload
            validate_payload({"contract": "anilife.extension-feed.v1", "repository": catalog["repository"],
                              "sequence": 1, "issuedAt": now, "expiresAt": now + 86400, "previous": None,
                              "packages": packages, "revokedPackageHashes": catalog["revokedPackageHashes"]},
                             catalog["repository"]["id"], catalog["baseUrl"], now)
            result = {"repositoryId": catalog["repository"]["id"], "packages": packages}
        else:
            keys, active, revoked = trusted_keys(args.keys)
            if args.command == "publish":
                encoded = os.environ.pop("EXTENSION_SIGNING_KEY_HEX", "")
                if active is None or len(encoded) != 64 or any(char not in "0123456789abcdef" for char in encoded):
                    raise ValueError("Dedicated extension signing authority is not configured")
                private_key = PrivateKey(bytes.fromhex(encoded))
                del encoded
                result = publish(args.root, args.repo, private_key, active, keys, now=now, revoked_key_ids=revoked)
            else:
                payload, state = verify_site(args.root, keys, repository_id=catalog["repository"]["id"],
                                             base_url=catalog["baseUrl"], now=now, allow_expired=args.allow_expired_serving)
                result = {"sequence": state["sequence"], "payloadSha256": state["payloadSha256"],
                          "packages": len(payload["packages"]), "expired": payload["expiresAt"] <= now}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as error:
        # Never include a failed key, provider body or credential-bearing environment in logs.
        print(f"Extension operation failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
