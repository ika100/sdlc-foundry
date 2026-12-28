// Pure helpers for the docs sync (unit-tested in tests/). No file-system access here.
import path from 'node:path';

export const REPO_URL = 'https://github.com/ika100/sdlc-foundry';

/** Split text into fenced code blocks and prose so link rewriting never touches code. */
function mapProse(markdown, fn) {
  const parts = markdown.split(/(^```[\s\S]*?^```[^\n]*$)/m);
  return parts
    .map((part, i) => (i % 2 === 1 ? part : part.split(/(`[^`\n]*`)/).map((seg, j) => (j % 2 === 1 ? seg : fn(seg))).join('')))
    .join('');
}

export function firstHeading(markdown) {
  const m = markdown.match(/^#{1,3}\s+(.+?)\s*$/m);
  return m ? m[1].replace(/[`*_]/g, '') : null;
}

export function stripFirstHeading(markdown) {
  return markdown.replace(/^#{1,3}\s+.+\n+/, '');
}

/** Front matter with a safely quoted title/description. */
export function withFrontMatter(markdown, meta) {
  const q = (s) => JSON.stringify(String(s));
  const lines = ['---', `title: ${q(meta.title)}`];
  if (meta.description) lines.push(`description: ${q(meta.description)}`);
  if (meta.order !== undefined || meta.label) lines.push('sidebar:');
  if (meta.label) lines.push(`  label: ${q(meta.label)}`);
  if (meta.order !== undefined) lines.push(`  order: ${meta.order}`);
  if (meta.editUrl === false) lines.push('editUrl: false');
  else if (meta.editUrl) lines.push(`editUrl: ${q(meta.editUrl)}`);
  lines.push('---', '');
  return lines.join('\n') + markdown;
}

/** [[NAME]] wiki links (used in the vision PRD): link to a known page (read as its title), else plain text. */
export function convertWikiLinks(markdown, resolveName, titleOf = () => null) {
  return mapProse(markdown, (seg) => seg.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, name, label) => {
    const href = resolveName(name.trim());
    return href ? `[${label || titleOf(name.trim()) || name.trim()}](${href})` : label || name.trim();
  }));
}

/**
 * Rewrite relative Markdown links of a repository file.
 * - links to files that become site pages -> site paths (with the base path)
 * - files that are copied into the site (`assetFor`, e.g. images) -> site paths
 * - other repository files/directories -> GitHub URLs
 * - external, mailto and #anchor links are left alone
 * - a link to a page whose text is just a file name ([UPGRADES.md], [USER-JOURNEY]) reads as the page's title (`titleFor`)
 * `exists(repoPath)` returns 'file' | 'dir' | null. Unresolvable links are reported in `unresolved`.
 */
export function rewriteLinks(markdown, sourceRepoPath, { pageFor, exists, base, assetFor = () => null, titleFor = () => null }) {
  const unresolved = [];
  const dir = path.posix.dirname(sourceRepoPath);
  const text = mapProse(markdown, (seg) =>
    seg.replace(/(!?\[[^\]]*\])\(([^)\s]+)((?:\s+"[^"]*")?)\)/g, (whole, label, target, title) => {
      if (/^([a-z][a-z0-9+.-]*:|#|\/\/)/i.test(target)) return whole;
      if (target.startsWith(`${base}/`)) return whole; // already a final site URL (e.g. from a wiki link)
      const [rawPath, fragment = ''] = target.split('#');
      if (!rawPath) return whole;
      const repoPath = path.posix.normalize(rawPath.startsWith('/') ? rawPath.slice(1) : path.posix.join(dir, rawPath)).replace(/\/$/, '');
      const hash = fragment ? `#${fragment}` : '';
      const page = pageFor(repoPath);
      if (page) {
        const named = /^\[[A-Z0-9_-]+(\.md)?\]$/.test(label) && titleFor(repoPath);
        return `${named ? `[${named}]` : label}(${base}/${page}/${hash})`;
      }
      const asset = assetFor(repoPath);
      if (asset) return `${label}(${base}/${asset}${title})`;
      const kind = exists(repoPath);
      if (!kind) {
        unresolved.push(`${sourceRepoPath}: ${target}`);
        return whole;
      }
      return `${label}(${REPO_URL}/${kind === 'dir' ? 'tree' : 'blob'}/main/${repoPath}${hash}${title})`;
    }),
  );
  return { text, unresolved };
}

/** Slash commands named in prose (/system:new) are set as code, as everywhere else in the docs. */
export function codeCommands(text) {
  return mapProse(text, (seg) => seg.replace(/(^|[\s(])(\/[a-z]+:[a-z-]+)(?=[\s,.;:)]|$)/g, '$1`$2`'));
}

/** Pull "Usage: ..." out of a command description; returns { summary, usage }. */
export function splitDescription(description) {
  const i = description.indexOf('Usage:');
  if (i === -1) return { summary: description.trim(), usage: '' };
  return { summary: description.slice(0, i).trim().replace(/[ .]+$/, '.'), usage: description.slice(i + 6).trim() };
}

/**
 * A usage line as an inline-code table cell whose option groups ([--env K=V], <spec-id>) never break inside: the line
 * wraps between options only. Raw HTML, so the text is escaped here; pipes become &#124; to stay inside the cell,
 * hyphens &#45; so that typographic quotes do not turn --flag into an en dash.
 */
export function usageCell(usage) {
  const esc = (t) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/\|/g, '&#124;').replace(/\n/g, ' ').replace(/-/g, '&#45;');
  let out = '';
  let group = '';
  let depth = 0;
  for (const ch of usage) {
    if (ch === '[' || ch === '<') depth += 1;
    if (depth > 0) group += ch;
    else out += esc(ch);
    if ((ch === ']' || ch === '>') && depth > 0) {
      depth -= 1;
      if (depth === 0) {
        out += `<span class="nw">${esc(group)}</span>`;
        group = '';
      }
    }
  }
  return `<code>${out}${esc(group)}</code>`;
}

export function mdTableCell(s) {
  return String(s ?? '').replace(/\|/g, '\\|').replace(/\n/g, ' ');
}

/** Apply `fn` to the prose of a page; fenced code blocks stay verbatim. */
function mapOutsideFences(markdown, fn) {
  return markdown.split(/(^```[\s\S]*?^```[^\n]*$)/m).map((part, i) => (i % 2 === 1 ? part : fn(part))).join('');
}

const ALERTS = { NOTE: 'note', TIP: 'tip', WARNING: 'caution', CAUTION: 'danger' };

/** GitHub alerts (`> [!NOTE]` and the lines quoted after it) -> Starlight asides (`:::note` ... `:::`). */
export function alertsToAsides(markdown) {
  return mapOutsideFences(markdown, (seg) =>
    seg.replace(/^> \[!(NOTE|TIP|WARNING|CAUTION)\][ \t]*\n((?:>.*(?:\n|$))*)/gm, (_, kind, body) => {
      const inner = body.split('\n').map((l) => l.replace(/^> ?/, '')).join('\n').replace(/\n+$/, '');
      return `:::${ALERTS[kind]}\n${inner}\n:::\n`;
    }));
}

/** Escape what MDX would read as JSX or an expression; inline code stays verbatim. */
function escapeMdxProse(seg) {
  return seg
    .split(/(`[^`\n]*`)/)
    .map((s, i) => {
      if (i % 2 === 1) return s;
      return s
        .replace(/<(https?:\/\/[^>\s]+)>/g, '[$1]($1)')
        .replace(/[{}]/g, (c) => `\\${c}`)
        .replace(/</g, '&lt;');
    })
    .join('');
}

/**
 * Markdown with `<!-- steps -->` and `<!-- tabs -->` regions -> MDX with Starlight `<Steps>`, `<Tabs>` and `<TabItem>`.
 * Other HTML comments become MDX comments (so `<!-- sample: ... -->` markers stay visible to the remark plugin),
 * and `{`, `}` and `<` in prose are escaped. Fenced code and inline code stay verbatim.
 */
export function regionsToMdx(markdown) {
  const used = new Set();
  let tabOpen = false;
  const slots = [];
  const slot = (s) => {
    slots.push(s);
    return `\u0000${slots.length - 1}\u0000`;
  };
  const body = mapOutsideFences(markdown, (seg) => {
    const marked = seg.replace(/<!--([\s\S]*?)-->/g, (_, raw) => {
      const c = raw.trim();
      if (c === 'steps') { used.add('Steps'); return slot('\n<Steps>\n\n'); }
      if (c === '/steps') return slot('\n</Steps>\n');
      if (c === 'tabs') { used.add('Tabs'); return slot('\n<Tabs>\n'); }
      if (c === '/tabs') { const close = tabOpen ? '\n</TabItem>' : ''; tabOpen = false; return slot(`${close}\n</Tabs>\n`); }
      const tab = c.match(/^tab:\s*(.+)$/);
      if (tab) {
        used.add('TabItem');
        const close = tabOpen ? '\n</TabItem>\n' : '';
        tabOpen = true;
        return slot(`${close}\n<TabItem label=${JSON.stringify(tab[1].trim())}>\n`);
      }
      return slot(`{/* ${c.replace(/\*\//g, '* /')} */}`);
    });
    return escapeMdxProse(marked);
  }).replace(/\u0000(\d+)\u0000/g, (_, n) => slots[Number(n)]);
  const names = ['Steps', 'Tabs', 'TabItem'].filter((n) => used.has(n));
  const imports = names.length ? `import { ${names.join(', ')} } from '@astrojs/starlight/components';\n\n` : '';
  return imports + body;
}

/**
 * Reader text without spec numbers: `(spec 120)`, `spec 119: …`, `specs 119 and 121`, `since spec 119` and `AC-119.3` go,
 * with the separators and the parentheses they leave empty. Whitespace elsewhere stays as it is (code blocks keep their columns).
 */
export function plainText(s) {
  const nums = String.raw`\d+(?:(?:,|[ \t]+and)[ \t]*\d+)*`;
  return String(s)
    .replace(new RegExp(String.raw`\bspecs?[ \t]+${nums}[ \t]+\((ADR-\d+)\)[ \t]*:`, 'gi'), '$1:')
    .replace(new RegExp(String.raw`\bspecs?[ \t]+${nums}[ \t]+adds\b`, 'gi'), 'This adds')
    .replace(new RegExp(String.raw`[ \t]*\([ \t]*specs?[ \t]+${nums}[ \t]*\)`, 'g'), '')
    .replace(new RegExp(String.raw`\([ \t]*specs?[ \t]+${nums}[ \t]*:[ \t]*`, 'g'), '(')
    .replace(new RegExp(String.raw`[ \t]*\bsince[ \t]+specs?[ \t]+${nums}\b`, 'g'), '')
    .replace(new RegExp(String.raw`\bspecs?[ \t]+${nums}[ \t]*:[ \t]*`, 'g'), '')
    .replace(new RegExp(String.raw`[ \t]*\bspecs?[ \t]+${nums}\b`, 'g'), '')
    .replace(/(?:[;,][ \t]*)?(?:see[ \t]+)?\(?\bAC-\d+\.\d+\)?/g, '')
    .replace(/\([ \t]*\)/g, '');
}

/** The strings of a `NAME = [...]` list of a Python source; `*OTHER` spreads are resolved. */
export function pyList(source, name) {
  const m = source.match(new RegExp(`^${name} = \\[([\\s\\S]*?)\\]`, 'm'));
  if (!m) throw new Error(`${name} not found in render.py`);
  return [...m[1].matchAll(/\*(\w+)|"([^"]+)"/g)].flatMap((t) => (t[1] ? pyList(source, t[1]) : [t[2]]));
}

const PLACEHOLDER = (parent) => {
  if (parent === 'environments') return '<env>';
  if (parent === 'components') return '<component>';
  if (parent === 'resources') return '<resource>';
  if (parent === 'apis') return '<api>';
  if (parent.endsWith('.instances')) return '<env>';
  return null;
};

const splitComment = (s) => {
  const m = s.match(/^(.*?)(?:\s+#\s?(.*))?$/);
  return { value: m[1].trim(), comment: (m[2] ?? '').trim() };
};

/**
 * The example of system.yaml in the renderer's docstring -> entries { path, code, comment }. The path of each line comes
 * from its indentation (keys of environments, components, resources, apis and instances are <env>, <component>,
 * <resource>, <api>); a commented block (`# scale (…)`, `# environments.<env>.autonomy (…)`) belongs to the path it names.
 */
export function keyPaths(lines) {
  const entries = [];
  const stack = [];
  let last = '';
  let ctx = null;
  const add = (path, code, comment) => {
    const c = plainText(comment).trim();
    if (!code && !c) return;
    entries.push({ path, code, comment: c });
    last = path;
  };
  const parentAt = (indent) => [...stack].reverse().find((e) => e.indent < indent)?.path ?? '';
  for (const raw of lines) {
    if (!raw.trim()) {
      ctx = null;
      continue;
    }
    const indent = raw.length - raw.trimStart().length;
    const t = raw.trim();
    if (t.startsWith('#')) {
      const body = t.slice(1);
      const text = body.trim();
      const bodyIndent = body.length - body.trimStart().length;
      let m;
      if (indent > 12) {
        add(last, '', text);
      } else if (ctx && bodyIndent >= 3 && (m = text.match(/^([A-Za-z]\w*):(?:\s|$)/))) {
        const key = m[1];
        const path = key === ctx.leaf ? ctx.path : ctx.dotted ? `${ctx.path}.${key}` : `${ctx.parent}.${key}`;
        const { value, comment } = splitComment(text);
        add(path, value, comment);
      } else if (ctx && bodyIndent >= 3) {
        add(ctx.path, '', text);
      } else if ((m = text.match(/^([A-Za-z][\w.<>-]*) \((.*)$/))) {
        const dotted = m[1].includes('.');
        const parent = dotted ? '' : parentAt(indent);
        const path = dotted ? m[1] : `${parent}.${m[1]}`;
        ctx = { path, parent, dotted, leaf: path.split('.').pop() };
        const rest = text.slice(m[1].length).trim();
        const close = rest.indexOf(')');
        const inner = plainText(`(${rest.slice(1, close)})`).replace(/^\(|\)$/g, '').trim();
        const tail = rest.slice(close + 1).replace(/^:\s*/, '');
        const joined = [inner, tail].filter(Boolean).join(': ');
        add(path, '', joined.charAt(0).toUpperCase() + joined.slice(1));
      } else if ((m = text.match(/^([a-z]+(?:\.[\w<>-]+)+):\s*(.*)$/))) {
        const { value, comment } = splitComment(m[2]);
        add(m[1].replace('<c>', '<component>'), `${m[1].split('.').pop()}: ${value}`, comment);
        ctx = null;
      } else {
        add(ctx ? ctx.path : last, '', text);
      }
      continue;
    }
    ctx = null;
    while (stack.length && stack[stack.length - 1].indent >= indent) stack.pop();
    const parent = stack.length ? stack[stack.length - 1].path : '';
    if (t.startsWith('- ')) {
      const { value, comment } = splitComment(t);
      add(parent, value, comment);
      continue;
    }
    const m = t.match(/^([A-Za-z][\w-]*):\s*(.*)$/);
    if (!m) continue;
    const seg = PLACEHOLDER(parent) ?? m[1];
    const path = parent ? `${parent}.${seg}` : seg;
    stack.push({ indent, path });
    const { value, comment } = splitComment(m[2]);
    const bare = seg !== m[1] && (value === '' || value === '{}');
    add(path, bare ? '' : value ? `${m[1]}: ${value}` : `${m[1]}:`, comment);
  }
  return entries;
}

/** The latest released version: the first `## [x.y.z]` heading of the changelog, or null. */
export function latestRelease(changelog) {
  return changelog.match(/^## \[(\d+\.\d+\.\d+)\]/m)?.[1] ?? null;
}
