import assert from 'node:assert/strict';
import test from 'node:test';
import { change, firstUnattended, format, journeys, latest, lookup, measuredData, parseTables } from '../scripts/measured.mjs';

// An excerpt of docs/PERFORMANCE.md: the sections and column names the parser reads.
const RECORD = `# Performance

## The journeys

| # | Date | Platform | Demo repos | Driven by | Recording |
|---|---|---|---|---|---|
| 1 | 2026-11-05 | 5.8.0 | \`a-*\` | a person | parts 1–3 |
| 3 | 2026-11-05/06 | 5.10.0 | \`b-*\` | unattended: Claude Code typed the sentences | one cast |
| 7 | 2026-01-01 | 5.1.0 for cplat, and more | \`x7-*\` | unattended | none |
| 8 | 2026-01-02 | 5.2.0 | \`x8-*\` | unattended | none |
| 9 | 2026-01-03 | 5.3.0 | \`x9-*\` | unattended | none |

## Time

| # | Part 1 (budget 20) | Part 2 (budget 30) | Part 3 (budget 10) | Journey working (budget 60) | Wall clock |
|---|---|---|---|---|---|
| 1 | ≈ 100 | ≈ 62 | ≈ 80 | ≈ 240 | 405 |
| 3 | 70 | 102 | 81 | 256 | 256 |
| 7 | 10 | 30 | 50 | ≈ 90 | 95 |
| 8 | 10 | 10 | 10 | not comparable: 205 | 205 |
| 9 | 10 | 20 | 40 | 70 | 70 |

**Where the wall clock went**:

| # | A person | Waiting, no agent working | Agents working | Subagents |
|---|---|---|---|---|
| 7 | 4 (4 % of 90): answers | 38 (42 %): CI 14 | 48 (54 %): model | 28 |
| 9 | 2 | 20 (28 %) | 48 (69 %) | 3 |

## Tokens

| # | Total | Cache reads |
|---|---|---|
| 3 | 90.5 M | 88.3 M |
| 7 | 30.5 M (detail 1.0) | 20 M |
| 9 | 12 M | 8 M |

**Cost** at API list prices

| # | Cost (USD) |
|---|---|
| 7 | 20.10 |

## A person's involvement

| # | Inputs typed | Questions answered | Stops for a platform defect | Minutes of a person (decisions only) |
|---|---|---|---|---|
| 3 | 13 | 17, all with the suggested answer | 3 | 5 |
| 7 | 12 | 7 in 6 rounds | 0 | 5 |
| 9 | 12 | 3 | 0 | – |

## Quality

| # | Platform defects found | Acceptance criteria | Smoke at the end | Prod check | Restore drill |
|---|---|---|---|---|---|
| 3 | 15, filed as #494 | 68 in 4 specs | green | a warning | passed |
| 7 | 2 | 30 in 3 specs | green | clean | passed |
| 9 | 0 | 10 | green | clean | passed |
`;

const tables = parseTables(RECORD);

test('tables are keyed by section and keep their header and rows', () => {
  assert.deepEqual(Object.keys(tables), ['The journeys', 'Time', 'Tokens', "A person's involvement", 'Quality']);
  assert.equal(tables.Time.length, 2, 'the wall clock table is the second table of its section');
  assert.equal(tables.Time[0].rows.length, 5);
  assert.equal(tables.Tokens[1].header[1], 'Cost (USD)');
});

test('a journey takes the first number of each cell, ≈ dropped, and skips a row that starts with text', () => {
  const list = journeys(tables);
  assert.deepEqual(list.map((j) => j.journey), [1, 3, 7, 9], 'journey 8 is "not comparable"');
  const seven = list.find((j) => j.journey === 7);
  assert.deepEqual(seven, { journey: 7, minutes: 90, personMinutes: 5, tokensM: 30.5, costUsd: 20.1, criteria: 30, defects: 2 });
});

test('a missing cost or value is null', () => {
  const nine = journeys(tables).find((j) => j.journey === 9);
  assert.equal(nine.costUsd, null);
  assert.equal(nine.personMinutes, null);
  assert.equal(journeys(tables).find((j) => j.journey === 1).tokensM, null, 'a journey without a token row');
});

test('the latest journey is the highest number and carries its detail', () => {
  const lat = latest(tables);
  assert.equal(lat.journey, 9);
  assert.deepEqual(lat.parts, [10, 20, 40]);
  assert.equal(lat.date, '2026-01-03');
  assert.equal(lat.platform, '5.3.0');
  assert.equal(lat.waitingPercent, 28);
  assert.equal(lat.agentsPercent, 69);
  assert.equal(lat.questions, 3);
  assert.equal(lat.smoke, 'green');
  const seven = latest(tables, journeys(tables).filter((j) => j.journey === 7));
  assert.equal(seven.platform, '5.1.0');
  assert.equal(seven.waitingPercent, 42);
  assert.equal(seven.questions, 7);
});

test('the first unattended journey is the first row driven by "unattended"', () => {
  assert.deepEqual(firstUnattended(tables), { journey: 3, minutes: 256, tokensM: 90.5, defects: 15 });
});

test('the change is the latest against the first unattended journey in percent', () => {
  const first = firstUnattended(tables);
  assert.deepEqual(change(latest(tables), first), { minutesPercent: -73, tokensPercent: -87 });
});

test('measuredData joins everything with the test count', () => {
  const data = measuredData(RECORD, 11873);
  assert.equal(data.latest.journey, 9);
  assert.deepEqual(data.tests, { count: 11873, atLeast: 11000 });
});

test('formats follow the key; null is a dash; an unknown key throws', () => {
  const data = measuredData(RECORD, 11873);
  assert.equal(format('tests.count', lookup(data, 'tests.count')), '11,873');
  assert.equal(format('latest.tokensM', 12), '12.0 M');
  assert.equal(format('latest.costUsd', 12.93), 'USD 12.93');
  assert.equal(format('change.tokensPercent', -75), '−75 %');
  assert.equal(format('latest.costUsd', lookup(data, 'latest.costUsd')), '–');
  assert.equal(lookup(data, 'latest.parts.1'), 20);
  assert.throws(() => lookup(data, 'latest.nope'), /unknown key/);
});
