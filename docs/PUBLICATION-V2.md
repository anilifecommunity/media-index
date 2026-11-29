# Independent v2 publication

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

This workflow is manually dispatched. A verified release ID and public URL must
be recorded with the first production generation; the workflow file alone does
not establish publication.
