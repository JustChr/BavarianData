// Accessibility audit of the dashboard card: axe-core over every golden render.
//
// tests/test_card_snapshots.py pins a render of every card view for every
// drivetrain; this reads those renders back out of its snapshot file and runs
// axe-core on each, in jsdom. So a new view is audited the moment its snapshot
// exists, and a change that breaks one fails here as well as in the diff.
//
// Two rules are off because jsdom cannot judge them, not because they don't
// matter: colour contrast needs real layout and styles (Home Assistant's theme
// sets the colours), and "region" asks a whole page for landmarks, where the
// card is one part of a dashboard.
//
//   node scripts/a11y_card.mjs        (tests/test_card_a11y.py runs it)

import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "package.json"));
const { JSDOM } = require("jsdom");
const axeSource = readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");

const OFF = { "color-contrast": { enabled: false }, region: { enabled: false } };

const amber = readFileSync(path.join(root, "tests", "__snapshots__", "test_card_snapshots.ambr"), "utf8").replace(
  /\r\n/g,
  "\n"
);
// Each snapshot: "# name: <test>", then the render indented two spaces between ''' lines.
const renders = [...amber.matchAll(/^# name: (.+)\n {2}'''\n([\s\S]*?)\n {2}'''/gm)].map((m) => ({
  name: m[1],
  html: m[2].replace(/^ {2}/gm, ""),
}));
if (renders.length < 50) {
  console.error(`✗ found only ${renders.length} card renders; did the snapshot file's format change?`);
  process.exit(1);
}

let failures = 0;
for (const { name, html } of renders) {
  const page = `<!doctype html><html lang="en"><head><title>card</title></head><body><main>${html}</main></body></html>`;
  const dom = new JSDOM(page, { runScripts: "outside-only" });
  dom.window.eval(axeSource);
  const result = await dom.window.axe.run(dom.window.document, { rules: OFF });
  for (const violation of result.violations) {
    for (const node of violation.nodes) {
      failures += 1;
      console.error(`✗ ${name}: ${violation.id} (${violation.help})\n    ${node.html.slice(0, 200)}`);
    }
  }
  dom.window.close();
}
if (failures) {
  console.error(`\n${failures} accessibility problem(s) in the card's renders. https://dequeuniversity.com/rules/axe/`);
  process.exit(1);
}
console.log(`✓ ${renders.length} card renders, no accessibility problems axe can see`);
