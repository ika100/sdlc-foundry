// Writes site/src/data/measured.json from the tables of docs/PERFORMANCE.md and the test collection count (spec 260), so
// no page types a run figure by hand. Under CI an unreadable test count fails the build; elsewhere it falls back to
// counting `def test_` lines with a warning.
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { measuredData } from './measured.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

function collectedCount() {
  const run = spawnSync('uv', ['run', '--with-requirements', 'requirements-test.txt', 'pytest', '--collect-only', '-q', 'tests/cplat'], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 600_000,
    maxBuffer: 256 * 1024 * 1024, // `-q` lists every test id: over the 1 MB default the child is killed before the count line
  });
  const text = `${run.stdout ?? ''}\n${run.stderr ?? ''}`;
  const m = /(\d+) tests? collected/.exec(text);
  if (!m) console.error(`generate-measured: pytest exit ${run.status}; last output:\n${text.trim().split('\n').slice(-15).join('\n')}`);
  return m ? Number(m[1]) : null;
}

function countedDefs(dir) {
  let n = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) n += countedDefs(p);
    else if (entry.name.endsWith('.py')) n += (fs.readFileSync(p, 'utf8').match(/^\s*(?:async\s+)?def test_/gm) ?? []).length;
  }
  return n;
}

let count = collectedCount();
if (count === null) {
  if (process.env.CI) {
    console.error('generate-measured: the test count could not be read from `pytest --collect-only` (CI is set)');
    process.exit(1);
  }
  count = countedDefs(path.join(ROOT, 'tests'));
  console.warn(`generate-measured: pytest --collect-only did not report a count; counted ${count} "def test_" lines instead`);
}

const markdown = fs.readFileSync(path.join(ROOT, 'docs', 'PERFORMANCE.md'), 'utf8');
const data = measuredData(markdown, count);
if (!data.latest) {
  console.error('generate-measured: no journey found in docs/PERFORMANCE.md');
  process.exit(1);
}
const out = path.join(ROOT, 'site', 'src', 'data');
fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(path.join(out, 'measured.json'), `${JSON.stringify(data, null, 2)}\n`);
console.log(`measured.json: ${data.journeys.length} journeys, latest ${data.latest.journey}, ${data.tests.count} tests`);
