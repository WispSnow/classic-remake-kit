#!/usr/bin/env node
// Allocate the next free decision number (or any PREFIX-NNN series) across every worktree and branch.
//
//   node next-id.mjs [--root .] [--prefix REMAKE] [--file reverse/gdd/rule-decisions.md] [--claim "标题"] [--json]
//
// The highest number is taken over:
// 1. the file in every worktree of this repository, as it is on disk (uncommitted entries count);
// 2. the file at every local and remote-tracking branch tip (pushed or parked work that is not checked out);
// 3. uncommitted added lines and untracked text files in every worktree — a session may cite a new number in a
//    status table or a test before it writes the entry.
// The next number is printed on stdout (nothing else), so a script can capture it; the details go to stderr.
//
// --claim appends a skeleton entry `### PREFIX-NNN：标题` to the file in this worktree right away, so the number is
// visible to the next run from any worktree. The skeleton deliberately fails check-contracts.mjs (规则集 is
// "[TBD]") until the entry is filled in.
//
// It also warns when one number carries different titles in different worktrees: two sessions already took it.

import { spawnSync } from "node:child_process";
import { appendFileSync, existsSync, readFileSync, realpathSync, statSync } from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const TEXT_EXTENSIONS = new Set([".md", ".txt", ".json", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".yml", ".yaml"]);
const MAX_UNTRACKED_BYTES = 2 * 1024 * 1024;

function parseArgs(argv) {
  const args = { root: ".", prefix: "REMAKE", file: "reverse/gdd/rule-decisions.md", claim: null, json: false };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--json") args.json = true;
    else if (["--root", "--prefix", "--file", "--claim"].includes(flag)) {
      const value = argv[(i += 1)];
      if (value === undefined) usage(`${flag} needs a value`);
      args[flag.slice(2)] = value;
    } else usage(`unknown argument: ${flag}`);
  }
  if (!/^[A-Z][A-Z0-9]*$/.test(args.prefix)) usage(`--prefix must be upper-case letters and digits, got ${args.prefix}`);
  if (args.claim !== null && !args.claim.trim()) usage("--claim needs a title");
  return args;
}

function usage(message) {
  console.error(message);
  console.error('usage: node next-id.mjs [--root .] [--prefix REMAKE] [--file <log>] [--claim "标题"] [--json]');
  process.exit(2);
}

function git(cwd, args) {
  const result = spawnSync("git", ["-C", cwd, ...args], { encoding: "utf8", maxBuffer: 256 * 1024 * 1024 });
  return result.error || result.status !== 0 ? null : result.stdout;
}

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Every PREFIX-NNN mention (number and line) in a text. */
function mentions(text, prefix) {
  const found = [];
  const pattern = new RegExp(`\\b${escape(prefix)}-(\\d{3,})\\b`, "g");
  for (const match of text.matchAll(pattern)) found.push({ number: Number(match[1]), width: match[1].length });
  return found;
}

/** Entry headings `### PREFIX-NNN：标题` (a range heading `### PREFIX-NNN～MMM：标题` counts as its first number). */
function headings(text, prefix) {
  const found = [];
  const pattern = new RegExp(`^### ${escape(prefix)}-(\\d{3,})(?:[～~]\\d{3,})?：(.+)$`, "gm");
  for (const match of text.replace(/\r\n?/g, "\n").matchAll(pattern)) {
    found.push({ number: Number(match[1]), title: match[2].trim() });
  }
  return found;
}

function worktrees(root) {
  const listed = git(root, ["worktree", "list", "--porcelain"]);
  if (listed === null) return null;
  return listed
    .split("\n")
    .filter((line) => line.startsWith("worktree "))
    .map((line) => line.slice("worktree ".length))
    .filter((dir) => existsSync(dir));
}

function untrackedText(dir) {
  const listed = git(dir, ["ls-files", "-z", "--others", "--exclude-standard"]);
  if (listed === null) return [];
  const out = [];
  for (const relative of listed.split("\0").filter(Boolean)) {
    if (!TEXT_EXTENSIONS.has(path.extname(relative).toLowerCase())) continue;
    const full = path.join(dir, relative);
    try {
      if (statSync(full).size <= MAX_UNTRACKED_BYTES) out.push({ relative, text: readFileSync(full, "utf8") });
    } catch {
      // vanished between listing and reading
    }
  }
  return out;
}

export function scan({ root = ".", prefix = "REMAKE", file = "reverse/gdd/rule-decisions.md" } = {}) {
  const absoluteRoot = path.resolve(root);
  const sources = [];
  const titles = new Map(); // number -> Map(title -> [source labels])
  const record = (label, text, { withTitles = false } = {}) => {
    const found = mentions(text, prefix);
    if (found.length) {
      const top = found.reduce((a, b) => (b.number > a.number ? b : a));
      sources.push({ label, max: top.number, width: top.width });
    }
    if (!withTitles) return;
    for (const { number, title } of headings(text, prefix)) {
      if (!titles.has(number)) titles.set(number, new Map());
      const byTitle = titles.get(number);
      byTitle.set(title, [...(byTitle.get(title) ?? []), label]);
    }
  };

  const dirs = worktrees(absoluteRoot);
  if (dirs === null) {
    const full = path.join(absoluteRoot, file);
    if (existsSync(full)) record(file, readFileSync(full, "utf8"), { withTitles: true });
  } else {
    for (const dir of dirs) {
      const name = path.relative(absoluteRoot, dir) || ".";
      const full = path.join(dir, file);
      if (existsSync(full)) record(`${name}/${file}`, readFileSync(full, "utf8"), { withTitles: true });
      const diff = git(dir, ["diff", "HEAD", "--unified=0", "--no-color", "--no-ext-diff"]);
      if (diff) {
        const added = diff
          .split("\n")
          .filter((line) => line.startsWith("+") && !line.startsWith("+++"))
          .join("\n");
        record(`${name} (uncommitted changes)`, added);
      }
      for (const { relative, text } of untrackedText(dir)) record(`${name}/${relative} (untracked)`, text);
    }
    const refs = git(absoluteRoot, ["for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes"]) ?? "";
    for (const ref of refs.split("\n").filter((r) => r && !r.endsWith("/HEAD"))) {
      const text = git(absoluteRoot, ["show", `${ref}:${file}`]);
      if (text !== null) record(`${ref.replace(/^refs\/(heads|remotes)\//, "")}:${file}`, text);
    }
  }

  const max = sources.reduce((a, b) => Math.max(a, b.max), 0);
  const width = Math.max(3, ...sources.map((s) => s.width), String(max + 1).length);
  const collisions = [...titles.entries()]
    .filter(([, byTitle]) => byTitle.size > 1)
    .map(([number, byTitle]) => ({
      id: `${prefix}-${String(number).padStart(width, "0")}`,
      titles: [...byTitle.entries()].map(([title, where]) => ({ title, where })),
    }));
  return {
    next: `${prefix}-${String(max + 1).padStart(width, "0")}`,
    max,
    maxFoundIn: sources.filter((s) => s.max === max).map((s) => s.label),
    sources: sources.length,
    collisions,
  };
}

export function claim({ root = ".", file = "reverse/gdd/rule-decisions.md", id, title, date }) {
  const full = path.resolve(root, file);
  if (!existsSync(full)) throw new Error(`${file} not found; scaffold it or pass --file`);
  const text = readFileSync(full, "utf8");
  const day = date || new Date().toISOString().slice(0, 10);
  const lines = [
    `### ${id}：${title.trim()}`,
    "- 状态：proposed",
    `- 日期：${day}`,
    "- 规则集：[TBD]",
    "- 证据：[TBD]",
    "- 决定：[TBD]",
    "- 影响：[TBD]",
  ];
  appendFileSync(full, (text.endsWith("\n") ? "\n" : "\n\n") + lines.join("\n") + "\n");
  return full;
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const result = scan(args);
  for (const { id, titles } of result.collisions) {
    console.error(`warning: ${id} already has different titles:`);
    for (const { title, where } of titles) console.error(`  「${title}」 in ${where.join(", ")}`);
  }
  if (args.claim !== null) {
    const written = claim({ root: args.root, file: args.file, id: result.next, title: args.claim });
    console.error(`claimed ${result.next} in ${path.relative(process.cwd(), written) || written}; fill in its fields`);
  }
  if (args.json) console.log(JSON.stringify(result, null, 2));
  else {
    const where = result.max ? `highest ${args.prefix}-${result.max} in ${result.maxFoundIn.join(", ")}` : "no existing number";
    console.error(`${where}; ${result.sources} source(s) scanned`);
    console.log(result.next);
  }
}

// Compare real paths: on macOS the temp folder (/var -> /private/var) and any symlinked checkout differ otherwise.
if (process.argv[1] && realpathSync(path.resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url))) {
  main();
}
