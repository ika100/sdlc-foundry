// Platform-owned (spec 277): the verdict of `devbox run audit` from pnpm audit's JSON report.
//   node scripts/audit-verdict.mjs <report.json> <accepted-ids-file>
// Gating severities: high and critical. An advisory is accepted when its GHSA id or one of its CVEs is in the ids file.
import { readFileSync } from "node:fs";

const [report, idsFile] = process.argv.slice(2);
const fail = (reason) => {
  console.log(`audit: pnpm audit failed: ${reason}`);
  process.exit(1);
};

let data;
try {
  data = JSON.parse(readFileSync(report, "utf8"));
} catch (e) {
  fail(e instanceof Error ? e.message : String(e));
}
if (!data || typeof data.advisories !== "object" || data.advisories === null || Array.isArray(data.advisories)) {
  fail(data && data.error ? String(data.error.message ?? data.error) : "the report has no advisories object");
}

let accepted = new Set();
try {
  accepted = new Set(readFileSync(idsFile, "utf8").split("\n").map((s) => s.trim()).filter(Boolean));
} catch {
  // no list: nothing is accepted
}

const gating = new Set(["high", "critical"]);
let open = 0;
for (const adv of Object.values(data.advisories)) {
  if (!adv || !gating.has(adv.severity)) continue;
  const ids = [adv.github_advisory_id, ...(Array.isArray(adv.cves) ? adv.cves : [])].filter(Boolean);
  if (ids.some((id) => accepted.has(id))) continue;
  open += 1;
  const versions = [...new Set((adv.findings ?? []).map((f) => f.version).filter(Boolean))].join(",");
  const id = adv.github_advisory_id || ids[0] || String(adv.id);
  console.log(`FINDING: ${id} ${adv.module_name}@${versions} (${adv.severity}): ${adv.title}; accept with: ${id}`);
}

if (open > 0) {
  console.log(
    `audit: ${open} finding(s) not accepted; to accept one after a review, add its id to .trivyignore.yaml (statement, expired_at at most 30 days ahead)`,
  );
  process.exit(1);
}
console.log("audit: no finding outside the accepted list");
