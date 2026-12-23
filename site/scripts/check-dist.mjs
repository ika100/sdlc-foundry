// Checks the built site (spec 225, AC-225.10 and AC-225.11): no third-party request, every code block has its
// copy button, every code block title of the sources is shown. Usage: node scripts/check-dist.mjs [dist]
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const OWN_HOST = 'ika100.github.io';
const dist = path.resolve(process.argv[2] ?? fileURLToPath(new URL('../dist', import.meta.url)));
const srcDocs = path.resolve(dist, '..', 'src', 'content', 'docs');

function walk(dir, test) {
  if (!existsSync(dir)) return [];
  const out = [];
  for (const name of readdirSync(dir)) {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) out.push(...walk(p, test));
    else if (test(name)) out.push(p);
  }
  return out;
}

const problems = [];
const rel = (f) => path.relative(dist, f).split(path.sep).join('/');

function external(url) {
  const u = url.trim();
  if (u.startsWith('//')) return true;
  const m = u.match(/^https?:\/\/([^/:?#]+)/i);
  return Boolean(m) && m[1].toLowerCase() !== OWN_HOST;
}

function flag(file, url) {
  if (external(url)) problems.push(`${rel(file)}: third-party request ${url.trim()}`);
}

function srcsetUrls(value) {
  return value.split(',').map((s) => s.trim().split(/\s+/)[0]).filter(Boolean);
}

function attrs(tag) {
  const out = {};
  for (const m of tag.matchAll(/([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) out[m[1].toLowerCase()] = m[2] ?? m[3];
  return out;
}

function cssRequests(file, css) {
  for (const m of css.matchAll(/url\(\s*(['"]?)([^'")]+)\1\s*\)/g)) flag(file, m[2]);
  for (const m of css.matchAll(/@import\s+(?:url\(\s*)?(['"])([^'"]+)\1/g)) flag(file, m[2]);
}

const REQUEST_ATTRS = {
  script: ['src'], img: ['src', 'srcset'], source: ['src', 'srcset'], video: ['src', 'poster'],
  audio: ['src'], iframe: ['src'], object: ['data'], embed: ['src'],
};

function checkHtml(file, html) {
  for (const m of html.matchAll(/<(script|img|source|video|audio|iframe|object|embed|link)\b([^>]*)>/gi)) {
    const tag = m[1].toLowerCase();
    const a = attrs(m[2]);
    if (tag === 'link') {
      const kinds = (a.rel ?? '').toLowerCase().split(/\s+/);
      if (a.href && !kinds.some((k) => ['canonical', 'alternate', 'sitemap'].includes(k))) flag(file, a.href);
      continue;
    }
    for (const name of REQUEST_ATTRS[tag]) {
      if (a[name] === undefined) continue;
      for (const u of name === 'srcset' ? srcsetUrls(a[name]) : [a[name]]) flag(file, u);
    }
  }
  for (const m of html.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/gi)) cssRequests(file, m[1]);
}

function checkJs(file, js) {
  for (const m of js.matchAll(/import\(\s*["'`](https?:[^"'`]+|\/\/[^"'`]+)["'`]/g)) flag(file, m[1]);
  for (const m of js.matchAll(/\bfrom\s*["'](https?:[^"']+|\/\/[^"']+)["']/g)) flag(file, m[1]);
}

/** Titles given as title="…" in the code fences of a page source. */
function sourceTitles(source) {
  const titles = [];
  let fence = null;
  for (const line of source.split('\n')) {
    const m = line.match(/^(\s*)(`{3,}|~{3,})(.*)$/);
    if (!m) continue;
    if (fence) {
      if (m[2][0] === fence[0] && m[2].length >= fence.length && !m[3].trim()) fence = null;
      continue;
    }
    fence = m[2];
    const t = m[3].match(/\btitle=(?:"([^"]*)"|'([^']*)')/);
    if (t) titles.push(t[1] ?? t[2]);
  }
  return titles;
}

function pageFor(srcFile) {
  const r = path.relative(srcDocs, srcFile).split(path.sep).join('/').replace(/\.mdx?$/, '');
  return r === 'index' ? 'index.html' : r.endsWith('/index') ? `${r}.html` : `${r}/index.html`;
}

const pages = walk(dist, (n) => n.endsWith('.html'));
for (const file of pages) {
  const html = readFileSync(file, 'utf8');
  checkHtml(file, html);
  const blocks = (html.match(/<pre\b[^>]*\bdata-language=/g) ?? []).length;
  const copies = (html.match(/<div\b[^>]*\bclass="[^"]*\bcopy\b[^"]*"/g) ?? []).length;
  if (blocks > copies) problems.push(`${rel(file)}: code block without a copy button`);
  // the search snippet: a page's description is prose, never Markdown that sync-docs took from a heading or table
  const desc = html.match(/<meta name="description" content="([^"]*)"/)?.[1];
  if (desc !== undefined && /^\s*(#|\||```|<!--)/.test(desc)) problems.push(`${rel(file)}: description is Markdown, not prose: ${desc.slice(0, 40)}`);
}
for (const file of walk(dist, (n) => n.endsWith('.css'))) cssRequests(file, readFileSync(file, 'utf8'));
for (const file of walk(dist, (n) => n.endsWith('.js') || n.endsWith('.mjs'))) checkJs(file, readFileSync(file, 'utf8'));

for (const src of walk(srcDocs, (n) => /\.mdx?$/.test(n))) {
  const titles = sourceTitles(readFileSync(src, 'utf8'));
  if (!titles.length) continue;
  const page = path.join(dist, pageFor(src));
  if (!existsSync(page)) continue;
  const html = readFileSync(page, 'utf8');
  for (const t of titles) {
    const escaped = t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    if (!html.includes(`<span class="title">${t}</span>`) && !html.includes(`<span class="title">${escaped}</span>`)) {
      problems.push(`${rel(page)}: code block title '${t}' not shown`);
    }
  }
}

// The legal pages (imprint, privacy) ship with [[...]] placeholders for the maintainer's details: refuse to publish
// a page that still holds one, so a half-filled imprint never goes live.
for (const page of walk(path.join(srcDocs, 'legal'), (n) => n.endsWith('.md'))) {
  const left = readFileSync(page, 'utf8').match(/\[\[[^\]]+\]\]/g) ?? [];
  if (left.length) problems.push(`${path.relative(srcDocs, page)}: ${left.length} placeholder(s) left, e.g. ${left[0]}`);
}

// Every URL the site served before spec 260 still answers: a page, or an Astro redirect written as index.html (AC-260.3)
const recorded = fileURLToPath(new URL('../tests/urls-before.txt', import.meta.url));
if (existsSync(recorded)) {
  for (const url of readFileSync(recorded, 'utf8').split('\n').map((l) => l.trim()).filter(Boolean)) {
    const inDist = url.replace(/^\/sdlc-foundry\//, '').replace(/\/$/, '');
    if (!existsSync(path.join(dist, inDist, 'index.html'))) problems.push(`${url}: recorded URL returns not found`);
  }
}

if (problems.length) {
  for (const p of problems) console.log(p);
  console.log(`FAIL: ${problems.length} problem(s)`);
  process.exit(1);
}
console.log(`OK: ${pages.length} page${pages.length === 1 ? '' : 's'}, no third-party request`);
