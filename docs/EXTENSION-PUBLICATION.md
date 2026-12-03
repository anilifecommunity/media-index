# Official source publication

Provider code is published separately from metadata and Android app updates.
The official feed URL is reserved at
`https://anilifecommunity.github.io/media-index/extensions/manifest.json`.
The publisher and workflow are implemented here; an empty
`extensions/trusted-keys.json` means the authority is **not provisioned**, and
the workflow stays disabled until `EXTENSION_PUBLICATION_ENABLED=true` is set.
Do not treat a reserved URL, unsigned source or synthetic fixture as a live feed.

`extensions/sources/catalog.json` lists the current reviewed package metadata;
it does not represent all planned source coverage. The first publication
contained the owned Gutenberg novel source. New entries need their own parser,
rights, provenance and publication checks. Gutenberg version code 3 preserves
its stable source ID; app code 7 is a minimum beyond
the existing app code 6, not a final assignment for the Android 2.0 candidate.
Host API and actual runtime compatibility must also pass before installation.

`python scripts/publish_extensions.py inspect` reads and hashes source files
without evaluating JavaScript. It checks catalog metadata against the feed
schema and source/provenance fingerprints. Generated immutable artifacts are:

| Artifact | Contents |
| --- | --- |
| `packages/<sha256>.js` | Exact reviewed UTF-8 source, also its corresponding source |
| `licences/<sha256>.txt` | Complete original code licence |
| `provenance/<sha256>.json` | Original/adapted hashes, revision, changes, full README and host-contract instructions |
| `snapshots/<16-digit-sequence>-<payload-sha256>.json` | Exact signed envelope for history/audit |

Source content/artwork is never fetched or included by this publisher. Its
catalog/provenance claims still require human rights and credential review;
hashing code does not prove it is safe, licensed or free of private values.

The output root is a dedicated directory containing `.extension-namespace`.
Initialization refuses a nonempty unrelated directory. Filesystem links,
reparse points, special files and unexpected paths are rejected. An exclusive
lock serializes writers. Immutable bytes are installed with an exclusive hard
link from a flushed temporary file; changed bytes at an existing path fail.
Only the final serving `manifest.json` is replaced atomically. A failed swap
keeps the previous pointer. An already signed identical pending snapshot is
reused on retry, preserving both immutability and BIP340's fresh signing randomness.

Publisher high-water state is reconstructed from signed previous links back to
sequence one, including removed packages and cumulative revocations. There is
no unsigned state file to reset those protections. Unlinked snapshots from failed
attempts do not change the published chain. The namespace is capped at 64 MiB,
20,000 files and 4,096 linked snapshots; overflow stops publication without
deleting immutable data or advancing the pointer. Archive/review retention before
those limits are reached; never silently trim identity/revocation history.

The `Publish official extension sources` workflow runs only on main while the
enable variable is true. Its preflight runs offline JS/crypto/publisher tests
without publisher secrets. The signing job checks out the same source revision,
reads/hashes approved data and uses only the dedicated `extensions-publish`
environment's `EXTENSION_SIGNING_KEY_HEX`. It never evaluates provider JS.
Keep that environment restricted to main. Its public key must match the active
key in `extensions/trusted-keys.json`; no APK/update key fallback exists.

Provisioning requires a separate random secp256k1 key, a protected environment
secret and an independently reviewed public-key commit. Keep private backup
material local/encrypted and excluded from Git. Never pass a private key in CLI
arguments, logs or source files. The CLI takes its key from the dedicated
environment variable only for `publish`, removes that variable from its process
environment and logs only public result hashes/counts or a generic failure class.

Both metadata and extension workflows serialize using the `refresh` concurrency
group, retain the shared `metadata-v2` branch and deploy a complete Pages artifact
containing **both** `v2/` and `extensions/`. They verify the signed source tree
and metadata before export; neither publication should erase the other namespace.
The legacy main/v1 dataset and stable Android update/download index are untouched.

Default verification enforces current expiry:

```sh
python scripts/publish_extensions.py verify --root build/serving/extensions
```

Metadata-only publication can use `--allow-expired-serving` to retain/audit an
expired signed source tree without blocking unrelated metadata refresh. It
does not re-sign it, allow future issuance or grant any client expiry exception.
The independent source job refreshes its fourteen-day feed weekly. If it fails,
alert/repair it; clients keep verified installed packages according to trust and
revocation policy, and reject expired feed updates.

On source failure/takedown, remove its catalog entry or publish a corrected higher
version. Preserve immutable source/licence snapshots and saved user media. To
disable dangerous bytes, add their package hash to cumulative revocations and
publish a new sequence; do not erase the old file and substitute different bytes.
Rollback uses a new signed generation with supported package versions and retained
history, not an older sequence or silently moved URL.

On key compromise, stop/disable the source workflow, independently revoke the key
in the app/trust configuration, retain its public key only for historical audit,
provision a distinct replacement and publish at a higher sequence. A feed cannot
authorize its own replacement trust anchor. Consumers use the non-revoked key
set, while server history validation retains known old keys for provenance.

Run all three `test_extension_*.py` suites plus
`node --test extensions/tests/*.test.cjs` before publication. Hosted checks and
live URL/signature/package/licence/source retention verification are required
delivery evidence. This workflow does not certify Android runtime/reader
integration, live provider availability or physical tester results.
