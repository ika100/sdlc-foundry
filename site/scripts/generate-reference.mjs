// Generates the reference pages from the code, so they cannot drift: commands (plugins/*/commands), shapes (shapes.yml),
// configuration schema (render.py docstring, local-cluster.sh header) and the cplat CLI help.
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import YAML from 'yaml';
import { codeCommands, keyPaths, mdTableCell, plainText, pyList, splitDescription, usageCell, withFrontMatter } from './lib.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const OUT = path.join(ROOT, 'site', 'src', 'content', 'docs', 'reference');
fs.mkdirSync(OUT, { recursive: true });
const write = (name, title, description, body, order) =>
  fs.writeFileSync(path.join(OUT, name), withFrontMatter(plainText(body), { title, description: plainText(description), order, editUrl: false }));
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

// ---- commands ----
// Grouped by noun, in the order of the domain model; files with `moved-to` are 4.x tombstones and are skipped.
const NOUNS = ['system', 'component', 'api', 'resource', 'instance', 'issue', 'platform'];
const plugins = fs.readdirSync(path.join(ROOT, 'plugins')).sort();
const pluginMeta = Object.fromEntries(plugins.map((p) => [p, JSON.parse(read(`plugins/${p}/.claude-plugin/plugin.json`))]));
const ordered = [...NOUNS.filter((n) => plugins.includes(n)), ...plugins.filter((p) => !NOUNS.includes(p)).sort()];
let commands = '';
let count = 0;
for (const plugin of ordered) {
  const dir = path.join(ROOT, 'plugins', plugin, 'commands');
  if (!fs.existsSync(dir)) continue;
  const rows = [];
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.md')).sort()) {
    const front = YAML.parse(fs.readFileSync(path.join(dir, f), 'utf8').match(/^---\n([\s\S]*?)\n---/)[1]);
    if (front['moved-to']) continue;
    const { summary, usage } = splitDescription(front.description);
    count += 1;
    rows.push(`| \`/${plugin}:${f.replace(/\.md$/, '')}\` | ${mdTableCell(summary)} | ${usage ? usageCell(usage) : ''} |`);
  }
  if (!rows.length) continue;
  commands += `\n## ${plugin}\n\n<span class="version-badge">plugin ${plugin}@${pluginMeta[plugin].version}</span>\n\n${codeCommands(mdTableCell(pluginMeta[plugin].description).replace(/\\\|/g, '|'))}\n\n| Command | What it does | Usage |\n|---|---|---|\n${rows.join('\n')}\n`;
}
write('commands.md', 'Slash commands', `All ${count} slash commands of the sdlc-foundry plugins, grouped by noun and generated from the plugin sources.`,
  `These pages are generated from \`plugins/*/commands/*.md\`, one section per noun of the domain model. Install the plugins with \`/plugin marketplace add ika100/sdlc-foundry\` and \`/plugin install <name>@sdlc-foundry\`.\n${commands}`, 1);

// ---- shapes ----
const shapes = YAML.parse(read('shapes.yml')).shapes.filter((s) => !s.detection?.declared);
const shapeRows = shapes.map((s) => `| \`${s.id}\` | ${s.plugin} | \`templates/${s.template}\` | ${s.deployable ? 'yes' : 'no'} | ${s.default_stack ? mdTableCell(Object.values(s.default_stack).join(' / ')) : ''} | ${s.runtime ? `${s.runtime.port}; \`${s.runtime.probes.readiness}\`; \`${s.runtime.metrics ?? '-'}\`` : '-'} | ${s.status} |`);
write('shapes.md', 'Shapes', 'The repository shapes the platform can create and operate, generated from shapes.yml.',
  `A **shape** is a kind of repository. It decides which template creates it and which agents work on it. This table is generated from \`shapes.yml\`, the single source of truth.\n\n| Shape | Plugin | Template | Deployable | Default stack | Port; readiness probe; metrics path | Status |\n|---|---|---|---|---|---|---|\n${shapeRows.join('\n')}\n\nTo add a shape, follow [Adding a new shape](/sdlc-foundry/guides/add-a-shape/).\n`, 2);

// ---- configuration ----
const render = read('templates/system/scripts/render.py');
// One heading per key the renderer accepts: `##` per top-level key, `###` per nested key path. The example lines of the
// docstring and their comments sit under the path they name; a key the example only mentions in a comment still gets its heading.
const docstring = render.match(/"""([\s\S]*?)"""/)[1];
const docLines = docstring.split('\n');
const start = docLines.findIndex((l) => l.startsWith('system.yaml ('));
const externalAt = docLines.findIndex((l) => l.startsWith('External component'));
const usageAt = docLines.findIndex((l) => l.startsWith('Usage:'));
const list = (n) => pyList(render, n);
const uniq = (...lists) => [...new Set(lists.flat())];
const headingPaths = [];
for (const k of list('TOP_KEYS')) {
  headingPaths.push(k);
  if (k === 'environments') {
    for (const e of list('ENV_KEYS')) {
      headingPaths.push(`environments.<env>.${e}`);
      if (e === 'backup') list('BACKUP_KEYS').forEach((x) => headingPaths.push(`environments.<env>.backup.${x}`));
      if (e === 'autonomy') list('AUTONOMY_KEYS').forEach((x) => headingPaths.push(`environments.<env>.autonomy.${x}`));
    }
  }
  if (k === 'components') {
    for (const c of uniq(list('SERVICE_KEYS'), list('SCHEDULE_KEYS'), list('EXTERNAL_KEYS'))) {
      headingPaths.push(`components.<component>.${c}`);
      if (c === 'scale') list('SCALE_KEYS').forEach((x) => headingPaths.push(`components.<component>.scale.${x}`));
      if (c === 'instances') uniq(list('INSTANCE_KEYS'), list('SCHEDULE_INSTANCE_KEYS')).forEach((x) => headingPaths.push(`components.<component>.instances.<env>.${x}`));
    }
  }
  if (k === 'resources') {
    for (const r of uniq(list('RESOURCE_KEYS'), list('BUCKET_KEYS'), list('CACHE_KEYS'), list('BROKER_KEYS'))) {
      headingPaths.push(`resources.<resource>.${r}`);
      if (r === 'instances') {
        uniq(list('RESOURCE_INSTANCE_KEYS'), list('BUCKET_INSTANCE_KEYS'), list('CACHE_INSTANCE_KEYS'), list('BROKER_INSTANCE_KEYS'))
          .forEach((x) => headingPaths.push(`resources.<resource>.instances.<env>.${x}`));
      }
    }
  }
}
const headingSet = new Set(headingPaths);
const under = new Map(headingPaths.map((h) => [h, { code: [], prose: [] }]));
const proseText = (s) => s.replace(/\*/g, '\\*').replace(/</g, '&lt;');
for (const entry of keyPaths(docLines.slice(start + 1, externalAt))) {
  const parts = entry.path.split('.');
  let n = parts.length;
  while (n > 0 && !headingSet.has(parts.slice(0, n).join('.'))) n -= 1;
  if (!n) continue;
  const box = under.get(parts.slice(0, n).join('.'));
  const rel = parts.slice(n).join('.');
  if (entry.code && !box.code.includes(entry.code)) box.code.push(entry.code);
  if (entry.comment) box.prose.push(rel ? `\`${rel}\`: ${proseText(entry.comment)}` : proseText(entry.comment));
}
const clusterNote = docstring.match(/^environments\.<env>\.cluster [\s\S]*?\n\n/m);
if (clusterNote) under.get('environments.<env>.cluster').prose.push(proseText(plainText(clusterNote[0].replace(/^environments\.<env>\.cluster\s*/, '').replace(/\s*\n\s*/g, ' ').trim())));
let keys = '';
for (const h of headingPaths) {
  const box = under.get(h);
  keys += `\n${h.includes('.') ? '###' : '##'} \`${h}\`\n\n`;
  if (box.code.length) keys += `\`\`\`yaml\n${box.code.join('\n')}\n\`\`\`\n\n`;
  if (box.prose.length) keys += `${box.prose.map((p) => `- ${p}`).join('\n')}\n\n`;
  if (!box.code.length && !box.prose.length) keys += 'The renderer accepts this key; see the example of the parent key.\n\n';
}
const external = docLines.slice(externalAt, usageAt).join('\n').trim();
const cluster =read('templates/system/scripts/local-cluster.sh').split('\n').slice(1).filter((l) => l.startsWith('#')).map((l) => l.replace(/^# ?/, '')).join('\n').split('set -euo')[0].trim();
write('configuration.md', '`system.yaml` reference', 'system.yaml and the cluster-up environment variables, generated from the renderer and the cluster script.',
  `The GitOps repository is configured by one file per system: \`applications/<system>/system.yaml\` (its environments, components, APIs and resources). Every key has its own heading, taken from the source of \`render.py\`, so it is always current. \`<env>\`, \`<component>\`, \`<resource>\` and \`<api>\` stand for the names you choose.\n${keys}## External components\n\n\`\`\`text\n${external}\n\`\`\`\n\n## \`devbox run cluster-up\`\n\n\`\`\`text\n${cluster}\n\`\`\`\n`, 3);

// ---- cplat CLI ----
const cplatPy = path.join(ROOT, 'scripts', 'cplat', 'cplat.py');
const overview = read('scripts/cplat/cplat.py').match(/"""([\s\S]*?)"""/)[1].trim();
// One section per subcommand, from the usage lines of the docstring: `cplat <noun> <verb> ...` and the plumbing `cplat <name> ...`.
const GROUPED = [...NOUNS, 'plan', 'cluster'];
const usage = new Map();
for (const line of overview.split('\n')) {
  const m = line.match(/^ {2}cplat ([a-z-]+)(?: ([a-z-]+))?/);
  if (!m) continue;
  const sub = GROUPED.includes(m[1]) && m[2] ? `${m[1]} ${m[2]}` : m[1];
  usage.set(sub, [...(usage.get(sub) ?? []), line.trim()]);
}
const subs = [...usage.keys()];
let sections = '';
for (const [sub, lines] of usage) {
  const r = spawnSync('uv', ['run', cplatPy, ...sub.split(' '), '--help'], { encoding: 'utf8', cwd: ROOT });
  const help = r.status === 0 && r.stdout.trim() ? `\n\`\`\`text\n${r.stdout.trim()}\n\`\`\`\n` : '';
  sections += `\n## \`cplat ${sub}\`\n\n\`\`\`text\n${lines.join('\n')}\n\`\`\`\n${help}`;
}
write('cplat.md', 'The cplat CLI', 'The tested command-line tool behind the slash commands.',
  `The slash commands are thin: they run \`scripts/cplat/cplat.py\`, show you a preview (\`--dry-run\`), and only then act. You can run it yourself. Each section below has the usage line of one command and its \`--help\` output.\n${sections}`, 4);
console.log(`generated reference pages (${count} commands, ${shapes.length} shapes, ${subs.length} cplat commands)`);
