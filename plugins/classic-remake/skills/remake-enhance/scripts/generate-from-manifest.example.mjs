#!/usr/bin/env node
// Example generator: turn an enhancement manifest into a typed runtime module,
// refusing whenever the original it was made from has changed.
//
//   node generate-from-manifest.example.mjs --manifest export/hd-manifest.json \
//        --root <project dir> --out src/game/content/portrait-hd.generated.ts [--assets <dir>]
//
// Checks, all reported together before anything is written:
// - kind/version, unique entry ids, unique roles inside an entry;
// - every original exists under --root and still has the pinned sha256;
// - every deliverable exists under --assets (default: the manifest's folder)
//   and matches its sha256 when one is given;
// - no file under --assets is left unreferenced (dotfiles and the manifest excepted);
// - no path escapes its base folder;
// - timing, when present, is an object of non-negative numbers (frames a positive integer, fps above 0).
// It does NOT copy files into the asset pack (`--import` in the method docs) or inspect media (codec, tracks,
// size, frame count, duration): those depend on the project's formats and belong in the project's own generator.
// Copy this file into the project and adapt the output shape; keep the refusals.

const KNOWN_FLAGS = new Set(["--manifest", "--root", "--out", "--assets"]);

import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, readdirSync, realpathSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const HEX64 = /^[0-9a-f]{64}$/;

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--allow-illustrative") args.allowIllustrative = true;
    else if (KNOWN_FLAGS.has(flag) && i + 1 < argv.length && !argv[i + 1].startsWith("--")) args[flag.slice(2)] = argv[(i += 1)];
    else {
      console.error(KNOWN_FLAGS.has(flag) ? `${flag} needs a value` : `unknown argument: ${flag}`);
      process.exit(2);
    }
  }
  for (const required of ["manifest", "root", "out"]) {
    if (!args[required]) {
      console.error(`missing --${required}`);
      process.exit(2);
    }
  }
  return args;
}

const sha256 = (file) => createHash("sha256").update(readFileSync(file)).digest("hex");

function inside(base, relative, problems, label) {
  if (typeof relative !== "string" || relative === "" || path.isAbsolute(relative)) {
    problems.push(`${label}: path must be relative, got ${JSON.stringify(relative)}`);
    return null;
  }
  const resolved = path.resolve(base, relative);
  if (resolved !== base && !resolved.startsWith(base + path.sep)) {
    problems.push(`${label}: ${relative} escapes ${base}`);
    return null;
  }
  return resolved;
}

export function check(manifest, { root, assets, manifestPath = null, allowIllustrative = false }) {
  const problems = [];
  if (manifest.kind !== "hd-manifest" || manifest.version !== 1) {
    problems.push(`unsupported manifest: kind=${manifest.kind} version=${manifest.version}`);
    return { problems, entries: [] };
  }
  if (manifest.illustrative && !allowIllustrative) {
    problems.push("this manifest is marked illustrative (an example); export a real one from the workbench");
  }
  if (!Array.isArray(manifest.entries) || manifest.entries.length === 0) {
    problems.push("manifest has no entries");
    return { problems, entries: [] };
  }
  const seen = new Set();
  const entries = [];
  for (const entry of manifest.entries) {
    const label = `entry ${entry.id ?? "?"}`;
    if (typeof entry.id !== "string" || entry.id === "") problems.push(`${label}: missing id`);
    else if (seen.has(entry.id)) problems.push(`${label}: duplicate id`);
    seen.add(entry.id);

    const original = entry.original ?? {};
    if (!HEX64.test(original.sha256 ?? "")) problems.push(`${label}: original.sha256 must be 64 lowercase hex`);
    const originalPath = inside(root, original.path, problems, `${label} original`);
    if (originalPath) {
      if (!existsSync(originalPath)) problems.push(`${label}: original ${original.path} not found`);
      else if (HEX64.test(original.sha256 ?? "") && sha256(originalPath) !== original.sha256) {
        problems.push(`${label}: original ${original.path} changed since the manifest was made — re-review this entry`);
      }
    }

    const roles = new Set();
    const files = [];
    if (!Array.isArray(entry.files) || entry.files.length === 0) problems.push(`${label}: no files`);
    for (const file of entry.files ?? []) {
      const role = String(file.role ?? "main");
      if (roles.has(role)) problems.push(`${label}: duplicate role ${role}`);
      roles.add(role);
      const filePath = inside(assets, file.path, problems, `${label} file`);
      if (!filePath) continue;
      if (!existsSync(filePath)) {
        problems.push(`${label}: deliverable ${file.path} not found under ${assets}`);
        continue;
      }
      if (file.sha256 !== undefined) {
        if (!HEX64.test(file.sha256)) problems.push(`${label}: ${file.path} sha256 must be 64 lowercase hex`);
        else if (sha256(filePath) !== file.sha256) problems.push(`${label}: ${file.path} does not match its sha256`);
      }
      files.push({ role, path: file.path.split(path.sep).join("/"), sha256: file.sha256 ?? sha256(filePath) });
    }
    if (entry.timing !== undefined) {
      const timing = entry.timing;
      if (typeof timing !== "object" || timing === null || Array.isArray(timing)) {
        problems.push(`${label}: timing must be an object`);
      } else {
        for (const [key, value] of Object.entries(timing)) {
          if (typeof value !== "number" || !Number.isFinite(value) || value < 0) {
            problems.push(`${label}: timing.${key} must be a non-negative number, got ${JSON.stringify(value)}`);
          }
        }
        if ("frames" in timing && !(Number.isInteger(timing.frames) && timing.frames > 0)) {
          problems.push(`${label}: timing.frames must be a positive integer`);
        }
        if ("fps" in timing && !(typeof timing.fps === "number" && timing.fps > 0)) problems.push(`${label}: timing.fps must be above 0`);
      }
    }
    entries.push({ id: entry.id, original: original.path, files, timing: entry.timing ?? null });
  }

  // A file nobody references is either a forgotten deliverable or a stale one; both need a human.
  const referenced = new Set(
    entries.flatMap((entry) => entry.files.map((file) => path.resolve(assets, file.path))),
  );
  if (manifestPath) referenced.add(path.resolve(manifestPath));
  for (const file of listFiles(assets)) {
    if (!referenced.has(file)) problems.push(`unreferenced file under ${assets}: ${path.relative(assets, file)}`);
  }
  return { problems, entries };
}

function listFiles(dir) {
  if (!existsSync(dir)) return [];
  const out = [];
  for (const name of readdirSync(dir).sort()) {
    if (name.startsWith(".")) continue;
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) out.push(...listFiles(full));
    else out.push(full);
  }
  return out;
}

export function render(layer, entries, manifestRelative) {
  const body = Object.fromEntries(
    entries.map((entry) => [
      entry.id,
      {
        original: entry.original,
        files: Object.fromEntries(entry.files.map((file) => [file.role, { path: file.path, sha256: file.sha256 }])),
        ...(entry.timing ? { timing: entry.timing } : {}),
      },
    ]),
  );
  return [
    `// Generated by generate-from-manifest from ${manifestRelative}. Do not edit by hand:`,
    "// change the workbench export and rerun the generator.",
    "",
    `export const HD_LAYER = ${JSON.stringify(layer)} as const;`,
    "",
    `export const HD_ENTRIES = ${JSON.stringify(body, null, 2)} as const;`,
    "",
    "export type HdEntryId = keyof typeof HD_ENTRIES;",
    "",
  ].join("\n");
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const manifestPath = path.resolve(args.manifest);
  const root = path.resolve(args.root);
  const assets = path.resolve(args.assets ?? path.dirname(manifestPath));
  const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
  const { problems, entries } = check(manifest, { root, assets, manifestPath, allowIllustrative: args.allowIllustrative });
  if (problems.length) {
    console.error(`refusing to generate (${problems.length} problem(s)):`);
    for (const problem of problems) console.error(`  - ${problem}`);
    process.exit(1);
  }
  const out = path.resolve(args.out);
  const text = render(String(manifest.layer ?? "hd"), entries, path.relative(root, manifestPath).split(path.sep).join("/"));
  if (existsSync(out) && readFileSync(out, "utf8") === text) {
    console.log(`${path.relative(process.cwd(), out)} is up to date (${entries.length} entries)`);
    return;
  }
  mkdirSync(path.dirname(out), { recursive: true });
  writeFileSync(out, text);
  console.log(`wrote ${path.relative(process.cwd(), out)} (${entries.length} entries)`);
}

// Compare real paths: on macOS the temp folder (/var -> /private/var) and any symlinked checkout differ otherwise.
if (process.argv[1] && realpathSync(path.resolve(process.argv[1])) === realpathSync(fileURLToPath(import.meta.url))) {
  main();
}
