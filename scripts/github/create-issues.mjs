// Creates labels, milestones, issues and a GitHub Project (v2) board from backlog.mjs.
// Idempotent: existing labels are updated, existing milestones/issues (matched by title) are reused.
//
// Usage:
//   node scripts/github/create-issues.mjs --repo OWNER/NAME [--project "CrowdComic MVP"] [--dry-run]
// Requires: gh authenticated with scopes repo + project  (gh auth refresh -s project)
import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync, existsSync, readFileSync } from "node:fs";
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
  const existing = DRY ? [] : gh(["issue", "list", "-R", REPO, "--state", "all", "--limit", "1000", "--json", "number,title,url,state,body"], { json: true });
  // Match by the backlog-key marker in the body (stable across title changes); oldest issue wins.
  const keyOf = (e) => e.body?.match(/backlog key: `([^`]+)`/)?.[1];
  const byKey = (key) => existing.filter((e) => keyOf(e) === key).sort((a, b) => a.number - b.number)[0];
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
    const found = byKey(item.key) ?? existing.find((e) => e.title === item.title);
    const deps = (item.deps ?? []).map((d) => {
      if (!map[d]) throw new Error(`${item.key}: dependency ${d} not created yet (order backlog.mjs)`);
      return `#${map[d].number}`;
    });
    const body = (deps.length ? `**Depends on:** ${deps.join(", ")}\n\n` : "") +
      item.body.replaceAll("{{ARCH_URL}}", ARCH_URL) + `\n\n<sub>backlog key: \`${item.key}\`</sub>`;
    const file = path.join(tmp, `${item.key}.md`);
    writeFileSync(file, body);
    if (found) {
      map[item.key] = { number: found.number, url: found.url };
      if (found.state === "OPEN") { // sync title, body, labels, milestone
        const argv = ["issue", "edit", String(found.number), "-R", REPO, "--title", item.title, "--body-file", file];
        for (const l of item.labels) argv.push("--add-label", l);
        argv.push(...(item.milestone ? ["--milestone", item.milestone] : ["--remove-milestone"]));
        gh(argv);
        console.log(`  ~ #${found.number} ${item.title}`);
      }
      continue;
    }
    const argv = ["issue", "create", "-R", REPO, "--title", item.title, "--body-file", file];
    for (const l of item.labels) argv.push("--label", l);
    if (item.milestone) argv.push("--milestone", item.milestone);
    const url = gh(argv);
    const number = DRY ? n++ : Number(url.split("/").pop());
    map[item.key] = { number, url };
    console.log(`  #${number} ${item.title}`);
  }
  console.log(`✓ ${ITEMS.length} issues`);

  // 3b. Close issues superseded by slices (old keys resolved via the previous issue-map.json)
  const mapPath = path.join(path.dirname(fileURLToPath(import.meta.url)), "issue-map.json");
  const oldMap = existsSync(mapPath) ? JSON.parse(readFileSync(mapPath, "utf8")) : {};
  for (const item of ITEMS) {
    for (const oldKey of item.supersedes ?? []) {
      const old = oldMap[oldKey];
      const ex = old && existing.find((e) => e.number === old.number);
      if (!ex || ex.state !== "OPEN") continue;
      gh(["issue", "close", String(old.number), "-R", REPO, "--reason", "not planned",
        "--comment", `Superseded by vertical slice #${map[item.key].number} (${item.title}): the backlog now ships DB + API + UI together per feature.`]);
      console.log(`  x #${old.number} → #${map[item.key].number}`);
    }
  }
  for (const [k, v] of Object.entries(oldMap)) if (!map[k]) map[k] = v; // keep history

  // 3c. Close milestones that are no longer part of the plan
  for (const m of existingMs) {
    if (m.state === "open" && !MILESTONES.some((x) => x.title === m.title)) {
      gh(["api", "-X", "PATCH", `repos/${REPO}/milestones/${m.number}`, "-f", "state=closed"]);
      console.log(`  x milestone ${m.title}`);
    }
  }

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
