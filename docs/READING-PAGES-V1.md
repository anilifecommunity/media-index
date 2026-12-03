# Manga/comic JavaScript pages contract v1

The reviewed `mangapill` script uses the same global JS/fetch/htmlText shape as
the novel adapter. `fetch(url, {headers})` resolves to `{status, body}`; it is not
a DOM, browser or Node environment. `htmlText` strips markup/decodes entities.
The host must not execute HTML and must isolate settings/requests by stable
engine/repository/source identity. No filesystem, app account or credentials are
needed by this source.

| Function | Result |
| --- | --- |
| `getInfo()` | Name/language/base/logo/type/version; source ID comes from the signed package |
| `search(query, page, {category})` | Promise of manga array `{id, sourceId, title, cover, coverHeaders, url, type}` |
| `getDetail(url)` | Promise of `{id, sourceId, title, cover, coverHeaders, url, description, status, genres, authors, chapters, type}` |
| `getChapters(url)` | Promise of chapter array `{id, title, number, url, date}` |
| `getPages(chapterUrl)` | Promise of ordered `{url, index, headers}` page-image references |

Search pages start at one. The previous string category argument remains
accepted. Keyword search uses paged `/search?q=...&page=...`; the existing
home/popular/trending and latest `/chapters` browse endpoints return page one
only, then an empty result. Do not fetch identical browse pages indefinitely.
HTTP failures throw, including 403/429/challenge responses; they are not a
successful empty catalogue. A zero-page chapter throws an actionable error.

Document URLs are HTTPS on `mangapill.com`: `/manga/<positive-id>/<slug>` and
`/chapters/<unit-id>/<slug>`, optionally ending in `/`. Source-relative paths
are normalized to that origin; credentials, alternate hosts/schemes, queries,
fragments and malformed paths are rejected before document requests. Slugs and
unit IDs use the source's ASCII letters/digits/hyphen/underscore paths. A changed
path convention requires a reviewed source update, not a permissive arbitrary
URL fallback.

Decimal chapter numbers and unknown numbers remain distinct; URL/ID is unit
identity. Never turn title matches or chapter ordinals into tracker bindings.
Chapter order remains source-provided, not assumed chronological. Reader/index
normalization must preserve the exact source/unit binding when presenting order.

Page selection prefers `js-page` image tags, independently of attribute order
or quoted-attribute style. It falls back to image-like `data-src` references
when those tags are absent, preserving page order and repeated URLs. Headers
include the source Referer. Protocol-relative/source-relative image references
are normalized, and non-HTTP(S) references are rejected. These are untrusted
remote image references: the central broker must validate destination/redirect
DNS and address policy, time/size limits, cancellation and content type before
fetching/decoding. Per-source regexes do not prove SSRF protection.

No book/page/artwork bytes are embedded or mirrored in packages. Keep required
source/licence attribution for permitted offline exports. Test with
`node --test extensions/tests/mangapill.test.cjs`; synthetic parser fixtures do
not certify live availability, native runtime/reader behavior or devices.
