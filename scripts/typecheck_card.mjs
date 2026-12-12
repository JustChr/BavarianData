// Type-check the dashboard card: `npm run typecheck` (CI's unit-test job runs it).
//
// Two levels, both read-only (tsc --noEmit; the card stays plain JavaScript):
//
// 1. tsconfig.json as it stands must report no error at all.
// 2. Strict mode is a ratchet. Its errors are counted per file against
//    types/strict-baseline.json: a file may not gain one, and when a file
//    loses some, `npm run typecheck -- --update` writes the lower count down
//    so it cannot creep back. The goal is an empty baseline, and then
//    `"strict": true` in tsconfig.json.

import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const baselineFile = path.join(root, "types", "strict-baseline.json");
const update = process.argv.includes("--update");
const tscBin = path.join(root, "node_modules", "typescript", "bin", "tsc");

function tsc(...extra) {
  // TypeScript's own entry point, run by this Node: no shell, no npx lookup.
  const run = spawnSync(process.execPath, [tscBin, "-p", "tsconfig.json", "--pretty", "false", ...extra], {
    cwd: root,
    encoding: "utf8",
  });
  if (run.error) throw run.error;
  const lines = `${run.stdout}${run.stderr}`.split(/\r?\n/).filter((line) => /error TS\d+/.test(line));
  if (run.status !== 0 && !lines.length) {
    throw new Error(`tsc failed without reporting an error:\n${run.stdout}${run.stderr}`);
  }
  return lines;
}

function perFile(lines) {
  const counts = {};
  for (const line of lines) {
    const file = path.basename(line.split("(")[0]);
    counts[file] = (counts[file] || 0) + 1;
  }
  return Object.fromEntries(Object.entries(counts).sort(([a], [b]) => a.localeCompare(b)));
}

const plain = tsc();
if (plain.length) {
  console.error(plain.join("\n"));
  console.error(`\n✗ ${plain.length} type error(s) in the card (tsconfig.json).`);
  process.exit(1);
}
console.log("✓ card: no type errors");

const now = perFile(tsc("--strict"));
const baseline = JSON.parse(readFileSync(baselineFile, "utf8"));
const total = (counts) => Object.values(counts).reduce((sum, n) => sum + n, 0);

const worse = Object.entries(now).filter(([file, n]) => n > (baseline[file] || 0));
if (worse.length) {
  for (const [file, n] of worse) console.error(`✗ ${file}: ${n} strict-mode errors, baseline ${baseline[file] || 0}`);
  console.error("\nA change added strict-mode type errors. Type what you added (JSDoc), rather than raising the baseline.");
  console.error("To see them: npx tsc -p tsconfig.json --strict");
  process.exit(1);
}

const better = Object.keys({ ...baseline, ...now }).filter((file) => (now[file] || 0) < baseline[file]);
if (better.length && update) {
  writeFileSync(baselineFile, `${JSON.stringify(now, null, 2)}\n`);
  console.log(`✓ strict mode: baseline lowered to ${total(now)}`);
} else if (better.length) {
  console.error(`✗ strict mode: ${better.join(", ")} improved; run \`npm run typecheck -- --update\` to lock it in`);
  process.exit(1);
} else {
  console.log(`✓ strict mode: ${total(now)} errors left, none new (types/strict-baseline.json)`);
}
