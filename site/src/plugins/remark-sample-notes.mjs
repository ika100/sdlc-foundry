// Sample markers (spec 225): `<!-- sample: ... -->` in .md and `{/* sample: ... */}` in .mdx.
// A `manual` marker becomes a visible note above its block; every other marker is dropped.

const HTML_MARKER = /^\s*<!--\s*(sample(?:-system)?:?[\s\S]*?)\s*-->\s*$/;
const MDX_MARKER = /^\s*\/\*\s*(sample(?:-system)?:?[\s\S]*?)\s*\*\/\s*$/;

const escapeHtml = (s) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** The marker text of a node (`sample: fast`), or null when the node is not a sample marker. */
export function markerOf(node) {
  const re = node.type === 'html' ? HTML_MARKER : node.type === 'mdxFlowExpression' ? MDX_MARKER : null;
  const m = re && re.exec(node.value ?? '');
  return m ? m[1].trim() : null;
}

/** The replacement of a marker: a note node for `manual: <reason>`, null (drop) otherwise. */
export function noteFor(marker) {
  const m = /^sample:\s*manual:\s*(\S[\s\S]*)$/.exec(marker);
  if (!m) return null;
  return { type: 'html', value: `<p class="sample-manual">Not run automatically: ${escapeHtml(m[1].trim())}</p>` };
}

/** Pure transform: rewrites the marker nodes of a tree in place and returns it. */
export function transformSampleNotes(tree) {
  const walk = (node) => {
    if (!Array.isArray(node.children)) return;
    const out = [];
    for (const child of node.children) {
      const marker = markerOf(child);
      if (marker === null) {
        walk(child);
        out.push(child);
      } else {
        const note = noteFor(marker);
        if (note) out.push(note);
      }
    }
    node.children = out;
  };
  walk(tree);
  return tree;
}

/** The same transform as a Sätteri mdast plugin: Astro 7 runs Markdown on Sätteri, not on remark. */
const visit = (node, ctx) => {
  const marker = markerOf(node);
  if (marker === null) return;
  const note = noteFor(marker);
  if (note) ctx.replaceNode(node, note);
  else ctx.removeNode(node);
};
export const satteriSampleNotes = { name: 'sample-notes', html: visit, mdxFlowExpression: visit };

export default function remarkSampleNotes() {
  return (tree) => transformSampleNotes(tree);
}
