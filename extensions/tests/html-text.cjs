// Fixture host only: never execute this process bridge in the application runtime.
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const cache = new Map();
function extract(html, paragraphs) {
  const input = JSON.stringify({ html: String(html || ''), paragraphs });
  if (!cache.has(input)) cache.set(input, execFileSync(process.env.PYTHON || 'python',
    [path.join(__dirname, 'html-text.py')], { input, encoding: 'utf8', timeout: 5000, maxBuffer: 8 * 1024 * 1024 }));
  return cache.get(input);
}
module.exports = Object.assign((html) => extract(html, false), { paragraphs: (html) => extract(html, true) });
