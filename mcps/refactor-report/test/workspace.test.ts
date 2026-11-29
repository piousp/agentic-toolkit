import assert from "node:assert/strict";
import { chmod, mkdtemp, symlink, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { it } from "node:test";
import type { TestContext } from "node:test";

import { languageOf, openWorkspace } from "../src/workspace.ts";
import type { WorkspaceError } from "../src/workspace.ts";
import { makeRoot as makeTempRoot } from "../test-support/helpers.ts";

function makeRoot(t: TestContext, files: Record<string, string>): Promise<string> {
  return makeTempRoot(t, files, "refactor-report-ws-");
}

it("reads a TypeScript file inside the root and returns its text", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const workspace = await openWorkspace(root);

  assert.equal(await workspace.readText("src/ticket.ts"), "export const ticket = 1;\n");
});

it("rejects an absolute path before reading anything", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const workspace = await openWorkspace(root);
  // This absolute path does not exist: a reader would answer FILE_UNREADABLE, so
  // PATH_OUTSIDE_ROOT proves the rejection happens before any read.
  const outside = path.join(tmpdir(), "refactor-report-absent-file.ts");

  await assert.rejects(() => workspace.readText(outside), { code: "PATH_OUTSIDE_ROOT" });
});

it("rejects an existing file reached by climbing out of the root", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const sibling = await mkdtemp(path.join(tmpdir(), "refactor-report-out-"));
  t.after(() => rm(sibling, { recursive: true, force: true }));
  await writeFile(path.join(sibling, "sneaky.ts"), "export const sneaky = 1;\n", "utf8");
  const escape = path.relative(root, path.join(sibling, "sneaky.ts"));
  const workspace = await openWorkspace(root);

  assert.equal(escape.startsWith(".."), true);
  await assert.rejects(() => workspace.readText(escape), { code: "PATH_OUTSIDE_ROOT" });
});

it("rejects a symlink inside the root whose target lives outside it", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const sibling = await mkdtemp(path.join(tmpdir(), "refactor-report-link-"));
  t.after(() => rm(sibling, { recursive: true, force: true }));
  await writeFile(path.join(sibling, "secret.ts"), "export const secret = 1;\n", "utf8");
  await symlink(path.join(sibling, "secret.ts"), path.join(root, "src/alias.ts"));
  const workspace = await openWorkspace(root);

  await assert.rejects(() => workspace.readText("src/alias.ts"), { code: "PATH_OUTSIDE_ROOT" });
});

it("reports FILE_UNREADABLE for a file the process cannot read", async (t) => {
  const root = await makeRoot(t, { "src/locked.ts": "export const locked = 1;\n" });
  await chmod(path.join(root, "src/locked.ts"), 0o000);
  const workspace = await openWorkspace(root);

  await assert.rejects(() => workspace.readText("src/locked.ts"), { code: "FILE_UNREADABLE" });
});

it("reports FILE_UNREADABLE for a path inside the root that does not exist", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const workspace = await openWorkspace(root);

  await assert.rejects(() => workspace.readText("src/absent.ts"), { code: "FILE_UNREADABLE" });
});

it("names an unsupported extension instead of reading the file", async (t) => {
  const root = await makeRoot(t, {
    "src/notes.js": "export const notes = 1;\n",
    "src/view.tsx": "export const view = 1;\n",
  });
  const workspace = await openWorkspace(root);

  await assert.rejects(
    () => workspace.readText("src/notes.js"),
    (error: WorkspaceError) =>
      error.code === "LANGUAGE_UNSUPPORTED" && error.paths === undefined,
  );
  assert.equal(await workspace.readText("src/view.tsx"), "export const view = 1;\n");
});

it("reads Java and Scala sources and refuses a Scala script and an sbt build", async (t) => {
  const root = await makeRoot(t, {
    "src/Ticket.java": "class Ticket {}\n",
    "src/Order.scala": "class Order\n",
    "tools/gen.sc": "println(1)\n",
    "build.sbt": "name := \"x\"\n",
  });
  const workspace = await openWorkspace(root);

  assert.equal(await workspace.readText("src/Ticket.java"), "class Ticket {}\n");
  assert.equal(await workspace.readText("src/Order.scala"), "class Order\n");
  await assert.rejects(() => workspace.readText("tools/gen.sc"), { code: "LANGUAGE_UNSUPPORTED" });
  await assert.rejects(() => workspace.readText("build.sbt"), { code: "LANGUAGE_UNSUPPORTED" });
});

it("maps each measured extension to its language and everything else to null", () => {
  for (const name of ["a.ts", "a.tsx", "a.mts", "a.cts"]) {
    assert.equal(languageOf(name), "typescript", name);
  }
  assert.equal(languageOf("src/A.java"), "java");
  assert.equal(languageOf("src/A.scala"), "scala");
  for (const name of ["a.js", "a.sc", "build.sbt", "Makefile"]) {
    assert.equal(languageOf(name), null, name);
  }
});

it("enumerates source files while skipping node_modules, dist, .git, target, .bsp, .metals and .bloop", async (t) => {
  const root = await makeRoot(t, {
    "src/ticket.ts": "export const ticket = 1;\n",
    "src/deep/view.tsx": "export const view = 1;\n",
    "node_modules/pkg/index.ts": "export const dep = 1;\n",
    "dist/index.ts": "export const built = 1;\n",
    ".git/config": "[core]\n",
    "target/A.java": "class A {}\n",
    "project/target/B.scala": "class B\n",
    "mod/target/C.java": "class C {}\n",
    ".bsp/sbt.json": "{}\n",
    ".metals/readonly/V.scala": "class V\n",
    "mod/.metals/X.scala": "class X\n",
    ".bloop/B.java": "class B {}\n",
  });
  const workspace = await openWorkspace(root);

  assert.deepEqual(await workspace.listFiles(), ["src/deep/view.tsx", "src/ticket.ts"]);
});

it("does not enumerate a symlink whose target lives outside the root", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": "export const ticket = 1;\n" });
  const sibling = await mkdtemp(path.join(tmpdir(), "refactor-report-guard-"));
  t.after(() => rm(sibling, { recursive: true, force: true }));
  await writeFile(path.join(sibling, "secret.ts"), "export const secret = 1;\n", "utf8");
  await symlink(path.join(sibling, "secret.ts"), path.join(root, "src/alias.ts"));
  await symlink(sibling, path.join(root, "vendor"));
  const workspace = await openWorkspace(root);

  assert.deepEqual(await workspace.listFiles(), ["src/ticket.ts"]);
});
