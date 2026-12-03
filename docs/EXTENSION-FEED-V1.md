# Official JavaScript package feed v1

This is the semantic payload inside [the exact-byte signed envelope](EXTENSION-ENVELOPE-V1.md).
It is separate from metadata manifests, APK signers and signed app updates.
`extensions/schema/feed-v1.schema.json` defines the wire shape;
`scripts/extension_feed.py` implements additional policy. Schema validation alone
does not authenticate a feed or apply time/history/URL checks.

The official identity is `anilife-official`, displayed as **Anilife Sources**.
Its version-one packages are reviewed single-file JavaScript for `quickjs`,
`javascript`; the initial adapter supports `hostApi: 1`. Native APK/CS3 extensions and other ecosystems
retain their own manifests, publisher identities and trust checks; they are not
made official by re-signing metadata. The other planned Android engines remain
separate implementation requirements. Package publisher identity is the signed
repository ID and the authenticated envelope key ID; it is inherited by every
entry rather than repeated as an unchecked per-package signer claim.

| Payload field | Meaning |
| --- | --- |
| `contract` | `anilife.extension-feed.v1` |
| `repository` | Stable `{id, name}`; trust/history is bound to the expected ID and delivery base |
| `sequence` | Increasing positive integer, at most JavaScript's exact integer maximum |
| `issuedAt`, `expiresAt` | UTC Unix seconds; lifetime greater than zero and at most 31 days, issuance at most five minutes ahead of verification, expiry strictly after now |
| `previous` | Null for sequence one; otherwise `{sequence, payloadSha256}` of the immediately preceding published generation's exact decoded payload bytes |
| `packages` | At most 1,000 unique engine/source IDs in this repository |
| `revokedPackageHashes` | At most 2,048 unique SHA256 values of executable package bytes; cumulative across accepted generations |

Counters and byte sizes must be integer JSON literals, not Booleans, fractions
or floating-point encodings. Unknown fields are rejected. The envelope's one MiB
decoded payload cap applies before parsing.

A package identifies `engine`, `sourceId`, human `name`/`version`, increasing
`versionCode`, `language`, `hostApi`, `minAppVersionCode`, `minAndroidApi`, `abis`,
`capabilities`, `contentKinds`, `humanLanguages` and `visibility`. Empty `abis`
means no package-specific ABI restriction; the native runtime still needs the
installed app's ABI. API minimum is at least 22. The installer must compare these
requirements to the actual app/API/ABI/host before loading. `compatibility_reason`
returns `host-api`, `app-version`, `android-api`, `abi` or null for a validated
entry. Unsupported packages stay listable with their reason; they do not poison
an otherwise valid feed or become executable just because its signature passed.

Kinds reuse `ANIME`, `MOVIE`, `TV`, `MANGA`, `COMIC`, `NOVEL` from metadata identity.
All require search/detail; video also needs episodes/streams, manga/comic needs
chapters/pages, novel needs chapters/text. Visibility is `general`, `adult` or
`unknown-conservative`, not a guarantee about every upstream item. Apply per-item
age policy too; unknown classification stays conservative.

`package`, `licence.artifact` and `provenance` contain `{url, bytes, sha256}`.
The licence identifies its SPDX licence; `sourceRevision` is the reviewed Git
revision. Plain JavaScript is its corresponding source, not an opaque compiled
binary. Publish required notices, instructions, licence and provenance alongside
it. A licence identifier does not prove rights to third-party code/books/artwork.

Artifacts are 1 byte through one MiB. URLs must exactly equal the trusted HTTPS
base ending in `/extensions/` followed by:

| Artifact | Content-addressed path |
| --- | --- |
| JavaScript | `packages/<lowercase-sha256>.js` |
| Full licence | `licences/<lowercase-sha256>.txt` |
| Provenance JSON | `provenance/<lowercase-sha256>.json` |

Alternate origins, credentials, queries, fragments, encoded/path traversal and
mutable version URLs are rejected. The pure verifier makes no requests. The
downloader must enforce network policy on the trusted base and every redirect,
size/time/cancellation limits, and exact bytes/hash before installation. A
redirect cannot substitute an arbitrary code origin. Never execute unreviewed
code in a job/process with access to publisher keys.

Acceptance and retained state:

1. Verify the envelope using independently supplied public keys after excluding
   revoked key IDs. A feed cannot add trusted keys or revoke its own verifier.
2. Validate schema, integer encodings, expected identity, clock/lifetime, previous
   reference, artifact URLs, capabilities and active package revocations.
3. Compare high-water state bound to repository/base. Reject lower sequence or
   issue time. The same sequence must have the exact same decoded payload hash,
   even with a fresh valid signature for those bytes.
4. A consecutive update must link to the prior payload hash. Sleeping clients can
   accept a later signed sequence using retained high-water marks; this does not
   prove the unseen intermediate chain. Retain signed snapshots for audit/recovery.
5. Keep every seen engine/source version code and canonical entry hash, including
   removed sources. Reject lower versions or changed metadata/bytes at the same
   version. Revocations cannot be removed. Restored sources need their immutable
   entry or a higher version. State is capped at 10,000 historical identities;
   overflow fails without trimming history.
6. Atomically persist returned state before using the generation. Keep prior
   verified installations/state on network/validation/storage failure. A newly
   verified package revocation disables affected bytes; cached code cannot bypass
   it. Ordinary failure cannot erase media data.

First use has no earlier high-water evidence. Clearing trust/history loses that
protection and cannot be an automatic error recovery. Damaged local state fails
instead of silently resetting. Clock failures need a truthful error and existing
verified/offline behavior, not disabled expiry checks.

Rotate keys through independently pinned/provisioned public keys and increasing
sequence, retaining version/revocation history. Unknown or revoked signers fail.
On compromise, stop publication, independently revoke through the app/trust path,
replace affected packages and resume with the replacement authority. Never reuse
APK/update keys or trust a replacement key announced by the compromised feed.

`extensions/fixtures/feed-policy-v1.json` includes public test-only keys and 17
signed good/bad/update/replay/rollback/expiry/key-change vectors, fixed clocks,
prior states and expected accepted states. Synthetic sources are not installable
production packages. Run `python scripts/test_extension_feed.py -v`.
Protected publisher provisioning, atomic serving and Android installation remain
required work; this contract does not claim they are deployed.
