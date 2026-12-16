// Renders docs/BACKLOG.md from backlog.mjs.  Usage: node scripts/github/render-backlog.mjs
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { ITEMS, MILESTONES } from "./backlog.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const titleOf = Object.fromEntries(ITEMS.map((i) => [i.key, i.title]));

let md = `# CrowdComic Backlog\n\n> Generated from \`scripts/github/backlog.mjs\`, so edit that file, not this one. ` +
  `Each item becomes a GitHub issue (see \`scripts/github/create-issues.mjs\`).\n\n` +
  `**${ITEMS.filter((i) => i.milestone).length} MVP items · ${ITEMS.filter((i) => !i.milestone).length} future items**\n`;

const groups = [...MILESTONES.map((m) => m.title), null];
for (const g of groups) {
  const items = ITEMS.filter((i) => i.milestone === g);
  const m = MILESTONES.find((x) => x.title === g);
  md += `\n## ${g ?? "Future (post-MVP)"}\n\n${m ? `_${m.description}_\n\n` : ""}`;
  md += `| Key | Title | Labels | Depends on |\n|---|---|---|---|\n`;
  for (const i of items) {
    const deps = (i.deps ?? []).map((d) => `${d}`).join(", ");
    md += `| ${i.key} | ${i.title} | ${i.labels.filter((l) => !["mvp", "future"].includes(l)).join(", ")} | ${deps} |\n`;
  }
}
for (const i of ITEMS) for (const d of i.deps ?? []) if (!titleOf[d]) throw new Error(`${i.key} depends on unknown ${d}`);

writeFileSync(path.join(root, "docs/BACKLOG.md"), md);
console.log(`Wrote docs/BACKLOG.md (${ITEMS.length} items)`);
