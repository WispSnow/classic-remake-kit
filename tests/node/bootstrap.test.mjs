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

const freshProject = () => {
  const target = mkdtempSync(path.join(os.tmpdir(), "remake-"));
  scaffold({ target, title: "Example Quest II", date: "2026-11-26" });
  return target;
};
const check = (root) => checkProject({ root, decisions: "reverse/gdd/rule-decisions.md", status: "planning/STATUS.md", scratch: "tmp/" });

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
      "See REMAKE-077 for details. `REMAKE-088` in code is ignored.",
      "```",
      "[not a link](nowhere.md)",
      "```",
    ].join("\n"),
  );
  appendFileSync(path.join(root, "planning/STATUS.md"), "\n| 项目 | 状态 | 说明 |\n| --- | --- | --- |\n| X | done | bad |\n");
  const text = check(root).problems.join("\n");
  assert.match(text, /docs\/extra.md:1: broken link missing.md/);
  assert.match(text, /links into git-ignored tmp\//);
  assert.match(text, /REMAKE-077 is not in the decision log/);
  assert.doesNotMatch(text, /REMAKE-088|nowhere.md/);
  assert.match(text, /status "done" must be one of/);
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
