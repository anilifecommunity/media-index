# Extension signature envelope v1

This contract authenticates extension-feed payload bytes. The separate
[feed policy](EXTENSION-FEED-V1.md) defines the package manifest. Authentication
alone does not authorize installation. Repository identity, sequence,
expiry, rollback/revocation, runtime/API/ABI compatibility, package paths/sizes/hashes
and source rights must be validated after authentication by their owning feed policy.
There is no production extension feed or signing authority in this commit.

The envelope is a UTF-8 JSON object with exactly four fields:

| Field | Encoding |
| --- | --- |
| `format` | Literal `anilife.extension-feed.v1` |
| `keyId` | 1-64 ASCII letters, digits, `.`, `_` or `-`; selects an independently trusted public key |
| `payload` | Unpadded, canonical base64url of the exact UTF-8 JSON payload bytes |
| `signature` | 128 lowercase hexadecimal characters, encoding the 64-byte BIP340 signature |

The signature message is exactly:

```text
SHA256(UTF8("anilife.extension-feed.v1") || 0x00 || payload_bytes)
```

Use a dedicated extension-publisher secp256k1 key, separate from APK signing,
signed updates and announcements. Verification takes an independently trusted
map of key IDs to 32-byte x-only public keys. An envelope cannot introduce or
approve a replacement key. Unknown keys and changed signatures are rejected.

Bound the outer document to 2 MiB and the decoded payload to 1 MiB. Reject unknown
outer fields/formats, duplicate JSON keys, noncanonical/padded base64url and malformed
signature encodings. Authenticate the exact decoded bytes before interpreting their
JSON. Do not reserialize parsed JSON to reconstruct the signature message. Payloads
must be UTF-8 JSON objects without duplicate keys or non-finite numbers.

`scripts/extension_envelope.py` uses the existing publisher tooling's pinned
coincurve 21.0.0 BIP340 primitive. It does not load keys, read signing environment
variables, contact services or execute provider code. The signer retains the
library's fresh auxiliary randomness. Canonical payload bytes and the signing
preimage are reproducible; signatures need not be byte-identical when signing again.
Reuse the immutable published envelope for an unchanged generation. See the
[coincurve API](https://ofek.dev/coincurve/api/#coincurve.PrivateKey.sign_schnorr)
and [BIP340 signing specification](https://github.com/bitcoin/bips/blob/master/bip-0340.mediawiki#default-signing).

The schema is `extensions/schema/envelope-v1.schema.json`. Shared public wire
vectors are in `extensions/fixtures/envelope-v1.json`; they contain public test
verification keys and signatures, never a retained private signing key. These keys
must not become production trust anchors, and these payloads are not installable
source feeds. Android A06 must verify the same exact-byte vectors with its existing
BIP340 verifier before activating the official feed.

Use Python 3.12, as hosted CI does, and install `scripts/requirements-dev.txt`.
Run `python scripts/test_extension_envelope.py -v`. Provider parser tests must remain isolated from
the eventual protected signing job and its credentials. The metadata v1/v2
namespaces and publication authorities are unchanged.
