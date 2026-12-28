// WCAG 2.x contrast of the theme's colour settings (spec 225, AC-225.11). Pure functions, unit-tested.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

function channel(v) {
  const c = v / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex) {
  const h = hex.replace('#', '');
  const full = h.length === 3 ? [...h].map((c) => c + c).join('') : h;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** Contrast ratio of two hex colours, 1 to 21. */
export function ratio(fg, bg) {
  const [a, b] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}

const VARS = ['--sl-color-bg', '--sl-color-text', '--sl-color-white', '--sl-color-text-accent', '--code-fg', '--code-bg', '--sl-color-bg-inline-code'];
const HEX = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/;

function blocks(css, selectorRe) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  for (let m; (m = re.exec(css)); ) {
    if (selectorRe.test(m[1].trim())) out.push(m[2]);
  }
  return out;
}

function readVars(css, theme, selectorRe) {
  const vars = {};
  for (const body of blocks(css, selectorRe)) {
    for (const m of body.matchAll(/(--[\w-]+)\s*:\s*([^;}]+)/g)) vars[m[1]] = m[2].trim();
  }
  for (const name of VARS) {
    if (!(name in vars)) throw new Error(`${theme} theme: ${name} is missing in custom.css`);
    if (!HEX.test(vars[name])) throw new Error(`${theme} theme: ${name} must be a literal hex value, found '${vars[name]}'`);
  }
  return vars;
}

/** The colour pairs the theme must keep readable: [{theme, name, fg, bg, min}], five per theme. */
export function themePairs(css) {
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const dark = readVars(clean, 'dark', /^:root$/);
  const light = { ...dark, ...{} };
  const lightOwn = readVars(clean, 'light', /^:root\[data-theme=['"]?light['"]?\]$/);
  Object.assign(light, lightOwn);
  const pairs = [];
  for (const [theme, v] of [['dark', dark], ['light', light]]) {
    pairs.push(
      { theme, name: 'text', fg: v['--sl-color-text'], bg: v['--sl-color-bg'], min: 4.5 },
      { theme, name: 'link', fg: v['--sl-color-text-accent'], bg: v['--sl-color-bg'], min: 4.5 },
      { theme, name: 'inline-code', fg: v['--sl-color-text'], bg: v['--sl-color-bg-inline-code'], min: 4.5 },
      { theme, name: 'code', fg: v['--code-fg'], bg: v['--code-bg'], min: 4.5 },
      { theme, name: 'heading', fg: v['--sl-color-white'], bg: v['--sl-color-bg'], min: 3 },
    );
  }
  return pairs;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const file = process.argv[2] ?? fileURLToPath(new URL('../src/styles/custom.css', import.meta.url));
  try {
    const bad = themePairs(readFileSync(file, 'utf8'))
      .map((p) => ({ ...p, ratio: ratio(p.fg, p.bg) }))
      .filter((p) => p.ratio < p.min);
    for (const p of bad) console.log(`${p.theme} ${p.name}: ${p.fg} on ${p.bg} is ${p.ratio.toFixed(2)}, needs ${p.min}`);
    process.exit(bad.length ? 1 : 0);
  } catch (e) {
    console.error(e.message);
    process.exit(1);
  }
}
