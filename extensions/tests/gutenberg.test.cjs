// Offline parser fixtures, not a production JS sandbox or HTML-to-text broker.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { createHash } = require('node:crypto');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');
const htmlText = require('./html-text.cjs');

const sourceRoot = path.join(__dirname, '../sources/gutenberg');
const source = readFileSync(path.join(sourceRoot, 'source.js'), 'utf8');
const site = 'https://www.gutenberg.org';
const bookUrl = `${site}/ebooks/42`;
const htmlUrl = `${site}/cache/epub/42/pg42-images.html`;
const plain = (value) => JSON.parse(JSON.stringify(value));

function host(respond, languages = ['en']) {
  const calls = [];
  const context = vm.createContext({
    __settings: { gutenberg: { languages } }, htmlText,
    fetch: async (url, options) => {
      assert.equal(options.headers.Referer, `${site}/`);
      calls.push(url);
      return respond(url);
    },
    console: { log: () => assert.fail('Source must not log reading history or searches') },
  }, { codeGeneration: { strings: false, wasm: false } });
  vm.runInContext(source, context, { timeout: 1000 });
  return { api: context, calls };
}

function searchRow(id) {
  return `<li class="booklink"><a href="/ebooks/${id}"><span class="title">日本語 &amp; Book ${id}</span>` +
    '<span class="subtitle">Author</span></a></li>';
}

function chapters(divs = true, count = 5) {
  const content = Array.from({ length: count }, (_, i) =>
    (divs ? '<div class="chapter">' : '') + `<h2>Chapter ${i + 1}<br>Title</h2>` +
    `<div><p>Paragraph ${i + 1} &amp; &#x65e5;.</p><p>Line one<br>Line two</p></div>` +
    '<script>secretScript()</script><style>privateStyle{}</style>' + (divs ? '</div>' : '')).join('');
  return '<html><head><title>Ignore</title></head><body>' +
    '<section id="pg-header"><h1>Boilerplate</h1></section><h1>Contents</h1>' +
    content + '<section id="pg-footer"><h2>Licence</h2>Licence text</section></body></html>';
}

test('identity/settings and imported source/licence fingerprints remain explicit', () => {
  const { api } = host(() => assert.fail('Unexpected fetch'));
  assert.deepEqual(plain(api.getInfo()), {
    name: 'Project Gutenberg', lang: 'en', baseUrl: site,
    logo: `${site}/gutenberg/pg-logo-129x80.png`, type: 'novel', version: '1.0.4',
  });
  assert.deepEqual(plain(api.getSettings()[0].default), ['en']);
  const provenance = JSON.parse(readFileSync(path.join(sourceRoot, 'provenance.json'), 'utf8'));
  const digest = (file) => createHash('sha256').update(readFileSync(path.join(sourceRoot, file))).digest('hex');
  assert.equal(digest('source.js'), provenance.adaptedSha256);
  assert.equal(digest('LICENSE'), provenance.licenceSha256);
  assert.equal(provenance.originalSha256, '6303dc06f8c8e2a24ab5f2d302f1c347b6b99ee9d545c54833c0cf290547b18f');
});

test('multilingual pagination advances consumed rows with no gaps and no raw search logs', async () => {
  const { api, calls } = host((url) => {
    const parsed = new URL(url);
    assert.equal(parsed.searchParams.get('query'), 'a & 日本語');
    assert.equal(parsed.searchParams.get('sort_order'), 'release_date');
    const start = Number(parsed.searchParams.get('start_index'));
    const base = parsed.searchParams.get('lang') === 'en' ? 0 : 100;
    return { status: 200, body: Array.from({ length: 25 }, (_, i) => searchRow(base + start + i)).join('') };
  }, ['fr', 'en', 'en', 'invalid', '../bad']);
  const first = await api.search('a & 日本語', 1, { category: 'latest' });
  const second = await api.search('a & 日本語', 2, { category: 'latest' });
  assert.equal(first.length, 24);
  assert.equal(second.length, 24);
  assert.deepEqual(Array.from(first, (row) => row.id), [
    ...Array.from({ length: 12 }, (_, i) => String(i + 1)),
    ...Array.from({ length: 12 }, (_, i) => String(i + 101)),
  ]);
  assert.deepEqual(Array.from(second, (row) => row.id), [
    ...Array.from({ length: 12 }, (_, i) => String(i + 13)),
    ...Array.from({ length: 12 }, (_, i) => String(i + 113)),
  ]);
  assert.equal(first[0].title, '日本語 & Book 1');
  assert.deepEqual(calls.map((url) => new URL(url).searchParams.get('start_index')), ['1', '1', '13', '13']);
});

test('all selected languages are visited within the fixed request/result bounds', async () => {
  const { api, calls } = host(() => ({ status: 200, body: searchRow(42).repeat(30) }));
  api.__settings.gutenberg.languages = Array.from(api.getSettings()[0].options, (entry) => entry.value);
  const result = await api.search('', 2);
  assert.equal(calls.length, 14);
  assert.ok(calls.every((url) => new URL(url).searchParams.get('start_index') === '2'));
  assert.equal(result.length, 1);
  assert.equal(result[0].sourceId, 'gutenberg');
  assert.equal(result[0].type, 'novel');
});

test('invalid language settings fall back, empty rows end paging, HTTP failure remains an error', async () => {
  for (const settings of [[], ['invalid'], null, 'en']) {
    const { api, calls } = host(() => ({ status: 200, body: '' }), settings);
    assert.deepEqual(plain(await api.search('', 1)), []);
    assert.equal(new URL(calls[0]).searchParams.get('lang'), 'en');
    assert.equal(new URL(calls[0]).searchParams.get('sort_order'), 'downloads');
  }
  const { api } = host(() => ({ status: 503, body: '' }));
  await assert.rejects(api.search('', 1), /search HTTP 503/);
});

test('invalid pages/book/chapter URLs are rejected before network use', async () => {
  const { api, calls } = host(() => assert.fail('Invalid input reached fetch'));
  for (const page of [0, -1, 1.5, true, '1', NaN, Infinity, 1000001]) {
    await assert.rejects(api.search('', page), /Invalid search page/);
  }
  for (const url of ['0', '042', '42/extra', '42?x=1', `${bookUrl}\n`,
    'https://other.invalid/ebooks/42', 'http://www.gutenberg.org/ebooks/42',
    `${site}/ebooks/42#0`, `https://user@www.gutenberg.org/ebooks/42`]) {
    await assert.rejects(api.getDetail(url), /Invalid book URL/);
  }
  for (const url of ['file:///tmp/book', 'https://other.invalid/book#0',
    htmlUrl + '#-1', htmlUrl + '#1x', htmlUrl + '#01', htmlUrl + '#1.5',
    htmlUrl + '?token=x#0', htmlUrl + '#1000000000', htmlUrl + '#0\n',
    htmlUrl.replace('pg42-', 'pg43-') + '#0']) {
    await assert.rejects(api.getChapterContent(url), /Invalid chapter URL/);
  }
  assert.equal(calls.length, 0);
});

test('detail preserves source IDs, Unicode, authors and canonical chapter/cover references', async () => {
  const detail = '<td itemprop="headline">日本語 &amp; title</td>' +
    '<a itemprop="creator">Writer, 1800-1870</a><a itemprop="creator">Other Writer</a>' +
    '<a href="/ebooks/subject/1">Adventure</a>';
  const { api, calls } = host((url) => ({ status: 200, body: url === bookUrl ? detail : chapters() }));
  const result = await api.getDetail('42');
  assert.equal(result.url, bookUrl);
  assert.equal(result.id, '42');
  assert.equal(result.sourceId, 'gutenberg');
  assert.equal(result.title, '日本語 & title');
  assert.equal(result.author, 'Writer, Other Writer');
  assert.deepEqual(plain(result.genres), ['Adventure']);
  assert.equal(result.cover, `${site}/cache/epub/42/pg42.cover.medium.jpg`);
  assert.equal(result.chapters.length, 5);
  assert.deepEqual(plain(result.chapters[0]), { id: 'c0', title: 'Chapter 1 Title', number: 1, url: htmlUrl + '#0', date: null });
  assert.equal((await api.getChapters(bookUrl)).length, 5);
  assert.deepEqual(calls, [bookUrl, htmlUrl, bookUrl, htmlUrl]);
});

test('nested chapter containers preserve paragraphs/entities/newlines and exact next URL', async () => {
  const { api } = host(() => ({ status: 200, body: chapters() }));
  const first = await api.getChapterContent(htmlUrl);
  assert.equal(first.title, 'Chapter 1 Title');
  assert.equal(first.text, 'Chapter 1\nTitle\n\nParagraph 1 & 日.\n\nLine one\nLine two');
  assert.equal(first.nextUrl, htmlUrl + '#1');
  assert.doesNotMatch(first.text, /secretScript|privateStyle|Contents|Boilerplate|Licence|Paragraph 2/);
  assert.equal((await api.getChapterContent(htmlUrl + '#4')).nextUrl, '');
  await assert.rejects(api.getChapterContent(htmlUrl + '#5'), /out of range/);
});

test('chapter text uses the host parser for malformed tags and a single entity pass', async () => {
  const body = '<body><p>Safe &amp;lt;script&amp;gt; &lt;literal&gt; &#x1f600;</p>' +
    '<ScRiPt>privateScript()</SCRIPT ><STYLE>privateStyle{}</style ><p>Next<br>line</p></body>';
  const { api } = host(() => ({ status: 200, body }));
  const result = await api.getChapterContent(htmlUrl);
  assert.equal(result.text, 'Safe &lt;script&gt; <literal> 😀\n\nNext\nline');
});

test('most frequent heading level remains the fallback for unwrapped chapters', async () => {
  const { api } = host(() => ({ status: 200, body: chapters(false) }));
  const result = await api.getChapterContent(htmlUrl + '#2');
  assert.equal(result.title, 'Chapter 3 Title');
  assert.match(result.text, /Paragraph 3 & 日/);
  assert.doesNotMatch(result.text, /Paragraph 2|Paragraph 4/);
  assert.equal(result.nextUrl, htmlUrl + '#3');
});

test('short books retain a single Full text unit and reject substituted indices', async () => {
  const body = '<body><section id="pg-header">Header</section><p>Only text<br>Second line</p>' +
    '*** END OF THE PROJECT GUTENBERG *** Footer';
  const { api } = host(() => ({ status: 200, body }));
  const detail = await api.getDetail(bookUrl);
  assert.equal(detail.chapters.length, 1);
  assert.equal(detail.chapters[0].url, htmlUrl + '#0');
  assert.deepEqual(plain(await api.getChapterContent(htmlUrl + '#0')), {
    title: 'Full text', text: 'Only text\nSecond line', nextUrl: '',
  });
  await assert.rejects(api.getChapterContent(htmlUrl + '#1'), /out of range/);
});

test('detail and chapter failures remain actionable, unavailable format keeps discovery fallback', async () => {
  const { api } = host((url) => ({ status: url === bookUrl ? 200 : 404, body: '' }));
  assert.equal((await api.getDetail(bookUrl)).chapters[0].title, 'Full text');
  await assert.rejects(api.getChapterContent(htmlUrl), /chapter HTTP 404/);
  const failed = host(() => ({ status: 429, body: '' })).api;
  await assert.rejects(failed.getDetail(bookUrl), /detail HTTP 429/);
});
