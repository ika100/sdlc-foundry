// Copies the user-facing Markdown of the repository into the site (src/content/docs), adding Starlight front matter and
// rewriting relative links. The repository stays the single source of truth; the copies are git-ignored.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { alertsToAsides, convertWikiLinks, firstHeading, regionsToMdx, rewriteLinks, stripFirstHeading, withFrontMatter } from './lib.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const OUT = path.join(ROOT, 'site', 'src', 'content', 'docs');
const BASE = '/sdlc-foundry';
// "Edit page" of a copied page opens its source; the changelog has none, because entries are fragments in docs/changelog.d/
const EDIT = 'https://github.com/ika100/sdlc-foundry/edit/main/';
const NOT_EDITED = new Set(['docs/CHANGELOG.md']);

/** repo file -> site page. `slug` is relative to the docs collection. */
const PAGES = [
  { src: 'docs/QUICKSTART.md', slug: 'get-started', title: 'Quickstart: from an empty folder to a shipped feature', label: 'Quickstart', order: 0 },
  { src: 'docs/USER-JOURNEY.md', slug: 'guides/user-journey', title: 'User journey: from empty folder to a running system', label: 'User journey', order: 1 },
  { src: 'docs/HOW-IT-WORKS.md', slug: 'guides/how-it-works', title: 'How it works', order: 2 },
  { src: 'docs/REVIEWING-A-SPEC.md', slug: 'guides/reviewing-a-spec', title: 'Reviewing a spec before you approve it', label: 'Reviewing a spec', order: 2 },
  { src: 'docs/spec-documents.md', slug: 'guides/spec-documents', title: 'The documents behind a spec', label: 'Spec documents', order: 2 },
  { src: 'docs/notifications.md', slug: 'guides/notifications', title: 'Notifications', order: 3 },
  { src: 'docs/autonomy.md', slug: 'guides/autonomy', title: 'Autonomy per environment', order: 4 },
  { src: 'docs/dispatch.md', slug: 'guides/dispatch', title: 'The dispatcher', order: 6 },
  { src: 'docs/planning-with-a-roadmap.md', slug: 'guides/roadmap', title: 'Planning with a roadmap', order: 6 },
  { src: 'docs/auto-merge.md', slug: 'guides/auto-merge', title: 'When the platform merges on its own', label: 'Merging on its own', order: 5 },
  { src: 'docs/unattended-delivery.md', slug: 'guides/unattended-delivery', title: 'Unattended delivery', label: 'Unattended delivery', order: 5 },
  { src: 'docs/run-gates.md', slug: 'guides/run-gates', title: 'How a run lands', label: 'How a run lands', order: 5 },
  { src: 'docs/live-usage.md', slug: 'guides/live-usage', title: 'Live usage in Grafana', label: 'Live usage in Grafana', order: 8 },
  { src: 'docs/run-records.md', slug: 'reference/run-records', title: 'Run records and budgets', label: 'Run records and budgets', order: 21 },
  { src: 'docs/ADOPTING.md', slug: 'guides/adopting', title: 'Adopting an existing repo', label: 'Adopting an existing repo', order: 6 },
  { src: 'docs/migrating-from-4x.md', slug: 'guides/migrate-from-4x', title: 'Migrating from 4.x to 5.0', label: 'Migrating from 4.x', order: 6 },
  { src: 'docs/troubleshooting.md', slug: 'guides/troubleshooting', title: 'Troubleshooting', order: 6 },
  { src: 'docs/UPGRADES.md', slug: 'guides/upgrades', title: 'Upgrades', order: 7 },
  { src: 'docs/ALERTS.md', slug: 'guides/alerts', title: 'Alerts and notifications', label: 'Alerts', order: 8 },
  { src: 'docs/BACKUP-AND-RESTORE.md', slug: 'guides/backup-and-restore', title: 'Backup and restore', order: 8 },
  { src: 'docs/CLUSTERS.md', slug: 'guides/clusters', title: 'Clusters shared by several systems', label: 'Shared clusters', order: 9 },
  { src: 'docs/several-clusters.md', slug: 'guides/clusters/several-clusters', title: 'Several clusters', label: 'Several clusters', order: 9 },
  { src: 'docs/EXTERNAL-COMPONENTS.md', slug: 'guides/external-components', title: 'External components per environment', label: 'External components', order: 9 },
  { src: 'docs/self-hosted-runners.md', slug: 'guides/self-hosted-runners', title: 'Self-hosted CI runners', order: 9 },
  { src: 'docs/dispatch-remote.md', slug: 'guides/dispatch-remote', title: 'Remote slots: build an item on another machine', label: 'Remote slots', order: 6 },
  { src: 'docs/RESOURCES.md', slug: 'reference/domain-model/resources', title: 'Resources, scaling and upgrades', label: 'Resources, scaling and upgrades', order: 12 },
  { src: 'docs/AGENTS.md', slug: 'guides/agents', title: 'The agent orchestration model', label: 'Agent orchestration', order: 10 },
  { src: 'docs/ARCHITECTURE.md', slug: 'guides/architecture', title: 'Architecture', order: 11 },
  { src: 'docs/DOMAIN-MODEL.md', slug: 'reference/domain-model', title: 'Domain model', label: 'Domain model in depth', order: 12 },
  { src: 'docs/templates.md', slug: 'guides/add-a-shape', title: 'Adding a new shape', order: 13 },
  { src: 'docs/BASELINES.md', slug: 'reference/baselines', title: 'Measured baselines', order: 20 },
  { src: 'docs/PERFORMANCE.md', slug: 'reference/performance', title: 'Performance measurements', order: 19 },
  { src: 'docs/FOUNDRY-VS-PLAIN.md', slug: 'reference/foundry-vs-plain', title: 'When the foundry pays off, and when plain Claude is enough', label: 'Foundry or plain Claude', order: 19 },
  { src: 'docs/JSON-OUTPUTS.md', slug: 'reference/json-outputs', title: 'Public JSON outputs of cplat', label: 'Public JSON outputs', order: 21 },
  { src: 'docs/GLOSSARY.md', slug: 'reference/glossary', title: 'Glossary', order: 5 },
  { src: 'docs/STYLE-GUIDE.md', slug: 'community/style-guide', title: 'Writing the docs', order: 6 },
  { src: 'docs/CHANGELOG.md', slug: 'reference/changelog', title: 'Changelog', order: 30 },
  { src: 'docs/adr/README.md', slug: 'reference/adr', title: 'Architecture decision records', order: 25 },
  { src: 'CONTRIBUTING.md', slug: 'community/contributing', title: 'Contributing', order: 1 },
  { src: 'CODE_OF_CONDUCT.md', slug: 'community/code-of-conduct', title: 'Code of conduct', order: 2 },
  { src: 'SECURITY.md', slug: 'community/security', title: 'Security policy', order: 3 },
  { src: 'SUPPORT.md', slug: 'community/support', title: 'Getting help', order: 4 },
  { src: 'THIRD_PARTY_NOTICES.md', slug: 'community/third-party-notices', title: 'Third-party notices', order: 5 },
];

for (const f of fs.readdirSync(path.join(ROOT, 'docs', 'adr')).sort()) {
  const m = f.match(/^(\d+)-.*\.md$/);
  if (!m) continue;
  const first = fs.readFileSync(path.join(ROOT, 'docs', 'adr', f), 'utf8').split('\n')[0].replace(/^#\s*/, '');
  PAGES.push({ src: `docs/adr/${f}`, slug: `reference/adr/${m[1]}`, title: first, order: Number(m[1]) });
}

const bySrc = new Map(PAGES.map((p) => [p.src, p.slug]));
const exists = (repoPath) => {
  const full = path.join(ROOT, repoPath);
  return fs.existsSync(full) ? (fs.statSync(full).isDirectory() ? 'dir' : 'file') : null;
};
const titles = new Map(PAGES.map((p) => [p.src, p.label ?? p.title]));
const names = new Map(PAGES.map((p) => [path.basename(p.src, '.md').toLowerCase(), `${BASE}/${p.slug}/`]));
const nameTitles = new Map(PAGES.map((p) => [path.basename(p.src, '.md').toLowerCase(), p.label ?? p.title]));

// the search snippet: the first prose paragraph (headings, tables, lists, code, quotes, comments and bold lead-in lines
// such as the ADR status are skipped), cut at a word boundary to at most 160 characters
function description(markdown) {
  const blocks = markdown.replace(/^#.*\n+/, '').split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
  // a page that is only lists (some ADRs) falls back to its first list item
  const item = (blocks.find((p) => /^(-|\d+\.)\s/.test(p)) ?? '').split('\n')[0].replace(/^(-|\d+\.)\s+/, '');
  const para = blocks.find((p) => !/^(#|\||```|>|-\s|\*|\d+\.\s|<!--)/.test(p)) ?? (item || undefined);
  if (!para) return undefined;
  const text = para.replace(/\s+/g, ' ').replace(/\s*\([^)]*\)/g, '').replace(/[`*_[\]]/g, '').trim();
  if (text.length <= 160) return text;
  const cut = text.slice(0, 159);
  return cut.slice(0, cut.lastIndexOf(' ')).replace(/[,;:.]$/, '') + '…';
}

// images of the docs (docs/img/) are served by the site as /img/<name>
const IMG = path.join(ROOT, 'docs', 'img');
const PUBLIC_IMG = path.join(ROOT, 'site', 'public', 'img');
fs.rmSync(PUBLIC_IMG, { recursive: true, force: true });
if (fs.existsSync(IMG)) fs.cpSync(IMG, PUBLIC_IMG, { recursive: true });
const assetFor = (repoPath) => (repoPath.startsWith('docs/img/') && exists(repoPath) === 'file' ? `img/${repoPath.slice('docs/img/'.length)}` : null);

let problems = [];
for (const page of PAGES) {
  const src = fs.readFileSync(path.join(ROOT, page.src), 'utf8');
  let body = convertWikiLinks(stripFirstHeading(src), (n) => names.get(n.toLowerCase()), (n) => nameTitles.get(n.toLowerCase()));
  const { text, unresolved } = rewriteLinks(body, page.src, { pageFor: (p) => bySrc.get(p), exists, base: BASE, assetFor, titleFor: (p) => titles.get(p) });
  problems = problems.concat(unresolved);
  const hasRegions = /<!--\s*(steps|tabs)\s*-->/.test(text);
  const converted = hasRegions ? regionsToMdx(alertsToAsides(text)) : alertsToAsides(text);
  const outBase = path.join(OUT, page.slug);
  fs.mkdirSync(path.dirname(outBase), { recursive: true });
  for (const ext of ['.md', '.mdx']) fs.rmSync(outBase + ext, { force: true });
  fs.writeFileSync(outBase + (hasRegions ? '.mdx' : '.md'), withFrontMatter(converted, { title: page.title, label: page.label, description: description(src), order: page.order, editUrl: NOT_EDITED.has(page.src) ? false : EDIT + page.src }));
}
// the ADR index is the landing page of its folder
fs.mkdirSync(path.join(OUT, 'reference', 'adr'), { recursive: true });
fs.renameSync(path.join(OUT, 'reference', 'adr.md'), path.join(OUT, 'reference', 'adr', 'index.md'));

if (problems.length) {
  console.error('ERROR: links that resolve to nothing:\n  ' + problems.join('\n  '));
  process.exit(1);
}
console.log(`synced ${PAGES.length} pages from the repository`);
