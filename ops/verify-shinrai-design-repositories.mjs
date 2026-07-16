#!/usr/bin/env node
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const lock = JSON.parse(readFileSync(resolve(root, "deploy/shinrai-design/repositories.lock.json"), "utf8"));
const entries = [lock.platform, ...Object.values(lock.editions)];

function git(args, cwd = root) {
  return execFileSync("git", args, { cwd, encoding: "utf8" }).trim();
}

function invariant(condition, message) {
  if (!condition) throw new Error(message);
}

for (const entry of entries) {
  const actual = git(["rev-parse", "HEAD"], resolve(root, entry.path));
  invariant(actual === entry.commit, `${entry.path} checkout ${actual} != lock ${entry.commit}`);
  const indexed = git(["ls-files", "-s", entry.path]).split(/\s+/)[1];
  invariant(indexed === entry.commit, `${entry.path} gitlink ${indexed} != lock ${entry.commit}`);
  const configuredUrl = git(["config", "-f", ".gitmodules", "--get", `submodule.${entry.path}.url`]);
  invariant(configuredUrl === entry.github, `${entry.path} GitHub URL is not canonical`);
}

const corporateRoot = resolve(root, lock.editions.corporate.path);
for (const vendor of Object.values(lock.corporate_vendors)) {
  const line = git(["ls-tree", "HEAD", vendor.path], corporateRoot);
  const commit = line.split(/\s+/)[2];
  invariant(commit === vendor.commit, `Corporate ${vendor.path} pin ${commit} != lock ${vendor.commit}`);
}

if (process.argv.includes("--remote")) {
  for (const entry of entries) {
    for (const [label, url] of [["GitHub", entry.github], ["Forgejo", entry.forgejo]]) {
      const remote = git(["ls-remote", url, "refs/heads/main"]).split(/\s+/)[0];
      invariant(remote === entry.commit, `${entry.path} ${label} main ${remote} != lock ${entry.commit}`);
    }
  }
}

console.log(`[shinrai-repositories] PASS: ${entries.length} repositories and ${Object.keys(lock.corporate_vendors).length} Corporate vendor pins`);
