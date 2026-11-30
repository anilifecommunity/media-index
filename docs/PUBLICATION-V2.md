# Independent v2 publication

Bulk v2 publication to `main` is currently disabled while isolated static hosting
is prepared. The verified snapshot remains available from the pinned raw-GitHub
URLs below. Keeping bulk v2 files out of the legacy CDN package protects existing
Android clients from jsDelivr's package-size limit.

`Publish v2 release` builds the existing committed source snapshot through the
v2 producer and verifier. It runs only from `main` while the repository's existing
source-rights approval is enabled. It shares the collector's concurrency group,
fetches no additional provider data and writes only `v2/`.

The producer checks deep input health, freshness, source permission, record bounds,
identities, units and all content hashes before promoting the pointer. The root v1
pointer and legacy paths continue through their existing publisher.

Use the workflow's empty rollback input to build. To recover, pass a retained
`rel-` identifier; the same verifier checks the generation before restoring its
pointer. Rollback preserves identity history and does not require fresh collection.
No retained v2 generation is pruned by this workflow.

The static contract is `v2/manifest.json`, with content-addressed generations below
`v2/releases/`. The workflow purges only the mutable v2 pointer from jsDelivr after
the Git push. Consumers must still verify its descriptor and each fetched payload.
See [the contract](CONTRACT-V2.md) for bounds and failure recovery.

The initial projection covers the approved anime source fields. Movie, TV, manga,
comic and novel schema support does not imply indexed records: the manifest reports
each kind's actual coverage. New collection, artwork mirroring, people, trailers
and additional fields remain subject to [source policy](SOURCE-POLICY.md).

This workflow is manually dispatched.

## First production generation

On 30 November 2026, [publication run 46504293790](https://github.com/anilifecommunity/media-index/actions/runs/46504293790)
built and independently verified `rel-ecd6168ae3654fce`: 21,014 anime details and
28,642 content files, using the source snapshot dated `2026-11-28T14:19:38.633952Z`.
Its publication commit is `2a4d1f138b7750598eb5128fe9bdc70a63f4f3e8`.

- [Pinned snapshot pointer](https://raw.githubusercontent.com/anilifecommunity/media-index/2a4d1f138b7750598eb5128fe9bdc70a63f4f3e8/v2/manifest.json)
- [Immutable generation manifest](https://raw.githubusercontent.com/anilifecommunity/media-index/2a4d1f138b7750598eb5128fe9bdc70a63f4f3e8/v2/releases/rel-ecd6168ae3654fce/manifest.json)

The generation manifest is 76,457 bytes, with SHA256
`61aa24bc5b4d6489c899e898b9378ae63b8181dbca255991c596ab079d56efac`.
Its 256 inventory buckets are at most 17,537 bytes each. Clients can fetch the
pointer, manifest and required shards without downloading the entire catalogue.
Always enforce the contract's individual record bounds before parsing.

Coverage is `ANIME: partial`; `MOVIE`, `TV`, `MANGA`, `COMIC` and `NOVEL` are
`unresolved`. A schema for a kind is not a catalogue or an APK offline bundle.
New clients must preserve known-good local data when coverage is missing or a
new snapshot fails validation. The root v1 manifest and legacy `/data` paths
remain independent. Source timestamps describe the acquired data; a publisher
run does not refresh them.
