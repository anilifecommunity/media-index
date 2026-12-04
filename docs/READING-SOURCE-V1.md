# Reading-source JavaScript host contract v1

The reviewed `gutenberg` source is a global script for the Anilife JS adapter,
not an ES module, Dart package or Node program. The host provides these globals:

| Global | Required behavior |
| --- | --- |
| `fetch(url, options)` | Promise of `{status: number, body: string}`. Preserve request headers, enforce response/time/request budgets and cancellation, and apply the runtime's network policy to every redirect. No app accounts or arbitrary local files. |
| `htmlText(html)` | Extract plain Unicode text with a real HTML parser, discard script/style nodes and decode entities once. Collapse whitespace. The output is text and must never be reinserted as HTML or code. |
| `htmlText.paragraphs(html)` | The same bounded parser, preserving line breaks for `br` and paragraph/block boundaries. Used by Gutenberg 1.0.4. Host API 1 is prerelease and requires app version code 7; no eligible released client depends on the former regex helper. |
| `__settings` | Device-local per-source settings keyed by stable source ID. The runtime must additionally isolate them by engine/repository/source identity. |

The script needs no Node API, filesystem, reflection, timers or credentials.
Only `https://www.gutenberg.org` is requested by this source. Network access and
HTML-to-text are host responsibilities; the offline fixture stubs test the
source parser and do not certify a production broker or HTML sanitizer.

| Function | Result |
| --- | --- |
| `getInfo()` | `{name, lang, baseUrl, logo, type: "novel", version}` |
| `getSettings()` | Multi-select `languages`, default English, explicit supported language options |
| `search(query, page, {category})` | Promise of book array; category empty/popular/trending sorts by downloads, latest by release date |
| `getDetail(bookIdOrUrl)` | Promise of `{id, sourceId, title, cover, url, author, status, description, genres, type, chapters}` |
| `getChapters(bookIdOrUrl)` | Promise of chapter array |
| `getChapterContent(chapterUrl)` | Promise of `{title, text, nextUrl}`; text is plain text, empty next URL ends the book |

Book URLs are canonical HTTPS `/ebooks/<positive-id>` on the source origin.
Chapter URLs are `/cache/epub/<id>/pg<id>-images.html#<zero-based-index>` on the
same origin; an absent fragment means index zero. Other hosts, credentials,
query strings, schemes, malformed/negative/out-of-range indices are rejected.
Returned chapters have `{id, title, number, url, date}`. Numbers are one-based;
IDs and URLs remain source-scoped. Never infer an AniList/tracker identity from
a title, chapter number or Gutenberg ID.

Search pages start at one. At most 25 rows are returned across all selected
languages, deduplicated by book ID. A page can have fewer than 25 rows without
being the last page: continue until an empty result. Each selected language
advances by its actual fixed allocation per page, including rows shared with
another language, so no skipped rows or accumulated state are needed. Language
settings are filtered/deduplicated against the published options; invalid or
empty settings fall back to English. HTTP search/detail/content failures throw;
they are errors, not evidence that a catalogue has ended. Missing HTML during
detail discovery preserves the original single-chapter fallback; opening it
still surfaces the actual HTTP error.

Chapter discovery prefers five or more chapter containers, including nested
divs, then the most frequent h1/h2/h3 level. Fewer than five slices produces a
single Full text chapter. This is the predecessor algorithm, not semantic
chapter recognition; website changes can alter boundaries. The client must
retain an exact source/unit binding and handle changed units without silently
rewriting progress.

Keep the original response and required source/licence attribution for offline
exports. Removing boilerplate from a plain reading view does not grant content
redistribution rights. No book or cover bytes are included here.

Run `node --test extensions/tests/gutenberg.test.cjs`. These offline tests cover
the source contract only; A06 runtime, A08 reader integration, signed package
publication, live availability and tester qualification remain separate gates.
