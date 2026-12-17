import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import {
  bundle, databaseFiles, detection, installCommands, reference, referenceSets, referenceSetAsset,
  databaseCommand, structureAssets, treeFiles, TREE_DIR,
} from "../../src/data/downloadCatalog";
import { RELEASE_LABEL, IDENTIFY_LABEL } from "../../src/data/release";
import { WEB } from "./helpers";

const repo = resolve(WEB, "..");
const read = (path: string) => readFileSync(resolve(repo, path), "utf8");

it("publishes checksummed release paths and tracked direct downloads", () => {
  const pins = read("BINARIES.md");
  const data = JSON.parse(read(`web/public/data/${RELEASE_LABEL}/downloads.json`));
  // The Database section offers the sequences FASTA, the core and audit files, the Parquet archive and both
  // dictionaries. BINARIES.md also pins MicroRhodoDB-Env v0.3.0, a separate database that the website does not offer
  // or read.
  expect(databaseFiles.map((file) => file.path)).toEqual([
    "microrhododb_v2.0.0_sequences.fasta", "db/microrhododb_v2.0.0.sqlite", "db/microrhododb_v2.0.0_audit.sqlite", "microrhododb_v2.0.0_parquet.tar.gz",
    "data_dictionary_v200.tsv", "data_dictionary_audit_v200.tsv",
  ]);
  expect(data.release_files.map((file: {path: string}) => file.path)).toEqual([...databaseFiles.map((file) => file.path), "db/microrhododb_env_v0.3.0.sqlite"]);
  for (const file of data.release_files) {
    expect(pins).toContain(`| \`releases/${RELEASE_LABEL}/${file.path}\` | ${file.bytes} | \`${file.sha256}\` |`);
    expect(file.url).toMatch(/releases\/download\/v2\.0\.0\//);
  }
  const tracked = new Set(execFileSync("git", ["ls-files"], { cwd: repo, encoding: "utf8" }).split("\n"));
  for (const file of databaseFiles) expect(tracked.has(`releases/${RELEASE_LABEL}/${file.path}`), file.path).toBe(false);
  for (const file of treeFiles) expect(tracked.has(`${TREE_DIR}/${file.path}`), file.path).toBe(true);
});

it("matches the published archive and identification bundle pins", () => {
  expect(JSON.parse(read("identify/src/mrdb_identify/bundles.json"))[IDENTIFY_LABEL]).toEqual({
    file: bundle.name, size: bundle.bytes, sha256: bundle.sha256,
  });
  const binaries = read("BINARIES.md");
  for (const set of referenceSets) {
    expect(binaries).toContain(`| \`${referenceSetAsset(set.level)}\` | ${set.records} | ${set.bytes} | \`${set.sha256}\` |`);
  }
  expect(databaseCommand.command).toBe("pip install microrhododb==2.0.0");
  for (const archive of [detection, reference, ...structureAssets]) {
    expect(binaries).toContain(`| \`${archive.name}\` | ${archive.bytes} | \`${archive.sha256}\` |`);
  }
});

it("offers the package and image versions from pyproject.toml with the documented commands", () => {
  const version = read("identify/pyproject.toml").match(/^version = "([^"]+)"/m)![1];
  const commands = installCommands.map((block) => block.command);
  expect(commands.join("\n")).toContain(`pip install mrdb-identify==${version}`);
  expect(commands.join("\n")).toContain(`ghcr.io/congjianl/mrdb-identify:${version} `);
  expect(commands).toContain(`mrdb-identify fetch ${IDENTIFY_LABEL}`);
  const readme = read("README.md");
  for (const command of commands) expect(readme).toContain(command);
});
