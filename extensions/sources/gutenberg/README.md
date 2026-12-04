# Project Gutenberg source

GPL-3.0-only JavaScript source adapted from the owner's pinned reading-source
implementation. `provenance.json` records the exact original object and import
changes; `LICENSE` contains the complete code licence. Source ID `gutenberg` is
retained and the adapted version is `1.0.4`.

This package supplies on-demand parsing code, not books, artwork or an assertion
of worldwide public-domain status. Project Gutenberg is the content source,
not this package's publisher. Its logo/cover URLs are remote references only.
Users must comply with the selected book's licence and applicable territory
restrictions. Download/export implementations must retain source attribution,
required notices and licence information with the original resource; the plain
reader text alone is insufficient for redistribution.

See [the host contract](../../../docs/READING-SOURCE-V1.md). Offline tests use
synthetic HTML, no acquired book text or live requests. The source requires the
host's parser-backed `htmlText.paragraphs` helper and is not device-qualified. Host time/response
limits apply; very large books, changed site HTML and unavailable HTML formats
can fail. Chapter indices are source-local positions, not tracker IDs.
