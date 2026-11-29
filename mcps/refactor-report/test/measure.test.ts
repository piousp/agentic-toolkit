import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { it } from "node:test";
import type { TestContext } from "node:test";

import { measureResponseSchema } from "../src/contracts.ts";
import type { MeasureRequest } from "../src/contracts.ts";
import { errorResult } from "../src/errors.ts";
import { createGit } from "../src/git.ts";
import { loadGrammars } from "../src/grammars.ts";
import type { Git } from "../src/git.ts";
import { runMeasure } from "../src/measure.ts";
import { openWorkspace } from "../src/workspace.ts";
import { WorkspaceError } from "../src/workspace.ts";
import type { Workspace } from "../src/workspace.ts";
import { makeRoot as makeTempRoot } from "../test-support/helpers.ts";

const grammars = await loadGrammars();

function makeRoot(t: TestContext, files: Record<string, string>): Promise<string> {
  return makeTempRoot(t, files, "refactor-report-measure-");
}

async function depsOf(
  root: string,
): Promise<{ workspace: Workspace; git: ReturnType<typeof createGit>; grammars: typeof grammars }> {
  const workspace = await openWorkspace(root);
  return { workspace, git: createGit(workspace), grammars };
}

// The git adapter is the boundary the diff mode reads through, so the double
// answers the one listing each test pins and spawns nothing.
function diffGit(changed: readonly string[]): Git {
  return {
    resolveCommit: async (base) => `${base}-commit`,
    changedPaths: async () => [...changed],
    deletedPaths: async () => [],
    untrackedPaths: async () => [],
  };
}

it("reports every key the measure response documents", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/b.ts": "export function b(): number {\n  return 2;\n}\n",
    "README.md": "# tree\n",
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    await depsOf(root),
  );

  assert.deepEqual(Object.keys(result).sort(), [
    "files",
    "metricset",
    "root",
    "scope",
    "verb",
  ]);
  assert.equal(result.verb, "measure");
  assert.equal(result.metricset, "v2");

  assert.deepEqual(Object.keys(result.scope).sort(), [
    "area",
    "base",
    "base_commit",
    "files",
    "mode",
    "skipped",
  ]);
  assert.equal(result.scope.mode, "area");
  assert.deepEqual(result.scope.area, { kind: "repository" });
  assert.equal(result.scope.base, null);
  assert.equal(result.scope.base_commit, null);
  assert.deepEqual(result.scope.files, ["src/a.ts", "src/b.ts"]);
  assert.deepEqual(result.scope.skipped, []);

  assert.equal(result.files.length, 2);
  const [first] = result.files;
  assert.ok(first !== undefined);
  assert.deepEqual(Object.keys(first).sort(), [
    "evidence",
    "functions",
    "importers",
    "language",
    "loc",
    "max_complexity",
    "parse_error",
    "path",
    "sha256",
  ]);
  assert.equal(first.path, "src/a.ts");
  assert.equal(first.language, "typescript");
  assert.equal(typeof first.sha256, "string");
  assert.match(first.sha256 ?? "", /^[0-9a-f]{64}$/);
  assert.equal(first.loc, 1);
  assert.equal(first.functions, 0);
  assert.equal(first.importers, 0);
  assert.deepEqual(first.max_complexity, { value: 0, unit: null, start_line: null });

  assert.deepEqual(Object.keys(first.evidence).sort(), [
    "functions",
    "importers",
    "loc",
    "max_complexity",
    "sha256",
  ]);
  for (const metric of ["loc", "functions", "max_complexity", "importers", "sha256"] as const) {
    assert.equal(typeof first.evidence[metric]?.command, "string", metric);
    assert.ok((first.evidence[metric]?.command.length ?? 0) > 0, metric);
  }
});

it("echoes the root as a dot instead of the absolute directory it resolved", async (t) => {
  const root = await makeRoot(t, { "src/a.ts": "export const a = 1;\n" });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    await depsOf(root),
  );

  assert.equal(result.root, ".");
});

it("serializes an answer and an error without the absolute directory it measured", async (t) => {
  const root = await makeRoot(t, { "src/a.ts": "export const a = 1;\n" });
  const deps = await depsOf(root);

  const answer = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    deps,
  );
  assert.equal(JSON.stringify(answer).includes(deps.workspace.root), false);

  const failure = await runMeasure(
    { scope: { mode: "area", area: { kind: "module", path: path.join(deps.workspace.root, "src") } } },
    deps,
  ).then(
    () => null,
    (error: unknown) => error as WorkspaceError,
  );
  assert.ok(failure !== null);

  const serialized = errorResult({
    code: failure.code,
    detail: failure.message,
    paths: failure.paths,
  });
  const text = serialized.content[0]?.text ?? "";
  assert.equal(text.includes(deps.workspace.root), false, text);
});

it("reports only the metrics the request selects", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/b.ts": "export function b(): number {\n  return 2;\n}\n",
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } }, select: ["loc"] },
    await depsOf(root),
  );

  assert.deepEqual(result.scope.files, ["src/a.ts", "src/b.ts"]);
  assert.deepEqual(
    result.files.map((file) => file.path),
    ["src/a.ts", "src/b.ts"],
  );
  for (const file of result.files) {
    assert.deepEqual(Object.keys(file).sort(), ["evidence", "language", "loc", "parse_error", "path"], file.path);
    assert.deepEqual(Object.keys(file.evidence), ["loc"], file.path);
    assert.equal(typeof file.evidence.loc?.command, "string", file.path);
  }
  assert.equal(result.files[0]?.loc, 1);
  assert.equal(result.files[1]?.loc, 3);
});

it("reports parse_error on every file entry and keeps it when metrics are selected", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/Broken.java": [
      "class Broken {",
      "  int pick(int x) {",
      "    if (x > 0) {",
      "      return 1;",
      "  }",
      "",
    ].join("\n"),
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } }, select: ["loc"] },
    await depsOf(root),
  );

  assert.deepEqual(
    result.files.map((file) => [file.path, file.parse_error]),
    [
      ["src/Broken.java", true],
      ["src/a.ts", false],
    ],
  );
  for (const file of result.files) {
    assert.equal(file.sha256, undefined, file.path);
    assert.equal(file.functions, undefined, file.path);
    assert.equal("sha256" in file, false, file.path);
    assert.equal("functions" in file, false, file.path);
  }
  measureResponseSchema.parse(result);
});

it("measures only the diff paths the request names", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/b.ts": "export function b(): number {\n  return 2;\n}\n",
  });
  const workspace = await openWorkspace(root);

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD", paths: ["src/b.ts"] } },
    { workspace, git: diffGit(["src/a.ts", "src/b.ts"]), grammars },
  );

  assert.equal(result.scope.mode, "diff");
  assert.deepEqual(result.scope.files, ["src/b.ts"]);
  assert.deepEqual(
    result.files.map((file) => file.path),
    ["src/b.ts"],
  );
  assert.equal(result.files[0]?.loc, 3);
});

it("refuses a diff path the resolved set does not hold", async (t) => {
  const root = await makeRoot(t, { "src/a.ts": "export const a = 1;\n" });
  const workspace = await openWorkspace(root);

  await assert.rejects(
    () =>
      runMeasure(
        { scope: { mode: "diff", base: "HEAD", paths: ["src/a.ts", "src/missing.ts"] } },
        { workspace, git: diffGit(["src/a.ts"]), grammars },
      ),
    (error: WorkspaceError) => {
      assert.equal(error.code, "PATH_NOT_IN_SCOPE");
      assert.deepEqual(error.paths, ["src/missing.ts"]);
      return true;
    },
  );
});

// R5: an entry that climbs out of the root with `..` is an escape once its segments
// are normalised, so it answers PATH_OUTSIDE_ROOT in the area selector and in the diff
// paths alike. A name that merely begins with dots stays inside the root and is
// measured, which is what a check against the leading characters would wrongly refuse.
it("refuses a selector path and a diff path that climb out of the root and measures a name that only begins with dots", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/..data.ts": "export const data = 1;\n",
  });
  const deps = await depsOf(root);

  await assert.rejects(
    () =>
      runMeasure(
        { scope: { mode: "area", area: { kind: "module", path: "../outside" } } },
        deps,
      ),
    (error: WorkspaceError) => {
      assert.equal(error.code, "PATH_OUTSIDE_ROOT");
      return true;
    },
  );

  await assert.rejects(
    () =>
      runMeasure(
        { scope: { mode: "diff", base: "HEAD", paths: ["../outside.ts"] } },
        { workspace: deps.workspace, git: diffGit(["src/a.ts"]), grammars },
      ),
    (error: WorkspaceError) => {
      assert.equal(error.code, "PATH_OUTSIDE_ROOT");
      return true;
    },
  );

  const inside = await runMeasure(
    { scope: { mode: "area", area: { kind: "module", path: "src/..data.ts" } } },
    deps,
  );
  assert.deepEqual(inside.scope.files, ["src/..data.ts"]);
  assert.deepEqual(
    inside.files.map((file) => file.path),
    ["src/..data.ts"],
  );
  assert.equal(inside.files[0]?.loc, 1);
});

it("refuses diff paths in an area request", async (t) => {
  const root = await makeRoot(t, { "src/a.ts": "export const a = 1;\n" });
  // The schema in front of the service refuses this shape, but the resolver owns
  // the code, so the request is modelled as the unvalidated payload on the wire.
  const request = JSON.parse(
    '{"scope":{"mode":"area","area":{"kind":"repository"},"paths":["src/a.ts"]}}',
  ) as MeasureRequest;

  const deps = await depsOf(root);

  await assert.rejects(() => runMeasure(request, deps), { code: "SCOPE_INVALID" });
});

const CONTENT_FIXTURE_ROOT = path.join(import.meta.dirname, "fixtures", "measure");

// R3: the digest is the one the gate recomputes from the manifest line
// "<sha256>  <path>", so the number is checkable with sha256sum and never needs the
// server to be believed about its own answer.
it("digests a file with the sha256 of its bytes so sha256sum reproduces the manifest", async () => {
  const workspace = await openWorkspace(CONTENT_FIXTURE_ROOT);

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } }, select: ["sha256"] },
    { workspace, git: createGit(workspace), grammars },
  );

  const [file] = result.files;
  assert.ok(file !== undefined);
  assert.equal(file.path, "content.ts");
  // sha256sum test/fixtures/measure/content.ts, computed with sha256sum from the
  // fixture bytes, never printed by the implementation.
  assert.equal(file.sha256, "6e744a688b8d540f55a69fd6bb851b19590d72d0a618fc6464ad77e03194a443");
});

// D9/R3: the digest is of the bytes on disk, so a legacy-encoded file that does not
// round-trip through utf8 still matches `shasum -a 256`.
it("digests a Latin-1 Java file with the sha256 of its bytes", async (t) => {
  const root = await makeRoot(t, {});
  const raw = Buffer.concat([
    Buffer.from("class Legacy { /* caf", "latin1"),
    Buffer.from([0xe9]),
    Buffer.from(" */ }\n", "latin1"),
  ]);
  await mkdir(path.join(root, "src"), { recursive: true });
  await writeFile(path.join(root, "src/Legacy.java"), raw);

  const response = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } }, select: ["sha256"] },
    await depsOf(root),
  );

  assert.equal(response.files[0]?.sha256, createHash("sha256").update(raw).digest("hex"));
});

it("keeps the digest of a CRLF file and of a BOM-prefixed file equal to the sha256 of their bytes", async (t) => {
  const root = await makeRoot(t, {});
  const crlf = Buffer.from("export const a = 1;\r\nexport const b = 2;\r\n", "utf8");
  const bom = Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), Buffer.from("export const c = 3;\n")]);
  await mkdir(path.join(root, "src"), { recursive: true });
  await writeFile(path.join(root, "src/crlf.ts"), crlf);
  await writeFile(path.join(root, "src/bom.ts"), bom);

  const response = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } }, select: ["sha256"] },
    await depsOf(root),
  );

  const digests = new Map(response.files.map((file) => [file.path, file.sha256]));
  assert.equal(digests.get("src/crlf.ts"), createHash("sha256").update(crlf).digest("hex"));
  assert.equal(digests.get("src/bom.ts"), createHash("sha256").update(bom).digest("hex"));
});

// D9: a tree above the ceiling is refused instead of measured in part, and the
// refusal lands before the first read so no partial report can reach the caller.
it("refuses a tree above the file limit before reading a single file", async (t) => {
  const root = await makeRoot(t, {
    "src/a.ts": "export const a = 1;\n",
    "src/b.ts": "export const b = 2;\n",
  });
  const workspace = await openWorkspace(root);
  const read: string[] = [];
  const counting = countingWorkspace(workspace, read);


  await assert.rejects(
    () =>
      runMeasure(
        { scope: { mode: "area", area: { kind: "repository" } } },
        { workspace: counting, git: createGit(workspace), grammars, maxFiles: 1 },
      ),
    (error: WorkspaceError) => {
      assert.equal(error.code, "FILES_OVER_LIMIT");
      return true;
    },
  );

  assert.deepEqual(read, []);
});

// The graphs are the costly reads of a measure: each is built only for a language the
// result holds and only when importers was asked for.
function countingWorkspace(
  workspace: Workspace,
  read: string[],
  unreadable: readonly string[] = [],
): Workspace {
  const track = (relative: string): void => {
    read.push(relative);
    if (unreadable.includes(relative)) {
      throw new WorkspaceError("FILE_UNREADABLE", `cannot read ${relative}`);
    }
  };
  return {
    root: workspace.root,
    listFiles: () => workspace.listFiles(),
    readText: async (relative) => {
      track(relative);
      return workspace.readText(relative);
    },
    readBytes: async (relative) => {
      track(relative);
      return workspace.readBytes(relative);
    },
  };
}

const GRAPH_TREE = {
  "src/a.ts": "export const a = 1;\n",
  "src/b.ts": 'import { a } from "./a";\nexport const b = a;\n',
  "src/Ticket.java": "package src;\npublic class Ticket {}\n",
};

it("does not read Java or Scala files to measure a TypeScript tree with importers selected", async (t) => {
  const root = await makeRoot(t, GRAPH_TREE);
  const workspace = await openWorkspace(root);
  const read: string[] = [];

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD", paths: ["src/a.ts", "src/b.ts"] } },
    {
      workspace: countingWorkspace(workspace, read),
      git: diffGit(["src/a.ts", "src/b.ts"]),
      grammars,
    },
  );

  assert.deepEqual(
    result.files.map((file) => [file.path, file.importers]),
    [
      ["src/a.ts", 1],
      ["src/b.ts", 0],
    ],
  );
  assert.deepEqual(
    read.filter((relative) => /\.(java|scala)$/.test(relative)),
    [],
  );
});

it("measures the TypeScript files of a tree whose Java file cannot be read", async (t) => {
  const root = await makeRoot(t, GRAPH_TREE);
  const workspace = await openWorkspace(root);

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD", paths: ["src/a.ts", "src/b.ts"] } },
    {
      workspace: countingWorkspace(workspace, [], ["src/Ticket.java"]),
      git: diffGit(["src/a.ts", "src/b.ts"]),
      grammars,
    },
  );

  assert.deepEqual(result.files.map((file) => file.path), ["src/a.ts", "src/b.ts"]);
});

it("does not build any graph when importers is not selected", async (t) => {
  const root = await makeRoot(t, GRAPH_TREE);
  const workspace = await openWorkspace(root);
  const read: string[] = [];

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD", paths: ["src/a.ts"] }, select: ["loc", "sha256"] },
    {
      workspace: countingWorkspace(workspace, read),
      git: diffGit(["src/a.ts"]),
      grammars,
    },
  );

  assert.deepEqual(result.files.map((file) => file.path), ["src/a.ts"]);
  assert.deepEqual(read, ["src/a.ts"]);
});

const UNITS_SOURCE = [
  "export class Ticket {",
  "  status(): number {",
  "    return 200;",
  "  }",
  "}",
  "",
  "export function parseTicket(raw: string): number {",
  '  if (raw === "") {',
  "    return 0;",
  "  }",
  "  return 1;",
  "}",
  "",
].join("\n");

// R3: the per-unit breakdown is the answer a symbol selector asks for, so it is
// reported there and in no other granularity: a module or repository report carries
// the file metrics without a list the caller would have to filter itself.
it("reports the measured units in symbol granularity and in no other", async (t) => {
  const root = await makeRoot(t, { "src/ticket.ts": UNITS_SOURCE });
  const deps = await depsOf(root);
  const units = [
    { name: "status", start_line: 2, complexity: 1 },
    { name: "parseTicket", start_line: 7, complexity: 2 },
  ];

  const byFunction = await runMeasure(
    {
      scope: {
        mode: "area",
        area: { kind: "function", path: "src/ticket.ts", symbol: "parseTicket" },
      },
    },
    deps,
  );
  assert.deepEqual(byFunction.files[0]?.units, units);

  const byClass = await runMeasure(
    { scope: { mode: "area", area: { kind: "class", path: "src/ticket.ts", symbol: "Ticket" } } },
    deps,
  );
  assert.deepEqual(byClass.files[0]?.units, units);

  const byModule = await runMeasure(
    { scope: { mode: "area", area: { kind: "module", path: "src" } } },
    deps,
  );
  assert.deepEqual(
    byModule.files.map((file) => "units" in file),
    [false],
  );

  const byRepository = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    deps,
  );
  assert.deepEqual(
    byRepository.files.map((file) => "units" in file),
    [false],
  );
});

it("measures the Java files of a repository with their own language and leaves Scala scripts and sbt builds out", async (t) => {
  const root = await makeRoot(t, {
    "src/Ticket.java": "public class Ticket {\n  int id() {\n    return 1;\n  }\n}\n",
    "src/Order.scala": "class Order {\n  def id: Int = 1\n}\n",
    "src/c.ts": "export const c = 1;\n",
    "build.sbt": 'name := "x"\n',
    "project/plugins.sbt": 'addSbtPlugin("a" % "b" % "1")\n',
    "tools/gen.sc": "println(1)\n",
    "target/X.java": "class X {}\n",
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    await depsOf(root),
  );

  assert.deepEqual(
    result.files.map((file) => [file.path, file.language]),
    [
      ["src/Order.scala", "scala"],
      ["src/Ticket.java", "java"],
      ["src/c.ts", "typescript"],
    ],
  );
});

it("skips a changed Scala script and sbt build as out of language scope and measures the changed Java file", async (t) => {
  const root = await makeRoot(t, {
    "src/Ticket.java": "public class Ticket {}\n",
    "src/Order.scala": "class Order\n",
    "build.sbt": 'name := "x"\n',
    "tools/gen.sc": "println(1)\n",
  });
  const workspace = await openWorkspace(root);

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD" } },
    { workspace, git: diffGit(["src/Ticket.java", "src/Order.scala", "build.sbt", "tools/gen.sc"]), grammars },
  );

  assert.deepEqual(result.scope.files, ["src/Order.scala", "src/Ticket.java"]);
  assert.deepEqual(result.scope.skipped, [
    { path: "build.sbt", reason: "out_of_language_scope" },
    { path: "tools/gen.sc", reason: "out_of_language_scope" },
  ]);
  assert.deepEqual(
    result.files.map((file) => [file.path, file.language]),
    [
      ["src/Order.scala", "scala"],
      ["src/Ticket.java", "java"],
    ],
  );
});

it("reports the importers of a Java file from the imports of the tree", async (t) => {
  const root = await makeRoot(t, {
    "lib/Ticket.java": "package acme.sales;\n\npublic class Ticket {}\n",
    "app/Pick.java": "package acme.app;\n\nimport acme.sales.Ticket;\n\npublic class Pick {}\n",
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    await depsOf(root),
  );

  assert.deepEqual(
    result.files.map((file) => [file.path, file.importers]),
    [
      ["app/Pick.java", 0],
      ["lib/Ticket.java", 1],
    ],
  );
});

it("reads the Java files of a Java-only scope when importers are selected", async (t) => {
  const root = await makeRoot(t, {
    "src/Ticket.java": "package acme.sales;\n\npublic class Ticket {}\n",
    "src/Pick.java": "package acme.app;\n\nimport acme.sales.Ticket;\n\npublic class Pick {}\n",
  });

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD", paths: ["src/Ticket.java", "src/Pick.java"] }, select: ["importers"] },
    { ...(await depsOf(root)), git: diffGit(["src/Ticket.java", "src/Pick.java"]) },
  );

  assert.deepEqual(
    result.files.map((file) => [file.path, file.importers]),
    [
      ["src/Pick.java", 0],
      ["src/Ticket.java", 1],
    ],
  );
});

it("does not enumerate a TypeScript file under target", async (t) => {
  const root = await makeRoot(t, {
    "src/app.ts": 'import { aim } from "./target/aim";\nexport const app = aim;\n',
    "src/target/aim.ts": "export const aim = 1;\n",
  });

  const result = await runMeasure(
    { scope: { mode: "area", area: { kind: "repository" } } },
    await depsOf(root),
  );

  assert.deepEqual(result.files.map((file) => file.path), ["src/app.ts"]);
});

const SKIPPED_DIRECTORY_TREE: Record<string, string> = {
  "src/App.java": "package acme.app;\nimport acme.gen.Aim;\nclass App {}\n",
  "src/target/Aim.java": "package acme.gen;\npublic class Aim {}\n",
  "src/app.ts": "import { aim } from './target/aim';\nexport const a = aim;\n",
  "src/target/aim.ts": "export const aim = 1;\n",
};

it("measures a changed file under a skipped directory with importers 0 in diff mode", async (t) => {
  const root = await makeRoot(t, SKIPPED_DIRECTORY_TREE);

  const result = await runMeasure(
    { scope: { mode: "diff", base: "HEAD" }, select: ["importers"] },
    { ...(await depsOf(root)), git: diffGit(["src/target/Aim.java", "src/target/aim.ts"]) },
  );

  assert.deepEqual(result.scope.skipped, []);
  assert.deepEqual(
    result.files.map((file) => [file.path, file.importers]),
    [
      ["src/target/Aim.java", 0],
      ["src/target/aim.ts", 0],
    ],
  );
});

for (const area of [
  { kind: "module", path: "src/target" },
  { kind: "function", path: "src/target/aim.ts", symbol: "aim" },
  { kind: "function", path: "src/target/Aim.java", symbol: "Aim" },
] as const) {
  it(`refuses a ${area.kind} selector naming ${area.path} under a skipped directory`, async (t) => {
    const root = await makeRoot(t, SKIPPED_DIRECTORY_TREE);

    await assert.rejects(
      async () => runMeasure({ scope: { mode: "area", area } }, await depsOf(root)),
      (error: WorkspaceError) => {
        assert.equal(error.code, "PATH_NOT_IN_SCOPE");
        return true;
      },
    );
  });
}
