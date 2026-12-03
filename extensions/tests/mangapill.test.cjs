const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { createHash } = require('node:crypto');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const root = path.join(__dirname, '../sources/mangapill');
const source = readFileSync(path.join(root, 'source.js'), 'utf8');
const site = 'https://mangapill.com';
const manga = `${site}/manga/42/example`;
const chapter = `${site}/chapters/42-10001000/example-chapter-1`;
const plain = (value) => JSON.parse(JSON.stringify(value));
function host(body, status = 200) {
  const calls = [];
  const api = vm.createContext({
    htmlText: (html) => html.replace(/<[^>]*>/g, '').replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim(),
    fetch: async (url, options) => {
      calls.push(url);
      assert.equal(options.headers.Referer, site + '/');
      return { status, body };
    },
    console: { log: () => assert.fail('Source must not log search or reading history') },
  }, { codeGeneration: { strings: false, wasm: false } });
  vm.runInContext(source, api, { timeout: 1000 });
  return { api, calls };
}
function card() {
  return '<a href="/manga/42/example"><figure><img data-src="//images.example/cover.jpg"></figure></a>' +
    '<a href="/manga/42/example"><div class="line-clamp-2">日本語 &amp; Example</div></a>';
}

test('source identity, adaptation and full licence fingerprints remain explicit', () => {
  const { api } = host('');
  assert.equal(api.getInfo().version, '1.0.1');
  assert.equal(api.getInfo().type, 'manga');
  const provenance = JSON.parse(readFileSync(path.join(root, 'provenance.json'), 'utf8'));
  for (const [file, field] of [['source.js', 'adaptedSha256'], ['LICENSE', 'licenceSha256']]) {
    assert.equal(createHash('sha256').update(readFileSync(path.join(root, file))).digest('hex'), provenance[field]);
  }
});

test('search preserves Unicode, source ID and cover headers and deduplicates source cards', async () => {
  const { api, calls } = host(card() + card());
  const results = await api.search('a & 日本語', 2, { category: 'latest' });
  assert.equal(results.length, 1);
  assert.deepEqual(plain(results[0]), { id: '42', sourceId: 'mangapill', title: '日本語 & Example',
    cover: 'https://images.example/cover.jpg', coverHeaders: { Referer: site + '/' }, url: manga, type: 'manga' });
  const request = new URL(calls[0]);
  assert.equal(request.searchParams.get('q'), 'a & 日本語');
  assert.equal(request.searchParams.get('page'), '2');
});

test('unpaged home/latest finish without refetching and support the original category argument', async () => {
  const { api, calls } = host(card());
  assert.equal((await api.search('', 1, 'latest')).length, 1);
  assert.equal(calls[0], site + '/chapters');
  assert.deepEqual(plain(await api.search('', 2, { category: 'latest' })), []);
  await api.search('', 1, { category: 'trending' });
  assert.deepEqual(plain(await api.search('', 2, { category: 'popular' })), []);
  assert.deepEqual(calls, [site + '/chapters', site + '/']);
});

test('detail repairs cover selection and preserves fractional/source-local chapter identities', async () => {
  const unit = '<a href="/chapters/42-10001000/example-chapter-1"><div>Chapter 1.5 - Extra</div></a>';
  const body = '<h1>Example</h1><img src="https://images.example/logo.png">' +
    '<img class="rounded-lg" data-src="https://images.example/main.jpg">' +
    '<p class="text-sm">Synopsis &amp; details</p>Status<div>Ongoing</div>' +
    '<a href="/search?genre=adventure">Adventure</a>' + unit + unit;
  const { api } = host(body);
  const detail = await api.getDetail('/manga/42/example');
  assert.equal(detail.sourceId, 'mangapill');
  assert.equal(detail.url, manga);
  assert.equal(detail.cover, 'https://images.example/main.jpg');
  assert.equal(detail.description, 'Synopsis & details');
  assert.equal(detail.status, 'ongoing');
  assert.deepEqual(plain(detail.genres), ['Adventure']);
  assert.equal(detail.chapters.length, 1);
  assert.equal(detail.chapters[0].number, 1.5);
  assert.equal(detail.chapters[0].url, chapter);
  assert.equal((await api.getChapters(manga))[0].id, detail.chapters[0].id);
});

test('page images accept either attribute order and preserve order, repeated URLs and headers', async () => {
  const body = '<img data-src="https://images.example/advert.jpg">' +
    '<img class="wide\njs-page" data-src="https://images.example/one.jpg?a=1&amp;b=2">' +
    "<img data-src='//images.example/two.png' class='js-page wide'>" +
    '<img class="js-page" data-src="https://images.example/two.png">';
  const { api } = host(body);
  const pages = await api.getPages(chapter);
  assert.deepEqual(Array.from(pages, (page) => page.url), [
    'https://images.example/one.jpg?a=1&b=2', 'https://images.example/two.png', 'https://images.example/two.png',
  ]);
  assert.deepEqual(Array.from(pages, (page) => page.index), [0, 1, 2]);
  for (const page of pages) assert.deepEqual(plain(page.headers), { Referer: site + '/' });
});

test('fallback image references remain ordered while unsafe schemes and absent pages fail honestly', async () => {
  const { api } = host('<img data-src="javascript:alert(1)"><img data-src="/pages/one.webp">');
  assert.equal((await api.getPages(chapter))[0].url, site + '/pages/one.webp');
  const unsafe = host('<img class="js-page" data-src="file:///private"><img data-src="https://images.example/advert.jpg">').api;
  await assert.rejects(unsafe.getPages(chapter), /No pages found/);
});

test('HTTP errors never impersonate successful empty search/detail/chapters/pages', async () => {
  const { api } = host('', 403);
  for (const invoke of [() => api.search('x', 1), () => api.getDetail(manga),
    () => api.getChapters(manga), () => api.getPages(chapter)]) {
    await assert.rejects(invoke(), /HTTP 403/);
  }
});

test('malformed pages and alternate document locations are rejected before any requests', async () => {
  const { api, calls } = host('');
  for (const page of [0, -1, 1.5, true, '1', Infinity, 1000001]) {
    await assert.rejects(api.search('x', page), /Invalid search page/);
  }
  for (const url of ['file:///private', 'https://other.example/manga/42/example', manga + '?redirect=x',
    manga + '#fragment', manga + '\n', 'https://user@mangapill.com/manga/42/example', '/manga/42/../private']) {
    await assert.rejects(api.getDetail(url), /Invalid source document URL/);
    await assert.rejects(api.getChapters(url), /Invalid source document URL/);
    await assert.rejects(api.getPages(url), /Invalid source document URL/);
  }
  assert.equal(calls.length, 0);
});
