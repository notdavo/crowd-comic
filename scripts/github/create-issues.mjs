// Creates labels, milestones, issues and a GitHub Project (v2) board from backlog.mjs.
// Idempotent: existing labels are updated, existing milestones/issues (matched by title) are reused.
//
// Usage:
//   node scripts/github/create-issues.mjs --repo OWNER/NAME [--project "CrowdComic MVP"] [--dry-run]
// Requires: gh authenticated with scopes repo + project  (gh auth refresh -s project)
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { ITEMS, LABELS, MILESTONES } from "./backlog.mjs";

const args = Object.fromEntries(
  process.argv.slice(2).reduce((acc, a, i, arr) => {
    if (a.startsWith("--")) acc.push([a.slice(2), arr[i + 1] && !arr[i + 1].startsWith("--") ? arr[i + 1] : true]);
    return acc;
  }, []),
);
const REPO = args.repo;
const PROJECT_TITLE = args.project ?? "CrowdComic MVP";
const DRY = Boolean(args["dry-run"]);
if (!REPO || !REPO.includes("/")) throw new Error("--repo OWNER/NAME is required");
const OWNER = REPO.split("/")[0];
const ARCH_URL = `https://github.com/${REPO}/blob/main/docs/ARCHITECTURE.md`;

const gh = (argv, { json = false } = {}) => {
  if (DRY && !["list", "view"].some((v) => argv.includes(v)) && !(argv[0] === "api" && !argv.includes("-X"))) {
    console.log("[dry-run] gh", argv.join(" ").slice(0, 160));
    return json ? {} : "";
  }
  const out = execFileSync("gh", argv, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  return json ? JSON.parse(out || "null") : out.trim();
};

const tmp = mkdtempSync(path.join(tmpdir(), "cc-issues-"));
try {
  // 1. Labels
  for (const l of LABELS) {
    gh(["label", "create", l.name, "-R", REPO, "--color", l.color, "--description", l.description, "--force"]);
  }
  console.log(`✓ ${LABELS.length} labels`);

  // 2. Milestones
  const existingMs = DRY ? [] : gh(["api", `repos/${REPO}/milestones?state=all&per_page=100`], { json: true });
  for (const m of MILESTONES) {
    if (existingMs.some((e) => e.title === m.title)) continue;
    gh(["api", "-X", "POST", `repos/${REPO}/milestones`, "-f", `title=${m.title}`, "-f", `description=${m.description}`]);
  }
  console.log(`✓ ${MILESTONES.length} milestones`);

  // 3. Issues (in order, so dependencies already have numbers)
  const existing = DRY ? [] : gh(["issue", "list", "-R", REPO, "--state", "all", "--limit", "1000", "--json", "number,title,url"], { json: true });
  const map = {}; // key -> {number, url}
  let n = 1000;
  // topological order: dependencies first, otherwise keep backlog order
  const ordered = [], seen = new Set();
  const visit = (it) => {
    if (seen.has(it.key)) return;
    seen.add(it.key);
    for (const d of it.deps ?? []) visit(ITEMS.find((x) => x.key === d) ?? (() => { throw new Error(`unknown dep ${d}`); })());
    ordered.push(it);
  };
  ITEMS.forEach(visit);
  for (const item of ordered) {
    const found = existing.find((e) => e.title === item.title);
    if (found) { map[item.key] = { number: found.number, url: found.url }; continue; }
    const deps = (item.deps ?? []).map((d) => {
      if (!map[d]) throw new Error(`${item.key}: dependency ${d} not created yet (order backlog.mjs)`);
      return `#${map[d].number}`;
    });
    const body = (deps.length ? `**Depends on:** ${deps.join(", ")}\n\n` : "") +
      item.body.replaceAll("{{ARCH_URL}}", ARCH_URL) + `\n\n<sub>backlog key: \`${item.key}\`</sub>`;
    const file = path.join(tmp, `${item.key}.md`);
    writeFileSync(file, body);
    const argv = ["issue", "create", "-R", REPO, "--title", item.title, "--body-file", file];
    for (const l of item.labels) argv.push("--label", l);
    if (item.milestone) argv.push("--milestone", item.milestone);
    const url = gh(argv);
    const number = DRY ? n++ : Number(url.split("/").pop());
    map[item.key] = { number, url };
    console.log(`  #${number} ${item.title}`);
  }
  console.log(`✓ ${ITEMS.length} issues`);

  // 4. Project board
  const projects = DRY ? { projects: [] } : gh(["project", "list", "--owner", OWNER, "--format", "json", "--limit", "100"], { json: true });
  let project = projects.projects.find((p) => p.title === PROJECT_TITLE);
  if (!project) project = gh(["project", "create", "--owner", OWNER, "--title", PROJECT_TITLE, "--format", "json"], { json: true });
  if (!DRY) {
    try { gh(["project", "link", String(project.number), "--owner", OWNER, "--repo", REPO]); } catch { /* already linked */ }
  }
  for (const item of ITEMS) {
    gh(["project", "item-add", String(project.number ?? 0), "--owner", OWNER, "--url", map[item.key].url ?? "dry"]);
  }
  console.log(`✓ project "${PROJECT_TITLE}" ${project.url ?? ""} with ${ITEMS.length} items`);

  const mapFile = path.join(path.dirname(fileURLToPath(import.meta.url)), "issue-map.json");
  if (!DRY) writeFileSync(mapFile, JSON.stringify(map, null, 2));
} finally {
  rmSync(tmp, { recursive: true, force: true });
}
