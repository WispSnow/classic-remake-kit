// Repository hygiene for the plugin itself: skill frontmatter, links, script references, privacy.
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const plugin = path.join(repo, "plugins/classic-remake");
const skillsDir = path.join(plugin, "skills");
const { checkLinks } = await import(path.join(skillsDir, "remake-bootstrap/scripts/check-contracts.mjs"));

const walk = (dir, keep) => {
  const out = [];
  for (const name of readdirSync(dir)) {
    if ([".git", "node_modules", "__pycache__"].includes(name)) continue;
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) out.push(...walk(full, keep));
    else if (keep(full)) out.push(full);
  }
  return out;
};

const skills = readdirSync(skillsDir).filter((name) => existsSync(path.join(skillsDir, name, "SKILL.md")));

test("the plugin ships the four skills", () => {
  assert.deepEqual(skills.sort(), ["genai-backend", "remake-bootstrap", "remake-enhance", "remake-slice"]);
});

for (const skill of skills) {
  test(`${skill}: frontmatter names the skill and describes it`, () => {
    const text = readFileSync(path.join(skillsDir, skill, "SKILL.md"), "utf8");
    const front = text.match(/^---\n([\s\S]*?)\n---\n/);
    assert.ok(front, "SKILL.md must start with YAML frontmatter");
    assert.match(front[1], new RegExp(`^name: ${skill}$`, "m"));
    const description = front[1].split(/^description:/m)[1] ?? "";
    const flat = description.replace(/^\s*>-?\s*$/m, "").replace(/\s+/g, " ").trim();
    assert.ok(flat.length > 80, "description too short to trigger reliably");
    assert.ok(flat.length <= 1024, `description is ${flat.length} characters; keep it within 1024`);
  });

  test(`${skill}: every scripts/ path it mentions exists`, () => {
    const text = readFileSync(path.join(skillsDir, skill, "SKILL.md"), "utf8");
    const mentioned = new Set([...text.matchAll(/scripts\/([\w./-]+\.(?:py|mjs))/g)].map((m) => m[1]));
    for (const file of mentioned) {
      const local = path.join(skillsDir, skill, "scripts", file);
      assert.ok(existsSync(local), `${skill}/SKILL.md mentions scripts/${file}, which does not exist`);
    }
  });
}

test("relative links in all plugin and repository docs resolve", () => {
  const files = walk(repo, (file) => file.endsWith(".md"));
  const { problems, count } = checkLinks(repo, files, ["tmp"]);
  assert.deepEqual(problems, []);
  assert.ok(count > 50);
});

test("no private data or local paths in shipped files", () => {
  const files = walk(repo, (file) => /\.(md|json|mjs|py|txt)$/.test(file) || path.basename(file) === ".gitignore");
  const rules = [
    [/\/Users\/[A-Za-z]/, "absolute macOS home path"],
    [/\/home\/[a-z][\w-]*\//, "absolute Linux home path"],
    [/[\w.+-]+@[\w-]+\.(com|me|org|net|io)\b/, "email address"],
    [/\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b/, "private network address"],
    // This repository is public under WispSnow; any other repository of that account stays out.
    [/angel2-assets|WispSnow(?!\/classic-remake-kit(?![\w-]))|ubuntu-ws/i, "private repository or host name"],
    [/\b(?:sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b/, "credential-looking token"],
  ];
  const hits = [];
  for (const file of files) {
    if (file.endsWith("plugin-docs.test.mjs")) continue;
    const text = readFileSync(file, "utf8");
    for (const [pattern, label] of rules) {
      const match = text.match(pattern);
      if (match) hits.push(`${path.relative(repo, file)}: ${label} (${match[0]})`);
    }
  }
  assert.deepEqual(hits, []);
});
