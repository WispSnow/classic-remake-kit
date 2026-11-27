#!/usr/bin/env node
// Documentation gate for a remake repository.
//
//   node check-contracts.mjs [--root <project dir>] [--decisions reverse/gdd/rule-decisions.md]
//        [--status planning/STATUS.md] [--scratch tmp/,artifacts/] [--json]
//
// Checks (all problems are reported together; exit 1 if any):
// 1. relative Markdown links point at files that exist (anchors are not checked);
// 2. no Markdown link points into a git-ignored path (it would break on a clean checkout / CI). Inside a git
//    repository this asks `git check-ignore`; the --scratch folders are always treated as ignored;
// 3. the decision log: `### REMAKE-NNN：标题` headings, unique ids, the six fields
//    (状态／日期／规则集／证据／决定／影响) with allowed values, superseded targets that exist;
// 4. every REMAKE-NNN mentioned in any Markdown file, inline code included, exists in the decision log
//    (fenced code blocks and HTML comments are examples and are skipped);
// 5. the status column of planning/STATUS.md tables uses only the allowed values.
// It also reports how many [TBD] / [TBD：说明] markers remain under design/ (information, not an error);
// a marker inside inline code is treated as talking about the marker (e.g. a legend) and is not counted.
// Inside a git repository the Markdown files are the tracked ones plus new files that are not ignored,
// so the result matches what a clean checkout will see. Line endings may be LF or CRLF.

import { spawnSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

export const STATUS_VALUES = ["planned", "in-progress", "verified", "accepted", "blocked", "frozen", "cancelled"];
export const DECISION_FIELDS = ["状态", "日期", "规则集", "证据", "决定", "影响"];
const RULESETS = new Set(["stableRemake", "legacyStrict", "两者"]);
const SKIP_DIRS = new Set([".git", "node_modules", "dist", "build", "coverage", "test-results", "playwright-report"]);
const ENTRY = /^### (REMAKE-\d{3,})：(.+)$/;
const ID = /REMAKE-\d{3,}/g;
const TBD = /\[TBD(?:[：:][^\]\n]*)?\]/g;

const read = (file) => readFileSync(file, "utf8").replace(/\r\n?/g, "\n");
const inScratch = (relative, scratchDirs) => scratchDirs.some((s) => relative === s || relative.startsWith(s + path.sep));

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

function parseArgs(argv) {
  const args = {
    root: ".",
    decisions: "reverse/gdd/rule-decisions.md",
    status: "planning/STATUS.md",
    scratch: "tmp/",
    json: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--json") args.json = true;
    else if (["--root", "--decisions", "--status", "--scratch"].includes(flag)) args[flag.slice(2)] = argv[(i += 1)];
    else {
      console.error(`unknown argument: ${flag}`);
      process.exit(2);
    }
  }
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

export function checkLinks(root, files, scratchDirs) {
  const problems = [];
  const found = [];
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
    if (inScratch(relative, scratchDirs) || ignored.has(path.normalize(relative))) {
      problems.push(`${where}: links into git-ignored ${relative} (${raw}); it breaks on a clean checkout`);
    } else if (!existsSync(resolved)) {
      problems.push(`${where}: broken link ${raw}`);
    }
  }
  return { problems, count: found.length };
}

export function checkDecisions(file, rootForMessages) {
  const problems = [];
  const label = path.relative(rootForMessages, file);
  if (!existsSync(file)) return { problems: [`${label}: decision log not found (scaffold it or pass --decisions)`], ids: new Set() };
  const lines = stripComments(read(file)).split("\n");
  const entries = [];
  let current = null;
  lines.forEach((line, index) => {
    if (/^#{1,3} /.test(line)) current = null;
    const match = line.match(ENTRY);
    if (match) {
      current = { id: match[1], title: match[2].trim(), line: index + 1, fields: {} };
      entries.push(current);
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
  for (const entry of entries) {
    const where = `${label}:${entry.line} ${entry.id}`;
    if (ids.has(entry.id)) problems.push(`${where}: duplicate id`);
    ids.add(entry.id);
    const number = Number(entry.id.slice(7));
    if (number < previous) problems.push(`${where}: out of order (after REMAKE-${String(previous).padStart(3, "0")}); append new entries at the end`);
    previous = Math.max(previous, number);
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
    if (target && !ids.has(target)) problems.push(`${label}:${entry.line} ${entry.id}: superseded by unknown ${target}`);
    if (target === entry.id) problems.push(`${label}:${entry.line} ${entry.id}: cannot supersede itself`);
  }
  return { problems, ids, count: entries.length };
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

export function checkStatus(file, rootForMessages) {
  const problems = [];
  const label = path.relative(rootForMessages, file);
  if (!existsSync(file)) return { problems: [`${label}: status file not found (scaffold it or pass --status)`], rows: 0 };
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
    if (!value.startsWith("`") || !STATUS_VALUES.includes(plain)) {
      problems.push(`${label}:${index + 1}: status "${value}" must be one of ${STATUS_VALUES.map((v) => "`" + v + "`").join(" ")}`);
    }
  });
  return { problems, rows };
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

export function checkProject({ root, decisions, status, scratch }) {
  const absoluteRoot = path.resolve(root);
  const scratchDirs = String(scratch || "")
    .split(",")
    .map((s) => s.trim().replace(/[\\/]+$/, ""))
    .filter(Boolean)
    .map((s) => path.normalize(s));
  const files = markdownFiles(absoluteRoot, scratchDirs);
  const links = checkLinks(absoluteRoot, files, scratchDirs);
  const decisionResult = checkDecisions(path.resolve(absoluteRoot, decisions), absoluteRoot);
  const references = checkReferences(absoluteRoot, files, decisionResult.ids);
  const statusResult = checkStatus(path.resolve(absoluteRoot, status), absoluteRoot);
  return {
    problems: [...links.problems, ...decisionResult.problems, ...references, ...statusResult.problems],
    markdownFiles: files.length,
    links: links.count,
    decisions: decisionResult.count ?? 0,
    statusRows: statusResult.rows,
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
    const summary =
      `${result.markdownFiles} Markdown files, ${result.links} links, ${result.decisions} decisions, ` +
      `${result.statusRows} status rows; [TBD] ${tbdTotal} in ${Object.keys(result.tbd).length} design file(s)`;
    console.log(result.problems.length ? `\ncontracts FAILED (${result.problems.length}): ${summary}` : `contracts ok: ${summary}`);
  }
  process.exit(result.problems.length ? 1 : 0);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
