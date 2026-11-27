import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const script = path.resolve(here, "../../plugins/classic-remake/skills/remake-enhance/scripts/generate-from-manifest.example.mjs");
const example = path.resolve(here, "../../plugins/classic-remake/skills/remake-enhance/templates/hd-manifest.example.json");
const sha = (data) => createHash("sha256").update(data).digest("hex");

function fixture() {
  const root = mkdtempSync(path.join(os.tmpdir(), "manifest-"));
  mkdirSync(path.join(root, "public/assets/original"), { recursive: true });
  mkdirSync(path.join(root, "export/portraits/hero"), { recursive: true });
  writeFileSync(path.join(root, "public/assets/original/hero.png"), "ORIGINAL");
  writeFileSync(path.join(root, "export/portraits/hero/loop.mp4"), "VIDEO");
  const manifest = {
    kind: "hd-manifest",
    version: 1,
    layer: "portraits-hd",
    entries: [
      {
        id: "portrait/hero",
        original: { path: "public/assets/original/hero.png", sha256: sha("ORIGINAL") },
        files: [{ path: "portraits/hero/loop.mp4", sha256: sha("VIDEO"), role: "idle" }],
        timing: { frames: 124, fps: 24 },
      },
    ],
  };
  writeFileSync(path.join(root, "export/hd-manifest.json"), JSON.stringify(manifest));
  return root;
}

const run = (root, extra = []) =>
  spawnSync(process.execPath, [script, "--manifest", path.join(root, "export/hd-manifest.json"), "--root", root,
    "--out", path.join(root, "src/hd.generated.ts"), ...extra], { encoding: "utf8" });

test("generates a typed module from a valid manifest", () => {
  const root = fixture();
  const result = run(root);
  assert.equal(result.status, 0, result.stderr);
  const text = readFileSync(path.join(root, "src/hd.generated.ts"), "utf8");
  assert.match(text, /export const HD_LAYER = "portraits-hd" as const;/);
  assert.match(text, /"portrait\/hero"/);
  assert.match(text, /"idle": \{\s+"path": "portraits\/hero\/loop.mp4"/);
  assert.equal(run(root).stdout.includes("up to date"), true);
});

test("refuses when the original changed", () => {
  const root = fixture();
  writeFileSync(path.join(root, "public/assets/original/hero.png"), "EDITED");
  const result = run(root);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /changed since the manifest was made/);
});

test("refuses missing deliverables and escaping paths together", () => {
  const root = fixture();
  const manifestPath = path.join(root, "export/hd-manifest.json");
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  manifest.entries[0].files.push({ path: "../../outside.mp4", role: "talk" });
  manifest.entries[0].files.push({ path: "portraits/hero/missing.webp", role: "poster" });
  writeFileSync(manifestPath, JSON.stringify(manifest));
  const result = run(root);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /escapes/);
  assert.match(result.stderr, /missing.webp not found/);
});

test("refuses a leftover file nobody references", () => {
  const root = fixture();
  writeFileSync(path.join(root, "export/portraits/hero/old-loop.mp4"), "STALE");
  const result = run(root);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /unreferenced file .*old-loop.mp4/);
});

test("the illustrative example is refused unless explicitly allowed", () => {
  const root = mkdtempSync(path.join(os.tmpdir(), "manifest-example-"));
  const result = spawnSync(process.execPath, [script, "--manifest", example, "--root", root, "--out", path.join(root, "x.ts")], {
    encoding: "utf8",
  });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /illustrative/);
});

test("refuses impossible timing values", () => {
  const root = fixture();
  const file = path.join(root, "export/hd-manifest.json");
  const manifest = JSON.parse(readFileSync(file, "utf8"));
  manifest.entries[0].timing = { frames: -10, fps: 0, narrationMs: "6s" };
  writeFileSync(file, JSON.stringify(manifest));
  const result = run(root);
  assert.equal(result.status, 1);
  assert.match(result.stderr, /timing.frames must be a positive integer/);
  assert.match(result.stderr, /timing.fps must be above 0/);
  assert.match(result.stderr, /timing.narrationMs must be a non-negative number/);
});

test("unknown or valueless arguments are refused instead of swallowed", () => {
  const root = fixture();
  const unknown = run(root, ["--import", "tmp/export"]);
  assert.equal(unknown.status, 2);
  assert.match(unknown.stderr, /unknown argument: --import/);
  const valueless = spawnSync(process.execPath, [script, "--manifest", "--root", root], { encoding: "utf8" });
  assert.equal(valueless.status, 2);
  assert.match(valueless.stderr, /--manifest needs a value/);
});
