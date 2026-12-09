import { test } from "node:test";
import assert from "node:assert/strict";
import { appendFileSync, mkdtempSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const scripts = path.resolve(here, "../../plugins/classic-remake/skills/remake-bootstrap/scripts");
const { scaffold, slugify } = await import(path.join(scripts, "scaffold.mjs"));
const { checkProject } = await import(path.join(scripts, "check-contracts.mjs"));
const { scan, claim } = await import(path.join(scripts, "next-id.mjs"));

const freshProject = () => {
  const target = mkdtempSync(path.join(os.tmpdir(), "remake-"));
  scaffold({ target, title: "Example Quest II", date: "2026-11-26" });
  return target;
};
const check = (root, options = {}) => checkProject({ root, ...options });
const entry = (id, title, fields = {}) =>
  [
    `### ${id}：${title}`,
    ...Object.entries({ 状态: "accepted", 日期: "2026-11-26", 规则集: "两者", 证据: "X", 决定: "X", 影响: "X", ...fields })
      .filter(([, value]) => value !== null)
      .map(([name, value]) => `- ${name}：${value}`),
    "",
  ].join("\n");

test("slugify keeps ascii words and falls back for CJK titles", () => {
  assert.equal(slugify("Example Quest II"), "example-quest-ii");
  assert.equal(slugify("天使帝國 II"), "remake");
  assert.equal(slugify("Ys: Oath"), "ys-oath");
  assert.equal(slugify("天使帝國"), "remake");
});

test("scaffold copies every template file, dotfiles included, and replaces placeholders", () => {
  const target = freshProject();
  const agents = readFileSync(path.join(target, "AGENTS.md"), "utf8");
  assert.doesNotMatch(agents, /\{\{[A-Z_]+\}\}/);
  assert.match(readFileSync(path.join(target, "planning/STATUS.md"), "utf8"), /2026-11-26/);
  assert.ok(readFileSync(path.join(target, ".gitignore"), "utf8").length > 0);
});

test("scaffold never overwrites and dry run writes nothing", () => {
  const target = freshProject();
  writeFileSync(path.join(target, "AGENTS.md"), "mine");
  const again = scaffold({ target, title: "Other", date: "2026-11-27" });
  assert.equal(again.created.length, 0);
  assert.ok(again.skipped.includes("AGENTS.md"));
  assert.equal(readFileSync(path.join(target, "AGENTS.md"), "utf8"), "mine");
  const empty = mkdtempSync(path.join(os.tmpdir(), "remake-dry-"));
  const dry = scaffold({ target: empty, title: "X", date: "2026-11-26", dryRun: true });
  assert.ok(dry.created.length > 10);
  assert.equal(spawnSync("ls", ["-A", empty], { encoding: "utf8" }).stdout.trim(), "");
});

test("a freshly scaffolded project passes the gate", () => {
  const result = check(freshProject());
  assert.deepEqual(result.problems, []);
  assert.ok(result.decisions >= 1);
  assert.ok(result.statusRows >= 1);
});

test("the gate reports decision-log problems", () => {
  const root = freshProject();
  const log = path.join(root, "reverse/gdd/rule-decisions.md");
  appendFileSync(
    log,
    [
      "",
      "### REMAKE-001：重复编号",
      "- 状态：accepted",
      "- 日期：2026-11-26",
      "- 规则集：两者",
      "- 证据：X",
      "- 决定：X",
      "- 影响：X",
      "",
      "### REMAKE-002: 半角冒号",
      "",
      "### REMAKE-003：缺字段与坏取值",
      "- 状态：done",
      "- 日期：2026/11/26",
      "- 规则集：everything",
      "",
      "### REMAKE-004：被未知条目取代",
      "- 状态：superseded（REMAKE-999）",
      "- 日期：2026-11-26",
      "- 规则集：stableRemake",
      "- 证据：X",
      "- 决定：X",
      "- 影响：X",
      "",
    ].join("\n"),
  );
  const text = check(root).problems.join("\n");
  assert.match(text, /REMAKE-001: duplicate id/);
  assert.match(text, /malformed entry heading/);
  assert.match(text, /REMAKE-003: missing "- 证据：" line/);
  assert.match(text, /状态 must be/);
  assert.match(text, /日期 must be YYYY-MM-DD/);
  assert.match(text, /规则集 must be/);
  assert.match(text, /superseded by unknown REMAKE-999/);
});

test("the gate reports links, scratch links, dangling ids and status values", () => {
  const root = freshProject();
  mkdirSync(path.join(root, "tmp"), { recursive: true });
  writeFileSync(path.join(root, "tmp/notes.md"), "scratch");
  writeFileSync(
    path.join(root, "docs/extra.md"),
    [
      "[ok](release.md) [gone](missing.md) [scratch](../tmp/notes.md) [web](https://example.com)",
      "See REMAKE-077 for details. `REMAKE-088` in inline code is still a reference.",
      "```",
      "[not a link](nowhere.md) REMAKE-099 in a fenced example",
      "```",
    ].join("\n"),
  );
  appendFileSync(path.join(root, "planning/STATUS.md"), "\n| 项目 | 状态 | 说明 |\n| --- | --- | --- |\n| X | done | bad |\n");
  const text = check(root).problems.join("\n");
  assert.match(text, /docs\/extra.md:1: broken link missing.md/);
  assert.match(text, /links into git-ignored tmp\//);
  assert.match(text, /REMAKE-077 is not in the decision log/);
  assert.match(text, /REMAKE-088 is not in the decision log/);
  assert.doesNotMatch(text, /REMAKE-099|nowhere.md/);
  assert.match(text, /status "done" must be one of/);
});

test("a decision log saved with CRLF line endings still passes", () => {
  const root = freshProject();
  for (const relative of ["reverse/gdd/rule-decisions.md", "planning/STATUS.md"]) {
    const file = path.join(root, relative);
    writeFileSync(file, readFileSync(file, "utf8").replace(/\n/g, "\r\n"));
  }
  assert.deepEqual(check(root).problems, []);
});

test("a literal percent sign in a link is reported, not a crash", () => {
  const root = freshProject();
  writeFileSync(path.join(root, "docs/percent.md"), "[一百](100%.md) [好](release.md)\n");
  const result = check(root);
  assert.match(result.problems.join("\n"), /docs\/percent.md:1: broken link 100%.md/);
  writeFileSync(path.join(root, "docs/100%.md"), "ok\n");
  assert.deepEqual(check(root).problems, []);
});

test("[TBD] and [TBD：说明] are both counted; inline code is not", () => {
  const root = freshProject();
  mkdirSync(path.join(root, "design/stages"), { recursive: true });
  writeFileSync(
    path.join(root, "design/stages/s01.md"),
    "- 提交时点：[TBD]\n- 伤害取整：[TBD：等首关取证]\n- 图例：`[TBD]` 表示未闭合\n",
  );
  assert.equal(check(root).tbd[path.join("design", "stages", "s01.md")], 2);
});

const hasGit = spawnSync("git", ["--version"]).status === 0;

test("inside a git repository, links into any git-ignored path are reported", { skip: !hasGit }, () => {
  const root = freshProject();
  assert.equal(spawnSync("git", ["init", "-q"], { cwd: root }).status, 0);
  mkdirSync(path.join(root, "reverse/work"), { recursive: true });
  writeFileSync(path.join(root, "reverse/work/capture.png"), "local only");
  writeFileSync(path.join(root, "reverse/work/notes.md"), "[broken](nowhere.md)\n");
  writeFileSync(path.join(root, "docs/capture.md"), "[截图](../reverse/work/capture.png)\n");
  const text = check(root).problems.join("\n");
  assert.match(text, /docs\/capture.md:1: links into git-ignored reverse\/work\/capture.png/);
  assert.doesNotMatch(text, /nowhere.md/, "ignored Markdown files are not part of the checkout, so they are not checked");
});

test("the CLI exits non-zero on problems", () => {
  const root = freshProject();
  writeFileSync(path.join(root, "README.md"), "[x](nope.md)\n");
  const result = spawnSync(process.execPath, [path.join(scripts, "check-contracts.mjs"), "--root", root], { encoding: "utf8" });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /broken link nope.md/);
  const ok = spawnSync(process.execPath, [path.join(scripts, "check-contracts.mjs"), "--root", freshProject()], { encoding: "utf8" });
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /contracts ok/);
});

test("scaffold copies the gate, the number allocator, the worktree helper and the first milestone", () => {
  const target = freshProject();
  for (const relative of ["scripts/check-contracts.mjs", "scripts/next-id.mjs", "scripts/setup-worktree.sh", "planning/milestones/M01-first-slice.md"]) {
    assert.ok(readFileSync(path.join(target, relative), "utf8").length > 0, relative);
  }
  assert.equal(
    readFileSync(path.join(target, "scripts/check-contracts.mjs"), "utf8"),
    readFileSync(path.join(scripts, "check-contracts.mjs"), "utf8"),
  );
  const copy = spawnSync(process.execPath, [path.join(target, "scripts/check-contracts.mjs")], { cwd: target, encoding: "utf8" });
  assert.equal(copy.status, 0, copy.stderr);
  assert.match(copy.stdout, /1 milestones \(active: none\)/);
});

test("--legacy-before adopts an old log: prose entries and range headings pass, new entries are strict", () => {
  const root = freshProject();
  const log = path.join(root, "reverse/gdd/rule-decisions.md");
  writeFileSync(
    log,
    [
      "# 旧日志",
      "",
      "### REMAKE-001：旧条目只有散文",
      "",
      "用户当天决定……",
      "",
      "### REMAKE-004：旧条目被补录在后面",
      "",
      "### REMAKE-002～003：一组旧条目",
      "",
      entry("REMAKE-005", "新条目"),
      entry("REMAKE-006", "新条目缺字段", { 证据: null }),
    ].join("\n"),
  );
  writeFileSync(path.join(root, "docs/refs.md"), "REMAKE-002 与 REMAKE-003 都在日志里。\n");
  const strict = check(root).problems.join("\n");
  assert.match(strict, /REMAKE-001: missing "- 状态：" line/, "without the flag every entry is strict");
  assert.match(strict, /range heading REMAKE-002～003; give every new decision its own/);

  const adopted = check(root, { legacyBefore: "REMAKE-005" }).problems;
  assert.deepEqual(adopted, [`${path.join("reverse", "gdd", "rule-decisions.md")}:19 REMAKE-006: missing "- 证据：" line`]);

  appendFileSync(log, "\n" + entry("REMAKE-004", "手选的小编号"));
  const late = check(root, { legacyBefore: "REMAKE-005" }).problems.join("\n");
  assert.match(late, /REMAKE-004: duplicate id/);
  assert.match(late, /numbered below --legacy-before REMAKE-005 but written after REMAKE-005/);
});

test("a range heading that runs backwards or too far is rejected even in a legacy log", () => {
  const root = freshProject();
  appendFileSync(path.join(root, "reverse/gdd/rule-decisions.md"), "\n### REMAKE-030～020：倒序\n\n### REMAKE-100～199：太长\n");
  const text = check(root, { legacyBefore: "REMAKE-500" }).problems.join("\n");
  assert.match(text, /REMAKE-030～020 must run upwards/);
  assert.match(text, /REMAKE-100～199 must run upwards and span under 50/);
});

test("evidence links are checked where the corpus exists and skipped where it does not", () => {
  const root = freshProject();
  writeFileSync(path.join(root, "docs/evidence.md"), "[渲染](../reverse/renders/title.png) [原物](../ref/original/GAME.EXE)\n");
  const clean = check(root);
  assert.deepEqual(clean.problems, []);
  assert.equal(clean.skippedEvidenceLinks, 2);

  mkdirSync(path.join(root, "reverse/renders"), { recursive: true });
  const present = check(root);
  assert.match(present.problems.join("\n"), /docs\/evidence.md:1: broken evidence link ..\/reverse\/renders\/title.png/);
  assert.equal(present.skippedEvidenceLinks, 1);

  writeFileSync(path.join(root, "reverse/renders/title.png"), "png");
  assert.deepEqual(check(root).problems, []);
  assert.deepEqual(
    check(root, { evidence: "" }).problems,
    [`${path.join("docs", "evidence.md")}:1: broken link ../ref/original/GAME.EXE`],
    "without --evidence folders every link is an ordinary link",
  );
});

test("evidence folders are exempt from the git-ignored rule, other ignored folders are not", { skip: !hasGit }, () => {
  const root = freshProject();
  assert.equal(spawnSync("git", ["init", "-q"], { cwd: root }).status, 0);
  mkdirSync(path.join(root, "reverse/renders"), { recursive: true });
  mkdirSync(path.join(root, "reverse/work"), { recursive: true });
  writeFileSync(path.join(root, "reverse/renders/a.png"), "png");
  writeFileSync(path.join(root, "reverse/work/b.png"), "png");
  writeFileSync(path.join(root, "docs/links.md"), "[a](../reverse/renders/a.png) [b](../reverse/work/b.png)\n");
  const text = check(root).problems.join("\n");
  assert.doesNotMatch(text, /renders\/a.png/);
  assert.match(text, /links into git-ignored reverse\/work\/b.png/);
});

test("--status-vocabulary chooses coarse, milestone or both", () => {
  const root = freshProject();
  appendFileSync(path.join(root, "planning/STATUS.md"), "\n| 项目 | 状态 | 说明 |\n| --- | --- | --- |\n| X | `implemented` | 细状态 |\n| Y | `planned` | 粗状态 |\n");
  assert.match(check(root).problems.join("\n"), /status "`implemented`" must be one of/);
  assert.match(check(root, { statusVocabulary: "milestone" }).problems.join("\n"), /status "`planned`" must be one of/);
  assert.deepEqual(check(root, { statusVocabulary: "both" }).problems, []);
});

test("milestone files must match their status rows, be linked, and only one may be active", () => {
  const root = freshProject();
  const dir = path.join(root, "planning/milestones");
  const status = path.join(root, "planning/STATUS.md");
  const setState = (file, state) => {
    const full = path.join(dir, file);
    writeFileSync(full, readFileSync(full, "utf8").replace(/^状态：`[^`]+`/m, `状态：\`${state}\``));
  };
  setState("M01-first-slice.md", "authorized");
  assert.match(check(root).problems.join("\n"), /M01 is "frozen" but planning\/milestones\/M01-first-slice.md is authorized \(status table: authorized or planned\)/);
  writeFileSync(status, readFileSync(status, "utf8").replace("first-slice.md) | `frozen`", "first-slice.md) | `planned`"));
  assert.deepEqual(check(root).problems, [], "folded state is accepted");

  writeFileSync(path.join(dir, "M02-second.md"), "# M02：第二个\n\n状态：`in-progress`\n");
  writeFileSync(path.join(dir, "M03-third.md"), "# M03: 半角冒号\n\n状态：`frozen`\n");
  writeFileSync(path.join(dir, "M04-fourth.md"), "# M04：第四个\n\n状态：`done`\n");
  const text = check(root).problems.join("\n");
  assert.match(text, /M02-second.md: no planning document links to it/);
  assert.match(text, /planning\/STATUS.md: no row for M02/);
  assert.match(text, /more than one milestone is being implemented: M01 \(authorized\), M02 \(in-progress\)/);
  assert.match(text, /M03-third.md: no "# M<id>：标题" heading/);
  assert.match(text, /M04-fourth.md: "状态：`…`" near the top must be one of/);
});

const git = (cwd, ...args) => {
  const result = spawnSync("git", ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false", ...args], { cwd, encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return result.stdout;
};
const committedProject = () => {
  const root = freshProject();
  git(root, "init", "-q", "-b", "main");
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", "skeleton");
  return root;
};

test("next-id outside git reads the log only", () => {
  const root = freshProject();
  assert.equal(scan({ root }).next, "REMAKE-002");
});

test("next-id sees other worktrees' uncommitted entries, untracked mentions and branch tips", { skip: !hasGit }, () => {
  const root = committedProject();
  const log = "reverse/gdd/rule-decisions.md";
  assert.equal(scan({ root }).next, "REMAKE-002");

  const other = path.join(mkdtempSync(path.join(os.tmpdir(), "remake-wt-")), "wt");
  git(root, "worktree", "add", "-q", "-b", "side", other);
  appendFileSync(path.join(other, log), "\n" + entry("REMAKE-002", "别的会话正在写"));
  assert.equal(scan({ root }).next, "REMAKE-003");

  writeFileSync(path.join(other, "notes.md"), "先在状态表里引用了 REMAKE-007。\n");
  assert.equal(scan({ root }).next, "REMAKE-008");

  git(root, "checkout", "-q", "-b", "parked");
  appendFileSync(path.join(root, log), "\n" + entry("REMAKE-010", "停放的分支"));
  git(root, "commit", "-q", "-am", "parked");
  git(root, "checkout", "-q", "main");
  const result = scan({ root });
  assert.equal(result.next, "REMAKE-011");
  assert.deepEqual(result.maxFoundIn, [`parked:${log}`]);
});

test("next-id warns about a number two worktrees already took, and --claim appends a skeleton", { skip: !hasGit }, () => {
  const root = committedProject();
  const log = "reverse/gdd/rule-decisions.md";
  const other = path.join(mkdtempSync(path.join(os.tmpdir(), "remake-wt-")), "wt");
  git(root, "worktree", "add", "-q", "-b", "side", other);
  appendFileSync(path.join(root, log), "\n" + entry("REMAKE-002", "这边的标题"));
  appendFileSync(path.join(other, log), "\n" + entry("REMAKE-002", "那边的标题"));
  const { collisions, next } = scan({ root });
  assert.equal(next, "REMAKE-003");
  assert.equal(collisions.length, 1);
  assert.equal(collisions[0].id, "REMAKE-002");
  assert.deepEqual(collisions[0].titles.map((t) => t.title).sort(), ["这边的标题", "那边的标题"]);

  claim({ root, id: next, title: "占号", date: "2026-12-08" });
  assert.match(readFileSync(path.join(root, log), "utf8"), /### REMAKE-003：占号\n- 状态：proposed\n- 日期：2026-12-08\n- 规则集：\[TBD\]/);
  assert.equal(scan({ root: other }).next, "REMAKE-004", "the claim is visible from the other worktree at once");
  assert.match(check(root).problems.join("\n"), /REMAKE-003: 规则集 must be/, "an unfilled claim fails the gate");

  const cli = spawnSync(process.execPath, [path.join(scripts, "next-id.mjs"), "--root", root], { encoding: "utf8" });
  assert.equal(cli.status, 0, cli.stderr);
  assert.equal(cli.stdout, "REMAKE-004\n");
  assert.match(cli.stderr, /warning: REMAKE-002 already has different titles/);
});

test("setup-worktree.sh links the main checkout's ignored evidence, skips writable folders, keeps status clean", { skip: !hasGit }, () => {
  const root = committedProject();
  for (const [relative, text] of [
    ["ref/original/GAME.EXE", "original"],
    ["reverse/extracted/records.json", "{}"],
    ["reverse/work/scratch.bin", "rebuild me"],
  ]) {
    mkdirSync(path.dirname(path.join(root, relative)), { recursive: true });
    writeFileSync(path.join(root, relative), text);
  }
  const other = path.join(mkdtempSync(path.join(os.tmpdir(), "remake-wt-")), "wt");
  git(root, "worktree", "add", "-q", "-b", "side", other);
  const run = () => spawnSync("bash", ["scripts/setup-worktree.sh"], { cwd: other, encoding: "utf8" });
  const first = run();
  assert.equal(first.status, 0, first.stderr);
  assert.match(first.stdout, /链接 ref\/original/);
  assert.match(first.stdout, /链接 reverse\/extracted/);
  assert.doesNotMatch(first.stdout, /reverse\/work/);
  assert.equal(readFileSync(path.join(other, "reverse/extracted/records.json"), "utf8"), "{}");
  assert.equal(git(other, "status", "--porcelain"), "");
  const again = run();
  assert.equal(again.status, 0, again.stderr);
  assert.match(again.stdout, /已链接 0 项，2 项此前已链接/);
  assert.equal(spawnSync("bash", ["scripts/setup-worktree.sh"], { cwd: root, encoding: "utf8" }).status, 1, "refuses to run in the main checkout");
});
