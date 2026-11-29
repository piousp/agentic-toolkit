import assert from "node:assert/strict";
import { it } from "node:test";
import type { TestContext } from "node:test";

import { loadGrammars } from "../src/grammars.ts";
import { buildJvmImportGraph } from "../src/jvm-imports.ts";
import { openWorkspace } from "../src/workspace.ts";
import { makeRoot as makeTempRoot } from "../test-support/helpers.ts";

const grammars = await loadGrammars();

function makeRoot(t: TestContext, files: Record<string, string>): Promise<string> {
  return makeTempRoot(t, files, "refactor-report-jvm-imports-");
}

async function graphOf(t: TestContext, files: Record<string, string>) {
  const root = await makeRoot(t, files);
  return buildJvmImportGraph(await openWorkspace(root), grammars);
}

it("resolves a Java single-type import through the declared package, not the directory", async (t) => {
  const graph = await graphOf(t, {
    "lib/Ticket.java": "package acme.sales;\n\nclass Ticket {}\n",
    "app/Pick.java": "package acme.app;\n\nimport acme.sales.Ticket;\n\nclass Pick {}\n",
  });

  assert.deepEqual(graph.importersOf("lib/Ticket.java"), { count: 1, modules: ["app/Pick.java"] });
  assert.deepEqual(graph.importersOf("app/Pick.java"), { count: 0, modules: [] });
});

const SALES_JAVA = {
  "sales/Ticket.java": "package acme.sales;\n\npublic class Ticket {\n  static int FREE = 0;\n  class Line {}\n}\n",
  "sales/Order.java": "package acme.sales;\n\npublic class Order {}\n",
};

const ONE_FROM_PICK = { count: 1, modules: ["app/Pick.java"] };

it("resolves a Java wildcard import to every file of the package", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_JAVA,
    "app/Pick.java": "package acme.app;\n\nimport acme.sales.*;\n\nclass Pick {}\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.java"), ONE_FROM_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.java"), ONE_FROM_PICK);
});

it("resolves Java static imports to the type that owns the member", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_JAVA,
    "app/Pick.java": [
      "package acme.app;",
      "",
      "import static acme.sales.Ticket.FREE;",
      "import static acme.sales.Order.*;",
      "",
      "class Pick {}",
      "",
    ].join("\n"),
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.java"), ONE_FROM_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.java"), ONE_FROM_PICK);
});

it("resolves an import of a nested type to the file of its outer type", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_JAVA,
    "app/Pick.java": "package acme.app;\n\nimport acme.sales.Ticket.Line;\n\nclass Pick {}\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.java"), ONE_FROM_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.java"), { count: 0, modules: [] });
});

const SALES_SCALA = {
  "sales/Ticket.scala": "package acme.sales\n\nclass Ticket\n",
  "sales/Order.scala": "package acme.sales\n\nobject Order\n",
};

const ONE_FROM_SCALA_PICK = { count: 1, modules: ["app/Pick.scala"] };

it("resolves Scala selectors and renames to the files of the selected names", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.{Ticket, Order => Ord}\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.scala"), ONE_FROM_SCALA_PICK);
});

it("resolves a Scala wildcard import to every file of the package", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "app/Pick.scala": "package acme.app\n\nimport acme.sales._\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.scala"), ONE_FROM_SCALA_PICK);
});

it("resolves a Scala selector wildcard to every file of the package", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.{Ticket => T, _}\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Order.scala"), ONE_FROM_SCALA_PICK);
});

it("joins chained Scala package clauses into one package name", async (t) => {
  const graph = await graphOf(t, {
    "sales/Ticket.scala": "package acme\npackage sales\n\nclass Ticket\n",
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.Ticket\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
});

it("counts an import nested inside a Scala object", async (t) => {
  const graph = await graphOf(t, {
    "sales/Ticket.scala": "package acme.sales\n\nclass Ticket\n",
    "app/Pick.scala": "package acme.app\n\nobject Pick {\n  import acme.sales.Ticket\n  def c = new Ticket\n}\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
});

it("resolves a Scala import of a Java type", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_JAVA,
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.Ticket\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.java"), ONE_FROM_SCALA_PICK);
});

it("makes no edge for a same-package use, an external import or a self import", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_JAVA,
    "sales/Use.java": "package acme.sales;\n\nclass Use {\n  Ticket t;\n}\n",
    "app/Pick.java": "package acme.app;\n\nimport java.util.List;\n\nclass Pick {}\n",
    "solo/Solo.java": "package acme.solo;\n\nimport acme.solo.*;\n\nclass Solo {}\n",
  });

  for (const target of ["sales/Ticket.java", "sales/Order.java", "sales/Use.java", "app/Pick.java", "solo/Solo.java"]) {
    assert.deepEqual(graph.importersOf(target), { count: 0, modules: [] }, target);
  }
});

it("counts a wildcard import of a one-segment Java package", async (t) => {
  const graph = await graphOf(t, {
    "app/Foo.java": "package app;\n\npublic class Foo {}\n",
    "x/Bar.java": "package x;\n\nimport app.*;\n\nclass Bar {}\n",
  });

  assert.deepEqual(graph.importersOf("app/Foo.java"), { count: 1, modules: ["x/Bar.java"] });
});

const CONFIG = "package com.acme;\n\npublic class Config {}\n";

it("resolves a duplicated Java type to the module nearest to the importer", async (t) => {
  const graph = await graphOf(t, {
    "mod-a/src/com/acme/Config.java": CONFIG,
    "mod-b/src/com/acme/Config.java": CONFIG,
    "mod-a/src/app/A.java": "package app;\n\nimport com.acme.Config;\n\nclass A {}\n",
  });

  assert.deepEqual(graph.importersOf("mod-a/src/com/acme/Config.java"), { count: 1, modules: ["mod-a/src/app/A.java"] });
  assert.deepEqual(graph.importersOf("mod-b/src/com/acme/Config.java"), { count: 0, modules: [] });
});

it("resolves a package wildcard per type to the nearest module", async (t) => {
  const graph = await graphOf(t, {
    "mod-a/src/com/acme/Config.java": CONFIG,
    "mod-b/src/com/acme/Config.java": CONFIG,
    "mod-a/src/app/A.java": "package app;\n\nimport com.acme.*;\n\nclass A {}\n",
  });

  assert.deepEqual(graph.importersOf("mod-a/src/com/acme/Config.java"), { count: 1, modules: ["mod-a/src/app/A.java"] });
  assert.deepEqual(graph.importersOf("mod-b/src/com/acme/Config.java"), { count: 0, modules: [] });
});

it("does not index the types of a braced Scala package block", async (t) => {
  const graph = await graphOf(t, {
    "sales/Ticket.scala": "package acme.sales {\n  class Ticket\n}\n",
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.Ticket\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), { count: 0, modules: [] });
});

it("counts an import nested inside a Scala def", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "app/Pick.scala": "package acme.app\n\nobject Pick {\n  def c = { import acme.sales.Ticket; new Ticket }\n}\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
});

it("resolves the final wildcard of a selector list that renames a type to _ to the rest of the package", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "sales/Extra.scala": "package acme.sales\n\nclass Extra\n",
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.{Ticket, Order => _, _}\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
  assert.deepEqual(graph.importersOf("sales/Extra.scala"), ONE_FROM_SCALA_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.scala"), { count: 0, modules: [] });
});

it("does not count a type hidden by a Scala selector rename to underscore", async (t) => {
  const graph = await graphOf(t, {
    ...SALES_SCALA,
    "app/Pick.scala": "package acme.app\n\nimport acme.sales.{Ticket, Order => _}\n\nclass Pick\n",
  });

  assert.deepEqual(graph.importersOf("sales/Ticket.scala"), ONE_FROM_SCALA_PICK);
  assert.deepEqual(graph.importersOf("sales/Order.scala"), { count: 0, modules: [] });
});

it("does not reach a hidden type through the wildcard of the same selector list", async (t) => {
  const graph = await graphOf(t, {
    "p1/Target.scala": "package p1\n\nobject Target { def t = 1 }\n",
    "p1/Other.scala": "package p1\n\nobject Other { def o = 1 }\n",
    "p2/H.scala": "package p2\n\nimport p1.{Target => _, _}\n\nobject H { def h = 1 }\n",
  });

  assert.deepEqual(graph.importersOf("p1/Target.scala"), { count: 0, modules: [] });
  assert.deepEqual(graph.importersOf("p1/Other.scala"), { count: 1, modules: ["p2/H.scala"] });
});

it("breaks a tie between equally near duplicated types by sorted path", async (t) => {
  const graph = await graphOf(t, {
    "mod-a/src/com/acme/Config.java": CONFIG,
    "mod-b/src/com/acme/Config.java": CONFIG,
    "src/app/A.java": "package app;\n\nimport com.acme.Config;\n\nclass A {}\n",
  });

  assert.deepEqual(graph.importersOf("mod-a/src/com/acme/Config.java"), { count: 1, modules: ["src/app/A.java"] });
  assert.deepEqual(graph.importersOf("mod-b/src/com/acme/Config.java"), { count: 0, modules: [] });
});

it("resolves a Scala selector name to the nearest duplicated type", async (t) => {
  const config = "package com.acme\n\nclass Config\n";
  const graph = await graphOf(t, {
    "mod-a/src/com/acme/Config.scala": config,
    "mod-b/src/com/acme/Config.scala": config,
    "mod-b/src/app/A.scala": "package app\n\nimport com.acme.{Config}\n\nclass A\n",
  });

  assert.deepEqual(graph.importersOf("mod-b/src/com/acme/Config.scala"), { count: 1, modules: ["mod-b/src/app/A.scala"] });
  assert.deepEqual(graph.importersOf("mod-a/src/com/acme/Config.scala"), { count: 0, modules: [] });
});

it("makes no edge and does not throw for a one-identifier non-wildcard Java import", async (t) => {
  const graph = await graphOf(t, {
    "foo/Foo.java": "package acme.foo;\n\npublic class Foo {}\n",
    "app/Pick.java": "package acme.app;\n\nimport Foo;\n\nclass Pick {}\n",
  });

  assert.deepEqual(graph.importersOf("foo/Foo.java"), { count: 0, modules: [] });
  assert.deepEqual(graph.importersOf("app/Pick.java"), { count: 0, modules: [] });
});

it("counts an import of a member of a Scala package object", async (t) => {
  const graph = await graphOf(t, {
    "pp/package.scala": "package object pp {\n  case class X(a: Int)\n}\n",
    "other/User.scala": "package other\n\nimport pp.X\n\nobject U { val x = X(1) }\n",
  });

  assert.deepEqual(graph.importersOf("pp/package.scala"), { count: 1, modules: ["other/User.scala"] });
});

it("counts a wildcard import of a Scala package object", async (t) => {
  const graph = await graphOf(t, {
    "pp/package.scala": "package object pp {\n  case class X(a: Int)\n}\n",
    "other/User.scala": "package other\n\nimport pp._\n\nobject U { val x = X(1) }\n",
  });

  assert.deepEqual(graph.importersOf("pp/package.scala"), { count: 1, modules: ["other/User.scala"] });
});

it("places the members of a Scala package object under the file package", async (t) => {
  const graph = await graphOf(t, {
    "acme/package.scala": "package acme\n\npackage object pp {\n  class Y\n}\n",
    "other/User.scala": "package other\n\nimport acme.pp.Y\n\nobject U { val y = new Y }\n",
  });

  assert.deepEqual(graph.importersOf("acme/package.scala"), { count: 1, modules: ["other/User.scala"] });
});

it("indexes the package of a Java file that starts with a BOM and uses CRLF", async (t) => {
  const graph = await graphOf(t, {
    "lib/T.java": "\uFEFFpackage a.b;\r\n\r\npublic class T {}\r\n",
    "app/U.java": "package a.c;\r\nimport a.b.T;\r\npublic class U {}\r\n",
  });

  assert.deepEqual(graph.importersOf("lib/T.java"), { count: 1, modules: ["app/U.java"] });
});
