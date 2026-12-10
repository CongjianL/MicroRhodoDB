import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import {
  bundle, databaseFiles, detection, installCommands, reference, referenceSets, referenceSetAsset,
  RELEASE_DIR, sqlite, structureAssets, treeFiles, TREE_DIR,
} from "../../src/data/downloadCatalog";
import { RELEASE_LABEL } from "../../src/data/release";
import { WEB } from "./helpers";

const repo = resolve(WEB, "..");
const read = (path: string) => readFileSync(resolve(repo, path), "utf8");

it("publishes checksummed release paths and tracked direct downloads", () => {
  const sums = new Set(read(`${RELEASE_DIR}/SHA256SUMS`).trim().split("\n").map((line) => line.split("  ./")[1]));
  const direct = databaseFiles.filter((file) => "path" in file);
  for (const file of [sqlite, ...direct]) expect(sums.has(file.path), file.path).toBe(true);
  const tracked = new Set(execFileSync("git", ["ls-files"], { cwd: repo, encoding: "utf8" }).split("\n"));
  for (const file of direct) expect(tracked.has(`${RELEASE_DIR}/${file.path}`), file.path).toBe(true);
  for (const file of treeFiles) expect(tracked.has(`${TREE_DIR}/${file.path}`), file.path).toBe(true);
});

it("matches the published archive and identification bundle pins", () => {
  expect(JSON.parse(read("identify/src/mrdb_identify/bundles.json"))[RELEASE_LABEL]).toEqual({
    file: bundle.name, size: bundle.bytes, sha256: bundle.sha256,
  });
  const binaries = read("BINARIES.md");
  for (const set of referenceSets) {
    expect(binaries).toContain(`| \`${referenceSetAsset(set.level)}\` | ${set.records} | ${set.bytes} | \`${set.sha256}\` |`);
  }
  const releaseAssets = databaseFiles.filter((file) => "name" in file);
  for (const archive of [detection, reference, ...releaseAssets, ...structureAssets]) {
    expect(binaries).toContain(`| \`${archive.name}\` | ${archive.bytes} | \`${archive.sha256}\` |`);
  }
});

it("offers the package and image versions from pyproject.toml with the documented commands", () => {
  const version = read("identify/pyproject.toml").match(/^version = "([^"]+)"/m)![1];
  const commands = installCommands.map((block) => block.command);
  expect(commands.join("\n")).toContain(`pip install mrdb-identify==${version}`);
  expect(commands.join("\n")).toContain(`ghcr.io/congjianl/mrdb-identify:${version} `);
  expect(commands).toContain(`mrdb-identify fetch ${RELEASE_LABEL}`);
  const readme = read("README.md");
  for (const command of commands) expect(readme).toContain(command);
});
