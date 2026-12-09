#!/usr/bin/env node
// Documentation gate for a remake repository.
//
//   node check-contracts.mjs [--root <project dir>] [--decisions reverse/gdd/rule-decisions.md]
//        [--status planning/STATUS.md] [--milestones planning/milestones] [--scratch tmp/,artifacts/]
//        [--evidence ref/original/,reverse/extracted/,reverse/renders/] [--legacy-before REMAKE-NNN]
//        [--status-vocabulary coarse|milestone|both] [--json]
//
// Checks (all problems are reported together; exit 1 if any):
// 1. relative Markdown links point at files that exist (anchors are not checked);
// 2. no Markdown link points into a git-ignored path (it would break on a clean checkout / CI). Inside a git
//    repository this asks `git check-ignore`; the --scratch folders are always treated as ignored.
//    Exception: --evidence folders hold maintainer-only evidence (renders, extracted records, the originals).
//    A link into one is checked when that folder exists here and skipped (counted) when it does not;
// 3. the decision log: `### REMAKE-NNN：标题` headings, unique ids, ascending order, the six fields
//    (状态／日期／规则集／证据／决定／影响) with allowed values, superseded targets that exist.
//    --legacy-before REMAKE-NNN adopts an existing log: entries numbered below it keep their wording, so only their
//    headings and uniqueness are checked; a legacy range heading `### REMAKE-097～100：标题` defines every id in it;
// 4. every REMAKE-NNN mentioned in any Markdown file, inline code included, exists in the decision log
//    (fenced code blocks and HTML comments are examples and are skipped);
// 5. the status column of planning/STATUS.md tables uses only the allowed values: the seven coarse states by
//    default, the milestone states with --status-vocabulary milestone, or either with both;
// 6. milestones: every planning/milestones/M<id>-*.md has `# M<id>：标题` and `状态：`<state>``, is linked from a
//    planning document, and has a STATUS.md row whose state matches (as written or folded to the coarse state);
//    at most one milestone is authorized / in-progress / implemented at a time. Skipped when the folder is absent.
// It also reports how many [TBD] / [TBD：说明] markers remain under design/ (information, not an error);
// a marker inside inline code is treated as talking about the marker (e.g. a legend) and is not counted.
// Inside a git repository the Markdown files are the tracked ones plus new files that are not ignored,
// so the result matches what a clean checkout will see. Line endings may be LF or CRLF.

import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync, realpathSync, statSync } from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

export const STATUS_VALUES = ["planned", "in-progress", "verified", "accepted", "blocked", "frozen", "cancelled"];
export const MILESTONE_STATES = ["frozen", "specified", "authorized", "in-progress", "implemented", "verified", "accepted"];
/** Milestone state -> status-table state (truth-layers.md §6.2). */
export const FOLD = {
  frozen: "frozen",
  specified: "planned",
  authorized: "planned",
  "in-progress": "in-progress",
  implemented: "in-progress",
  verified: "verified",
  accepted: "accepted",
};
const ACTIVE_MILESTONE_STATES = new Set(["authorized", "in-progress", "implemented"]);
const VOCABULARIES = {
  coarse: STATUS_VALUES,
  milestone: MILESTONE_STATES,
  both: [...new Set([...STATUS_VALUES, ...MILESTONE_STATES])],
};
export const DECISION_FIELDS = ["状态", "日期", "规则集", "证据", "决定", "影响"];
const RULESETS = new Set(["stableRemake", "legacyStrict", "两者"]);
const SKIP_DIRS = new Set([".git", "node_modules", "dist", "build", "coverage", "test-results", "playwright-report"]);
const ENTRY = /^### (REMAKE-\d{3,})：(.+)$/;
const RANGE_ENTRY = /^### REMAKE-(\d{3,})[～~](\d{3,})：(.+)$/;
const MAX_RANGE = 50;
const MILESTONE_ID = /^\[?(M\d+(?:\.\d+)?)(?=[\s\]：:|]|$)/;
const ID = /REMAKE-\d{3,}/g;
const TBD = /\[TBD(?:[：:][^\]\n]*)?\]/g;

const read = (file) => readFileSync(file, "utf8").replace(/\r\n?/g, "\n");
const inScratch = (relative, scratchDirs) => scratchDirs.some((s) => relative === s || relative.startsWith(s + path.sep));
const splitDirs = (value) =>
  String(value || "")
    .split(",")
    .map((s) => s.trim().replace(/[\\/]+$/, ""))
    .filter(Boolean)
    .map((s) => path.normalize(s));

function git(root, args, input) {
  const result = spawnSync("git", ["-C", root, ...args], { input, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  return result.error ? { status: null, stdout: "" } : result;
}

/** Paths (relative to root) that git ignores; null when root is not inside a git work tree. */
function gitIgnored(root, relativePaths) {
  if (!relativePaths.length) return new Set();
  const result = git(root, ["check-ignore", "--stdin", "-z"], relativePaths.join("\0") + "\0");
  if (result.status !== 0 && result.status !== 1) return null;
  return new Set(result.stdout.split("\0").filter(Boolean).map((p) => path.normalize(p)));
}

export const DEFAULTS = {
  root: ".",
  decisions: "reverse/gdd/rule-decisions.md",
  status: "planning/STATUS.md",
  milestones: "planning/milestones",
  scratch: "tmp/",
  evidence: "ref/original/,reverse/extracted/,reverse/renders/",
  legacyBefore: "",
  statusVocabulary: "coarse",
};

function parseArgs(argv) {
  const args = { ...DEFAULTS, json: false };
  const valued = {
    "--root": "root",
    "--decisions": "decisions",
    "--status": "status",
    "--milestones": "milestones",
    "--scratch": "scratch",
    "--evidence": "evidence",
    "--legacy-before": "legacyBefore",
    "--status-vocabulary": "statusVocabulary",
  };
  const fail = (message) => {
    console.error(message);
    process.exit(2);
  };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--json") args.json = true;
    else if (valued[flag]) {
      const value = argv[(i += 1)];
      if (value === undefined) fail(`${flag} needs a value`);
      args[valued[flag]] = value;
    } else fail(`unknown argument: ${flag}`);
  }
  if (args.legacyBefore && !/^REMAKE-\d{3,}$/.test(args.legacyBefore)) fail(`--legacy-before must look like REMAKE-NNN`);
  if (!VOCABULARIES[args.statusVocabulary]) fail(`--status-vocabulary must be coarse | milestone | both`);
  return args;
}

const stripComments = (text) => text.replace(/<!--[\s\S]*?-->/g, (match) => match.replace(/[^\n]/g, " "));
const stripFences = (text) =>
  stripComments(text).replace(/^(```|~~~)[\s\S]*?^\1/gm, (match) => match.replace(/[^\n]/g, " "));
const stripCode = (text) => stripFences(text).replace(/`[^`\n]*`/g, (match) => " ".repeat(match.length));

function markdownFiles(root, scratchDirs) {
  // In a git repository: tracked files plus untracked ones that are not ignored (what CI will check).
  const listed = git(root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*.md"]);
  if (listed.status === 0) {
    return [...new Set(listed.stdout.split("\0").filter(Boolean))]
      .map((relative) => path.join(root, relative))
      .filter((full) => existsSync(full) && !inScratch(path.relative(root, full), scratchDirs))
      .filter((full) => !path.relative(root, full).split(path.sep).some((part) => SKIP_DIRS.has(part)))
      .sort();
  }
  const out = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir).sort()) {
      const full = path.join(dir, name);
      const relative = path.relative(root, full);
      if (statSync(full).isDirectory()) {
        if (SKIP_DIRS.has(name) || inScratch(relative, scratchDirs)) continue;
        walk(full);
      } else if (name.endsWith(".md")) out.push(full);
    }
  };
  walk(root);
  return out;
}

function lineOf(text, index) {
  return text.slice(0, index).split("\n").length;
}

export function checkLinks(root, files, scratchDirs, evidenceDirs = []) {
  const problems = [];
  const found = [];
  let skippedEvidence = 0;
  const pattern = /!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)/g;
  for (const file of files) {
    const text = stripCode(read(file));
    for (const match of text.matchAll(pattern)) {
      const raw = match[1];
      if (/^[a-z][a-z0-9+.-]*:/i.test(raw) || raw.startsWith("#")) continue;
      const bare = raw.split("#")[0].split("?")[0];
      let target = bare;
      try {
        target = decodeURIComponent(bare);
      } catch {
        // a literal "%" (e.g. "100%.md") is not an escape; use the link as written
      }
      const resolved = target.startsWith("/") ? path.join(root, target) : path.resolve(path.dirname(file), target);
      found.push({ raw, resolved, where: `${path.relative(root, file)}:${lineOf(text, match.index)}` });
    }
  }
  const insideRoot = found
    .map((link) => path.relative(root, link.resolved))
    .filter((relative) => relative && !relative.startsWith("..") && !path.isAbsolute(relative));
  const ignored = gitIgnored(root, [...new Set(insideRoot)]) ?? new Set();
  for (const { raw, resolved, where } of found) {
    const relative = path.relative(root, resolved);
    const evidence = evidenceDirs.find((dir) => relative === dir || relative.startsWith(dir + path.sep));
    if (evidence !== undefined) {
      // Maintainer-only evidence: check it where the corpus exists, skip it on a clean checkout.
      if (!existsSync(path.join(root, evidence))) skippedEvidence += 1;
      else if (!existsSync(resolved)) problems.push(`${where}: broken evidence link ${raw}`);
    } else if (inScratch(relative, scratchDirs) || ignored.has(path.normalize(relative))) {
      problems.push(`${where}: links into git-ignored ${relative} (${raw}); it breaks on a clean checkout`);
    } else if (!existsSync(resolved)) {
      problems.push(`${where}: broken link ${raw}`);
    }
  }
  return { problems, count: found.length, skippedEvidence };
}

const remakeId = (number, width = 3) => `REMAKE-${String(number).padStart(width, "0")}`;

export function checkDecisions(file, rootForMessages, { legacyBefore = "" } = {}) {
  const problems = [];
  const label = path.relative(rootForMessages, file);
  if (!existsSync(file)) return { problems: [`${label}: decision log not found (scaffold it or pass --decisions)`], ids: new Set() };
  const cutoff = legacyBefore ? Number(legacyBefore.slice(7)) : 0;
  const lines = stripComments(read(file)).split("\n");
  const entries = [];
  let current = null;
  lines.forEach((line, index) => {
    if (/^#{1,3} /.test(line)) current = null;
    const match = line.match(ENTRY);
    if (match) {
      const number = Number(match[1].slice(7));
      current = { ids: [match[1]], number, title: match[2].trim(), line: index + 1, fields: {}, legacy: number < cutoff };
      entries.push(current);
      return;
    }
    const range = line.match(RANGE_ENTRY);
    if (range) {
      const first = Number(range[1]);
      const last = Number(range[2]);
      const where = `${label}:${index + 1}`;
      if (!(last > first && last - first < MAX_RANGE)) {
        problems.push(`${where}: range heading REMAKE-${range[1]}～${range[2]} must run upwards and span under ${MAX_RANGE} ids`);
      } else if (last >= cutoff) {
        problems.push(`${where}: range heading REMAKE-${range[1]}～${range[2]}; give every new decision its own "### REMAKE-NNN：标题" (ranges are only read in a legacy log, below --legacy-before)`);
      } else {
        const ids = [];
        for (let n = first; n <= last; n += 1) ids.push(remakeId(n, range[1].length));
        current = { ids, number: first, title: range[3].trim(), line: index + 1, fields: {}, legacy: true };
        entries.push(current);
      }
      return;
    }
    if (/^###\s*REMAKE/.test(line)) {
      problems.push(`${label}:${index + 1}: malformed entry heading (expected "### REMAKE-NNN：标题" with a full-width colon)`);
      return;
    }
    const field = current && line.match(/^- ([^：:]+)：(.*)$/);
    if (field) current.fields[field[1].trim()] = field[2].trim();
  });

  const ids = new Set();
  let previous = 0;
  let firstStrict = null;
  for (const entry of entries) {
    const where = `${label}:${entry.line} ${entry.ids[0]}`;
    for (const id of entry.ids) {
      if (ids.has(id)) problems.push(`${label}:${entry.line} ${id}: duplicate id`);
      ids.add(id);
    }
    if (entry.legacy) {
      // An adopted log keeps its old wording and order; only a number below the cutoff written after the
      // first new-format entry is suspicious (someone picked a low number by hand).
      if (firstStrict) problems.push(`${where}: numbered below --legacy-before ${legacyBefore} but written after ${firstStrict}; new entries take the next number`);
      continue;
    }
    firstStrict ??= entry.ids[0];
    if (entry.number < previous) problems.push(`${where}: out of order (after ${remakeId(previous)}); append new entries at the end`);
    previous = Math.max(previous, entry.number);
    for (const name of DECISION_FIELDS) {
      if (!entry.fields[name]) problems.push(`${where}: missing "- ${name}：" line`);
    }
    const status = entry.fields["状态"];
    if (status && !/^(proposed|accepted|rejected|superseded（REMAKE-\d{3,}）)$/.test(status)) {
      problems.push(`${where}: 状态 must be proposed | accepted | rejected | superseded（REMAKE-NNN）, got "${status}"`);
    }
    const date = entry.fields["日期"];
    if (date && (!/^\d{4}-\d{2}-\d{2}$/.test(date) || Number.isNaN(Date.parse(date)))) {
      problems.push(`${where}: 日期 must be YYYY-MM-DD, got "${date}"`);
    }
    const ruleset = entry.fields["规则集"];
    if (ruleset && !RULESETS.has(ruleset)) problems.push(`${where}: 规则集 must be stableRemake | legacyStrict | 两者, got "${ruleset}"`);
  }
  for (const entry of entries) {
    const target = entry.fields["状态"]?.match(/superseded（(REMAKE-\d{3,})）/)?.[1];
    if (!target) continue;
    if (!ids.has(target)) problems.push(`${label}:${entry.line} ${entry.ids[0]}: superseded by unknown ${target}`);
    if (entry.ids.includes(target)) problems.push(`${label}:${entry.line} ${entry.ids[0]}: cannot supersede itself`);
  }
  return { problems, ids, count: entries.length, legacy: entries.filter((e) => e.legacy).length };
}

export function checkReferences(root, files, ids) {
  const problems = [];
  for (const file of files) {
    const text = stripFences(read(file));
    for (const match of text.matchAll(ID)) {
      if (!ids.has(match[0])) {
        problems.push(`${path.relative(root, file)}:${lineOf(text, match.index)}: ${match[0]} is not in the decision log`);
      }
    }
  }
  return problems;
}

export function checkStatus(file, rootForMessages, { vocabulary = "coarse" } = {}) {
  const problems = [];
  const label = path.relative(rootForMessages, file);
  const milestoneRows = new Map();
  if (!existsSync(file)) {
    return { problems: [`${label}: status file not found (scaffold it or pass --status)`], rows: 0, milestoneRows };
  }
  const allowed = VOCABULARIES[vocabulary];
  const lines = stripComments(read(file)).split("\n");
  let column = -1;
  let rows = 0;
  const cells = (line) => line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((cell) => cell.trim());
  lines.forEach((line, index) => {
    if (!line.trim().startsWith("|")) {
      column = -1;
      return;
    }
    const row = cells(line);
    if (column === -1) {
      column = row.indexOf("状态");
      if (column === -1) column = -2; // a table without a status column
      return;
    }
    if (column < 0 || row.every((cell) => /^:?-{3,}:?$/.test(cell))) return;
    rows += 1;
    const value = row[column] ?? "";
    const plain = value.replace(/^`|`$/g, "");
    if (!value.startsWith("`") || !allowed.includes(plain)) {
      problems.push(`${label}:${index + 1}: status "${value}" must be one of ${allowed.map((v) => "`" + v + "`").join(" ")}`);
    }
    const milestone = row[0]?.match(MILESTONE_ID)?.[1];
    if (milestone && !milestoneRows.has(milestone)) milestoneRows.set(milestone, { state: plain, line: index + 1 });
  });
  return { problems, rows, milestoneRows };
}

export function checkMilestones(root, directory, statusFile, milestoneRows) {
  const problems = [];
  const folder = path.resolve(root, directory);
  const label = path.relative(root, folder);
  const statusLabel = path.relative(root, statusFile);
  if (!existsSync(folder)) return { problems, count: 0, active: [] };
  const planningDir = path.dirname(folder);
  const planningDocs = readdirSync(planningDir)
    .filter((name) => name.endsWith(".md"))
    .map((name) => read(path.join(planningDir, name)))
    .join("\n");
  const linkPrefix = path.relative(planningDir, folder).split(path.sep).join("/");
  const milestones = new Map();
  const names = readdirSync(folder)
    .filter((name) => /^M\d+(?:\.\d+)?-.+\.md$/.test(name))
    .sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  for (const name of names) {
    const where = `${label}/${name}`;
    const text = read(path.join(folder, name));
    const heading = text.match(/^# (M\d+(?:\.\d+)?)：(.+)$/m);
    const state = stripComments(text).slice(0, 600).match(/^状态：`([^`]+)`/m)?.[1];
    if (!heading) {
      problems.push(`${where}: no "# M<id>：标题" heading`);
      continue;
    }
    const id = heading[1];
    if (!name.startsWith(`${id}-`)) problems.push(`${where}: file name does not start with its id ${id}-`);
    if (!state || !MILESTONE_STATES.includes(state)) {
      problems.push(`${where}: "状态：\`…\`" near the top must be one of ${MILESTONE_STATES.join(" | ")}`);
      continue;
    }
    if (milestones.has(id)) {
      problems.push(`${where}: duplicate milestone id ${id}`);
      continue;
    }
    milestones.set(id, state);
    if (!planningDocs.includes(`${linkPrefix}/${name}`)) problems.push(`${where}: no planning document links to it`);
    const row = milestoneRows.get(id);
    if (!row) problems.push(`${statusLabel}: no row for ${id} (${where} is ${state})`);
    else if (row.state !== state && row.state !== FOLD[state]) {
      problems.push(`${statusLabel}:${row.line}: ${id} is "${row.state}" but ${where} is ${state} (status table: ${state} or ${FOLD[state]})`);
    }
  }
  const active = [...milestones].filter(([, state]) => ACTIVE_MILESTONE_STATES.has(state));
  if (active.length > 1) {
    problems.push(`more than one milestone is being implemented: ${active.map(([id, state]) => `${id} (${state})`).join(", ")}`);
  }
  return { problems, count: milestones.size, active: active.map(([id]) => id) };
}

export function countTbd(root, files) {
  const counts = {};
  for (const file of files) {
    const relative = path.relative(root, file);
    if (!relative.startsWith("design" + path.sep)) continue;
    const found = (stripCode(read(file)).match(TBD) || []).length;
    if (found) counts[relative] = found;
  }
  return counts;
}

export function checkProject(options = {}) {
  const { root, decisions, status, milestones, scratch, evidence, legacyBefore, statusVocabulary } = { ...DEFAULTS, ...options };
  const absoluteRoot = path.resolve(root);
  const scratchDirs = splitDirs(scratch);
  const files = markdownFiles(absoluteRoot, scratchDirs);
  const links = checkLinks(absoluteRoot, files, scratchDirs, splitDirs(evidence));
  const decisionResult = checkDecisions(path.resolve(absoluteRoot, decisions), absoluteRoot, { legacyBefore });
  const references = checkReferences(absoluteRoot, files, decisionResult.ids);
  const statusFile = path.resolve(absoluteRoot, status);
  const statusResult = checkStatus(statusFile, absoluteRoot, { vocabulary: statusVocabulary });
  const milestoneResult = checkMilestones(absoluteRoot, milestones, statusFile, statusResult.milestoneRows);
  return {
    problems: [
      ...links.problems,
      ...decisionResult.problems,
      ...references,
      ...statusResult.problems,
      ...milestoneResult.problems,
    ],
    markdownFiles: files.length,
    links: links.count,
    skippedEvidenceLinks: links.skippedEvidence,
    decisions: decisionResult.count ?? 0,
    legacyDecisions: decisionResult.legacy ?? 0,
    statusRows: statusResult.rows,
    milestones: milestoneResult.count,
    activeMilestones: milestoneResult.active,
    tbd: countTbd(absoluteRoot, files),
  };
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const result = checkProject(args);
  if (args.json) {
    console.log(JSON.stringify(result, null, 2));
  } else {
    for (const problem of result.problems) console.error(`✗ ${problem}`);
    const tbdTotal = Object.values(result.tbd).reduce((a, b) => a + b, 0);
    const skipped = result.skippedEvidenceLinks ? ` (${result.skippedEvidenceLinks} evidence links skipped: corpus not here)` : "";
    const legacy = result.legacyDecisions ? ` (${result.legacyDecisions} legacy)` : "";
    const active = result.milestones ? `, ${result.milestones} milestones (active: ${result.activeMilestones.join(", ") || "none"})` : "";
    const summary =
      `${result.markdownFiles} Markdown files, ${result.links} links${skipped}, ${result.decisions} decisions${legacy}, ` +
      `${result.statusRows} status rows${active}; [TBD] ${tbdTotal} in ${Object.keys(result.tbd).length} design file(s)`;
    console.log(result.problems.length ? `\ncontracts FAILED (${result.problems.length}): ${summary}` : `contracts ok: ${summary}`);
  }
  // exitCode, not exit(): exit() drops whatever a pipe has not drained yet (large --json output was cut at 64 KiB).
  process.exitCode = result.problems.length ? 1 : 0;
}

// Compare real paths: on macOS the temp folder (/var -> /private/var) and any symlinked checkout differ otherwise.
if (process.argv[1] && realpathSync(path.resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url))) {
  main();
}
