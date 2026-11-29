// Diagrams are committed SVGs under docs/img/diagrams/ and inlined at build time (spec 225, ADR-137), so they
// take the page's colours (the SVGs use CSS variables) and need no second request. A Sätteri hast plugin:
// Astro 7 renders Markdown on Sätteri, which has no rehypePlugins.
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const DIAGRAM = /\/img\/diagrams\/([a-z0-9][a-z0-9-]*)\.svg$/;
// the build runs with cwd site/; the diagrams live in docs/ at the repository root
const DIR = resolve(process.cwd(), process.cwd().endsWith('site') ? '..' : '.', 'docs', 'img', 'diagrams');

const escapeHtml = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** The inline SVG for one diagram: prolog stripped, role, aria-label and title from the alt text. Throws on a bad file. */
export function inlineDiagram(name, alt, dir = DIR) {
  const file = resolve(dir, `${name}.svg`);
  if (!existsSync(file)) throw new Error(`diagram ${name}.svg does not exist in docs/img/diagrams/`);
  const svg = readFileSync(file, 'utf8')
    .replace(/^﻿/, '')
    .replace(/<\?xml[\s\S]*?\?>/g, '')
    .replace(/<!DOCTYPE[\s\S]*?>/gi, '')
    .trim();
  if (/<script[\s>]/i.test(svg)) throw new Error(`diagram ${name}.svg contains a <script>`);
  if (/(?:href|src)\s*=\s*["']\s*(?:https?:)?\/\//i.test(svg) || /url\(\s*["']?\s*(?:https?:)?\/\//i.test(svg) || /@import/i.test(svg)) {
    throw new Error(`diagram ${name}.svg references an external resource`);
  }
  const open = /^<svg\b[^>]*>/i.exec(svg);
  if (!open) throw new Error(`diagram ${name}.svg is not an <svg> document`);
  const attrs = open[0].slice(4, -1).replace(/\s(?:role|aria-label)\s*=\s*("[^"]*"|'[^']*')/gi, '');
  const rest = svg.slice(open[0].length).replace(/<title>[\s\S]*?<\/title>/i, '');
  const a = escapeHtml(alt);
  return `<svg role="img" aria-label="${a}"${attrs}><title>${a}</title>${rest}`;
}

export const satteriInlineDiagrams = {
  name: 'inline-diagrams',
  element: {
    filter: ['img'],
    visit(node) {
      const src = node.properties?.src;
      const m = typeof src === 'string' ? DIAGRAM.exec(src) : null;
      if (!m) return;
      return { type: 'raw', value: inlineDiagram(m[1], String(node.properties?.alt ?? '')) };
    },
  },
};
