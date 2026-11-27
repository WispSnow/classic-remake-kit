#!/usr/bin/env node
// Copy the project skeleton (templates/project/**) into a remake repository.
//
//   node scaffold.mjs --target <project dir> --title "<game title>" [--slug <slug>] [--date YYYY-MM-DD] [--dry-run]
//
// Never overwrites: files that already exist are reported and left alone, so it
// is safe to rerun on a project that has started. Placeholders {{GAME_TITLE}},
// {{PROJECT_SLUG}} and {{DATE}} are replaced in every copied file.

import { existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const TEMPLATE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "templates", "project");

function parseArgs(argv) {
  const args = { dryRun: false };
  for (let i = 0; i < argv.length; i += 1) {
    const flag = argv[i];
    if (flag === "--dry-run") args.dryRun = true;
    else if (["--target", "--title", "--slug", "--date"].includes(flag)) args[flag.slice(2)] = argv[(i += 1)];
    else {
      console.error(`unknown argument: ${flag}`);
      process.exit(2);
    }
  }
  if (!args.target || !args.title) {
    console.error('usage: node scaffold.mjs --target <dir> --title "<game title>" [--slug <slug>] [--date YYYY-MM-DD] [--dry-run]');
    process.exit(2);
  }
  return args;
}

export function slugify(title) {
  const ascii = title
    .normalize("NFKD")
    .replace(/[^\x00-\x7f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  // "天使帝國 II" would leave just "ii"; a slug that short identifies nothing.
  return ascii.replace(/-/g, "").length >= 3 ? ascii : "remake";
}

function listFiles(dir, base = dir) {
  const files = [];
  for (const name of readdirSync(dir).sort()) {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) files.push(...listFiles(full, base));
    else files.push(path.relative(base, full));
  }
  return files;
}

export function scaffold({ target, title, slug, date, dryRun = false }) {
  const values = {
    GAME_TITLE: title,
    PROJECT_SLUG: slug || slugify(title),
    DATE: date || new Date().toISOString().slice(0, 10),
  };
  if (!/^\d{4}-\d{2}-\d{2}$/.test(values.DATE)) throw new Error(`--date must be YYYY-MM-DD, got ${values.DATE}`);
  const root = path.resolve(target);
  const created = [];
  const skipped = [];
  const leftovers = [];
  for (const relative of listFiles(TEMPLATE_ROOT)) {
    const destination = path.join(root, relative);
    if (existsSync(destination)) {
      skipped.push(relative);
      continue;
    }
    const text = readFileSync(path.join(TEMPLATE_ROOT, relative), "utf8").replace(
      /\{\{(GAME_TITLE|PROJECT_SLUG|DATE)\}\}/g,
      (_, key) => values[key],
    );
    const unknown = text.match(/\{\{[A-Z_]+\}\}/g);
    if (unknown) leftovers.push(`${relative}: ${[...new Set(unknown)].join(", ")}`);
    if (!dryRun) {
      mkdirSync(path.dirname(destination), { recursive: true });
      writeFileSync(destination, text);
    }
    created.push(relative);
  }
  return { root, values, created, skipped, leftovers };
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const result = scaffold({ ...args, dryRun: args.dryRun });
  const verb = args.dryRun ? "would create" : "created";
  for (const file of result.created) console.log(`${verb}  ${file}`);
  for (const file of result.skipped) console.log(`kept     ${file} (already exists)`);
  for (const line of result.leftovers) console.warn(`warning: unreplaced placeholder in ${line}`);
  console.log(
    `\n${args.dryRun ? "dry run" : "done"}: ${result.created.length} ${verb}, ${result.skipped.length} kept` +
      ` — title "${result.values.GAME_TITLE}", slug "${result.values.PROJECT_SLUG}", date ${result.values.DATE}`,
  );
  if (!args.dryRun) {
    console.log("next: fill AGENTS.md and planning/STATUS.md, then run check-contracts.mjs --root " + JSON.stringify(result.root));
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
