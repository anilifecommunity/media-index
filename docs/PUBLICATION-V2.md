# Independent v2 publication

V2 publication uses an isolated `metadata-v2` serving branch and GitHub Pages.
Bulk v2 files never enter `main`: that branch remains the legacy CDN package for
existing Android clients. The pinned raw-GitHub snapshot below remains available
independently of the Pages deployment.

`Publish v2 release` builds the existing committed source snapshot through the
v2 producer and verifier. It runs from trusted `main` after a successful main-branch
`Refresh metadata` run, or by manual dispatch, while the repository's existing
source-rights approval is enabled. It shares the collector's concurrency group,
fetches no additional provider data and writes only the serving branch's `v2/`.

The producer checks deep input health, freshness, source permission, record bounds,
identities, units and all content hashes before promoting the pointer. The root v1
pointer and legacy paths continue through their existing publisher.

Use the workflow's empty rollback input to build. To recover, pass a retained
`rel-` identifier; the same verifier checks the generation before restoring its
pointer. Rollback preserves identity history and does not require fresh collection.
The serving site retains the current and previous verified generations. Before
pruning an older generation it compares all assigned identity history with the
proposed retained history; losing any binding or unresolved identity fails closed.
Corrupt generations cannot be hidden by retention. The site has a 750 MiB byte
budget, including its landing page and status; exceeding it stops publication.

The static contract is `v2/manifest.json`, with content-addressed generations below
`v2/releases/`. The publisher archives only the verified public `v2/` tree and a
static landing page into the Pages artifact; Git credentials and source files
are not deployed. Consumers must verify the pointer descriptor and each payload.
See [the contract](CONTRACT-V2.md) for bounds and failure recovery.

Every serving generation has an immutable `metadata-v2-rel-<id>` tag. An existing
tag must match both the generation tree and its pointer; it is never retargeted.
Clients finishing a pinned generation that has left the two-generation site can
retry the same relative path below
`https://raw.githubusercontent.com/anilifecommunity/media-index/metadata-v2-rel-<id>/v2/`,
and verify the same bytes/hashes. Never replace the pinned release ID with the
latest one midway through a read. The first pre-isolation generation also has
the fixed-commit fallback below.

`v2/publication.json` is a separate versioned status record. It distinguishes
the check time, original input time and served generation time, including no-op
checks and rollback. A recent check must not relabel old data as newly acquired.
The wire metadata manifest and its relative paths remain unchanged.

The initial projection covers the approved anime source fields. Movie, TV, manga,
comic and novel schema support does not imply indexed records: the manifest reports
each kind's actual coverage. New collection, artwork mirroring, people, trailers
and additional fields remain subject to [source policy](SOURCE-POLICY.md).

## Operator setup and recovery

Configure this repository's GitHub Pages build type as `workflow` before enabling
`Publish v2 release`. The publish job has repository-write access only for the
serving branch/tag; the separate deploy job has `pages: write` and `id-token: write`
through the `github-pages` environment. The main-branch repository/event guards
also apply to automatic workflow completion events.

Enable the workflow only after CI and source-policy checks pass. Dispatch it with
an empty rollback input for a normal build. Inspect both producer and deploy jobs,
then fetch the actual Pages pointer/status, generation manifest, inventory and
sample records and verify lengths/hashes. Recheck actual legacy CDN files. Do not
announce a live Pages origin before its deployment succeeds.

For rollback, dispatch with a retained verified `rel-` ID. The pointer changes only
after verification; identity assignments remain retained and the public status
continues to show the original generation time. A failed Pages deployment leaves
the last complete live site available; rerun after fixing the failure. The serving
Git branch alone is not proof of deployment. Do not restore bulk files to `main`,
force-push serving history, move an immutable tag or disable legacy clients.

## First production generation

## Current isolated delivery

[Run 46934528404](https://github.com/anilifecommunity/media-index/actions/runs/46934528404)
completed the full producer/verifier and Pages deployment on 2 December 2026.
It serves `rel-90dcb171e0249df1`: 21,019 anime details and 28,650 content files.
The input and served-generation time is `2026-12-01T23:57:40.882152Z`; the publication
check time is separate. The site retains this generation and the first generation
below, totalling 304,079,380 uncompressed public-site bytes.

- [Current snapshot pointer](https://anilifecommunity.github.io/media-index/v2/manifest.json)
- [Publication status](https://anilifecommunity.github.io/media-index/v2/publication.json)
- [Immutable generation manifest](https://anilifecommunity.github.io/media-index/v2/releases/rel-90dcb171e0249df1/manifest.json)
- [Permanent generation-tag pointer](https://raw.githubusercontent.com/anilifecommunity/media-index/metadata-v2-rel-90dcb171e0249df1/v2/manifest.json)

The manifest is 76,457 bytes with SHA256
`7459c438224cf0a7b83090727b6ecccb8454644c0018597f289899d8a53b70d9`.
Its 256 inventory buckets are at most 17,537 bytes each. The serving commit is
`43e961ad01f98b23edec8ea939e4e921a756347b`.

Live pointer/status/manifest/bootstrap/bucket/sample records matched that exact
serving commit, and the immutable-tag fallback matched its descriptors. Five
actual legacy CDN files still matched their expected bytes after deployment.
This is sampled HTTP delivery evidence combined with full production generation
verification, not a claim to have fetched every payload over HTTP.

Coverage remains `ANIME: partial` and all other kinds `unresolved`. This deployment
does not create expanded-kind catalogues, APK offline assets or Android consumer
integration, and it does not expand the approved collection scope.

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
