// Reads the measured figures out of docs/PERFORMANCE.md (spec 260): pure functions, no file or process access.
// Field rule: the first number of a cell, `≈` dropped; a row whose cell starts with text is skipped; a missing value is null.

const splitRow = (line) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split(/(?<!\\)\|/)
    .map((c) => c.trim());

/** The rows of each table whose header starts with `| # |`, keyed by the `##` section they sit in: `{ section: [table] }`,
 * a table being `{ header: string[], rows: string[][] }`. */
export function parseTables(markdown) {
  const tables = {};
  let section = '';
  let current = null;
  for (const line of markdown.split('\n')) {
    const heading = /^##\s+(.*?)\s*$/.exec(line);
    if (heading) {
      section = heading[1];
      current = null;
      continue;
    }
    if (!line.trim().startsWith('|')) {
      current = null;
      continue;
    }
    const cells = splitRow(line);
    if (!current) {
      if (cells[0] !== '#') continue;
      current = { header: cells, rows: [] };
      (tables[section] ??= []).push(current);
    } else if (!/^[-: |]+$/.test(line.trim())) {
      current.rows.push(cells);
    }
  }
  return tables;
}

/** The first number of a cell (`≈ 90` -> 90, `30.5 M (detail 1.0)` -> 30.5), or null. */
export function firstNumber(cell) {
  const m = /^[\s≈~]*(\d+(?:\.\d+)?)/.exec(cell ?? '');
  return m ? Number(m[1]) : null;
}

const numberAnywhere = (cell) => {
  const m = /(\d+(?:\.\d+)?)/.exec(cell ?? '');
  return m ? Number(m[1]) : null;
};

const journeyOf = (row) => (/^\d+$/.test(row[0] ?? '') ? Number(row[0]) : null);

const column = (table, fragment) => table.header.findIndex((h) => h.includes(fragment));

const findTable = (tables, section, fragment) =>
  (tables[section] ?? []).find((t) => column(t, fragment) >= 0) ?? null;

/** The cell of journey `n` in the first table of `section` that has a column containing `fragment`, or undefined. */
function cell(tables, section, fragment, n) {
  const table = findTable(tables, section, fragment);
  if (!table) return undefined;
  const row = table.rows.find((r) => journeyOf(r) === n);
  return row?.[column(table, fragment)];
}

const numberCell = (tables, section, fragment, n) => {
  const c = cell(tables, section, fragment, n);
  return c === undefined ? null : firstNumber(c);
};

/** Every journey whose `Journey working` cell starts with a number, oldest first. */
export function journeys(tables) {
  const time = findTable(tables, 'Time', 'Journey working');
  if (!time) return [];
  const at = column(time, 'Journey working');
  const out = [];
  for (const row of time.rows) {
    const n = journeyOf(row);
    const minutes = firstNumber(row[at]);
    if (n === null || minutes === null) continue;
    out.push({
      journey: n,
      minutes,
      personMinutes: numberCell(tables, "A person's involvement", 'Minutes of a person', n),
      tokensM: numberCell(tables, 'Tokens', 'Total', n),
      costUsd: numberCell(tables, 'Tokens', 'Cost (USD)', n),
      criteria: numberCell(tables, 'Quality', 'Acceptance criteria', n),
      defects: numberCell(tables, 'Quality', 'Platform defects found', n),
    });
  }
  return out.sort((a, b) => a.journey - b.journey);
}

const percentOf = (c) => {
  const m = /\((\d+)\s*%/.exec(c ?? '');
  return m ? Number(m[1]) : null;
};

/** The newest journey with the detail the latest-journey section shows. */
export function latest(tables, list = journeys(tables)) {
  if (list.length === 0) return null;
  const base = list.reduce((a, b) => (b.journey > a.journey ? b : a));
  const n = base.journey;
  const meta = (tables['The journeys']?.[0].rows ?? []).find((r) => journeyOf(r) === n) ?? [];
  const header = tables['The journeys']?.[0].header ?? [];
  const at = (name) => meta[header.findIndex((h) => h === name)] ?? '';
  const time = findTable(tables, 'Time', 'Journey working');
  const parts = [1, 2, 3].map((p) => (time ? firstNumber(time.rows.find((r) => journeyOf(r) === n)?.[column(time, `Part ${p}`)]) : null));
  return {
    ...base,
    date: /\d{4}-\d{2}-\d{2}/.exec(at('Date'))?.[0] ?? null,
    platform: /\d+\.\d+\.\d+/.exec(at('Platform'))?.[0] ?? null,
    parts,
    waitingPercent: percentOf(cell(tables, 'Time', 'Waiting, no agent working', n)),
    agentsPercent: percentOf(cell(tables, 'Time', 'Agents working', n)),
    questions: numberAnywhere(cell(tables, "A person's involvement", 'Questions answered', n)),
    smoke: cell(tables, 'Quality', 'Smoke at the end', n) ?? null,
    prodCheck: cell(tables, 'Quality', 'Prod check', n) ?? null,
    restoreDrill: cell(tables, 'Quality', 'Restore drill', n) ?? null,
  };
}

/** The first journey whose `Driven by` starts with "unattended": its time, tokens and defects. */
export function firstUnattended(tables, list = journeys(tables)) {
  const table = tables['The journeys']?.[0];
  if (!table) return null;
  const by = column(table, 'Driven by');
  const row = table.rows.find((r) => journeyOf(r) !== null && /^unattended/i.test(r[by] ?? ''));
  if (!row) return null;
  const j = list.find((x) => x.journey === journeyOf(row));
  return j ? { journey: j.journey, minutes: j.minutes, tokensM: j.tokensM, defects: j.defects } : null;
}

const pct = (now, before) => (now == null || before == null || before === 0 ? null : Math.round(((now - before) / before) * 100));

/** The change of the latest journey against the first unattended one, in percent. */
export function change(lat, first) {
  return {
    minutesPercent: pct(lat?.minutes, first?.minutes),
    tokensPercent: pct(lat?.tokensM, first?.tokensM),
  };
}

/** The test count and the round-down to a thousand the landing page states ("more than 11,000 tests"). */
export function testsOf(count) {
  return { count, atLeast: Math.floor(count / 1000) * 1000 };
}

/** Everything the site shows, from the text of the record and the test count. */
export function measuredData(markdown, testCount) {
  const tables = parseTables(markdown);
  const list = journeys(tables);
  const lat = latest(tables, list);
  const first = firstUnattended(tables, list);
  return {
    journeys: list,
    latest: lat,
    firstUnattended: first,
    change: change(lat, first),
    tests: testsOf(testCount),
  };
}

/** The value of a dotted key (`latest.costUsd`, `latest.parts.0`); an unknown key throws, so the build fails. */
export function lookup(data, key) {
  let value = data;
  for (const part of String(key).split('.')) {
    if (value === null || typeof value !== 'object' || !(part in value)) {
      throw new Error(`Measure: unknown key "${key}" (no "${part}" in the measured data)`);
    }
    value = value[part];
  }
  return value;
}

const thousands = (n) => String(Math.trunc(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ',');

/** A value as the pages print it: `22.8 M`, `USD 12.93`, `−75 %`, `11,873`, and `–` for null. */
export function format(key, value) {
  if (value === null) return '–';
  if (typeof value !== 'number') return String(value);
  const name = String(key).split('.').pop();
  if (name === 'tokensM') return `${value.toFixed(1)} M`;
  if (name === 'costUsd') return `USD ${value.toFixed(2)}`;
  if (name.endsWith('Percent')) return `${value < 0 ? '−' : ''}${Math.abs(value)} %`;
  return Number.isInteger(value) ? thousands(value) : String(value);
}
