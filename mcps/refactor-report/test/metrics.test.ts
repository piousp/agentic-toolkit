import assert from "node:assert/strict";
import path from "node:path";
import { it } from "node:test";

import { loadGrammars } from "../src/grammars.ts";
import { measureSource } from "../src/languages.ts";
import { measureFile } from "../src/metrics.ts";
import type { FileMetrics } from "../src/metrics.ts";
import { openWorkspace } from "../src/workspace.ts";

const grammars = await loadGrammars();

const FIXTURE_ROOT = path.join(import.meta.dirname, "fixtures", "metrics");

async function readFixture(name: string): Promise<string> {
  const workspace = await openWorkspace(FIXTURE_ROOT);
  return workspace.readText(name);
}

function complexityOf(metrics: FileMetrics, unit: string): number {
  const found = metrics.units.find((candidate) => candidate.name === unit);
  assert.ok(found !== undefined, `unit ${unit} is measured`);
  return found.complexity;
}

it("starts a unit with no decision point at complexity one", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "straightLine"), 1);
});

it("counts each if and each else if once", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "ifAndElseIf"), 3);
});

it("counts each case of a switch and leaves default out", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "switchCases"), 4);
});

it("counts each catch and leaves try out", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "guardedCatch"), 2);
});

it("counts &&, || and ?? each once", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "logicalOperators"), 4);
});

it("counts a ternary once", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "ternaryPick"), 2);
});

it("counts each optional chain once", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "optionalChain"), 4);
});

it("counts each loop once", async () => {
  const metrics = measureFile("branches.ts", await readFixture("branches.ts"));

  assert.equal(complexityOf(metrics, "everyLoop"), 6);
});

it("reports the lines of code and the function count of a file", async () => {
  const metrics = measureFile("shape.ts", await readFixture("shape.ts"));

  assert.equal(metrics.loc, 12);
  assert.equal(metrics.functions, 2);
});

it("names the most complex unit together with its start line", async () => {
  const metrics = measureFile("shape.ts", await readFixture("shape.ts"));

  assert.deepEqual(metrics.max_complexity, { value: 2, unit: "pickTicket", start_line: 3 });
});

it("keeps a nested unit out of its container complexity", async () => {
  const metrics = measureFile("nested.ts", await readFixture("nested.ts"));

  assert.equal(complexityOf(metrics, "container"), 1);
  assert.equal(complexityOf(metrics, "nested"), 3);
});

it("reports the lines of code and the function count of a Java file", async () => {
  const { metrics } = measureSource("Shape.java", await readFixture("Shape.java"), grammars);

  assert.equal(metrics.loc, 14);
  assert.equal(metrics.functions, 2);
});

it("names the most complex Java unit with its start line", async () => {
  const { metrics } = measureSource("Shape.java", await readFixture("Shape.java"), grammars);

  assert.deepEqual(metrics.max_complexity, { value: 2, unit: "pickTicket", start_line: 4 });
});

function unitsOf(name: string, text: string): Map<string, number> {
  const { metrics } = measureSource(name, text, grammars);
  return new Map(metrics.units.map((unit) => [unit.name, unit.complexity]));
}

it("counts each Java if and else if once", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.equal(units.get("ifAndElseIf"), 3);
});

it("counts each Java case label once and leaves default out", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.deepEqual([units.get("switchCases"), units.get("arrowSwitch")], [4, 3]);
});

it("counts each Java catch once, a multi-catch union included", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.deepEqual([units.get("guardedCatch"), units.get("twoCatches")], [2, 3]);
  assert.equal(units.get("unionCatch"), 2);
});

it("counts each Java && and || once", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.equal(units.get("mixedLogic"), 3);
});

it("counts a Java ternary once", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.equal(units.get("flagged"), 2);
});

it("counts each Java loop kind once", async () => {
  const units = unitsOf("Branches.java", await readFixture("Branches.java"));

  assert.equal(units.get("loops"), 5);
});

it("folds a Java lambda into its method and names a constructor by its class", async () => {
  const { metrics } = measureSource("Units.java", await readFixture("Units.java"), grammars);

  assert.deepEqual(metrics.units, [
    { name: "Units", start_line: 4, complexity: 2 },
    { name: "container", start_line: 8, complexity: 2 },
  ]);
  assert.equal(metrics.functions, 2);
});

it("keeps a Java lambda with no enclosing method as an anonymous unit and folds nested lambdas into it", () => {
  const { metrics } = measureSource(
    "F.java",
    "class F { java.util.function.Predicate<Integer> p = x -> { if (x > 0) { return true; } return false; }; }",
    grammars,
  );
  const nested = measureSource(
    "G.java",
    "class G { Runnable r = () -> { java.util.List.of(1).forEach(y -> { if (y > 0) { return; } }); }; }",
    grammars,
  );

  assert.deepEqual(
    metrics.units.map(({ name, complexity }) => ({ name, complexity })),
    [{ name: "(anonymous)", complexity: 2 }],
  );
  assert.equal(metrics.functions, 1);
  assert.deepEqual(
    nested.metrics.units.map(({ name, complexity }) => ({ name, complexity })),
    [{ name: "(anonymous)", complexity: 2 }],
  );
});

it("leaves bodiless Java methods out of the function count", async () => {
  const { metrics } = measureSource("Contract.java", await readFixture("Contract.java"), grammars);

  assert.deepEqual(
    metrics.units.map((unit) => unit.name),
    ["third", "closed"],
  );
  assert.equal(metrics.functions, 2);
});

it("measures a broken Java file instead of refusing it", async () => {
  const { metrics } = measureSource("Broken.java", await readFixture("Broken.java"), grammars);

  assert.equal(metrics.loc, 5);
  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.complexity]),
    [["pick", 2]],
  );
});

it("flags a Java file that does not parse", async () => {
  const broken = measureSource("Broken.java", await readFixture("Broken.java"), grammars);
  const clean = measureSource("Shape.java", await readFixture("Shape.java"), grammars);

  assert.equal(broken.metrics.parse_error, true);
  assert.equal(broken.metrics.loc, 5);
  assert.equal(clean.metrics.parse_error, false);
});

it("reports the lines of code and the function count of a Scala file", async () => {
  const { metrics } = measureSource("shape.scala", await readFixture("shape.scala"), grammars);

  assert.equal(metrics.loc, 13);
  assert.equal(metrics.functions, 2);
});

it("names the most complex Scala unit with its start line", async () => {
  const { metrics } = measureSource("shape.scala", await readFixture("shape.scala"), grammars);

  assert.deepEqual(metrics.max_complexity, { value: 2, unit: "pickTicket", start_line: 4 });
});

it("counts each Scala if and else if once", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("ifAndElseIf"), 3);
});

it("counts each Scala case and leaves a bare wildcard default out", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("matchCases"), 4);
});

it("counts a Scala catch once plus each non-default case inside it", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("caught"), 3);
});

it("counts each Scala && and || once", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("mixedLogic"), 3);
});

it("counts a Scala && or || at the end of a line like one inside the line", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("trailingOperators"), 3);
  assert.equal(units.get("inlineOperators"), 3);
  assert.equal(units.get("mixedTrailing"), 3);
});

it("counts each Scala loop kind once", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("loops"), 4);
});

it("counts a Scala for and each of its guards once", async () => {
  const units = unitsOf("branches.scala", await readFixture("branches.scala"));

  assert.equal(units.get("forGuards"), 4);
});

it("measures a Scala nested def as its own unit and folds a lambda into its def", async () => {
  const { metrics } = measureSource("units.scala", await readFixture("units.scala"), grammars);

  assert.deepEqual(metrics.units, [
    { name: "container", start_line: 4, complexity: 2 },
    { name: "nested", start_line: 5, complexity: 3 },
  ]);
});

it("keeps a Scala object-body lambda as an anonymous unit and folds a callback lambda into its def", () => {
  const standalone = measureSource(
    "o.scala",
    "object O { val f = (x: Int) => if (x > 0) 1 else 0 }",
    grammars,
  );
  const folded = measureSource(
    "d.scala",
    "object D { def run(xs: List[Int]): List[Int] = xs.map(x => if (x > 0) 1 else 0) }",
    grammars,
  );

  assert.deepEqual(
    standalone.metrics.units.map(({ name, complexity }) => ({ name, complexity })),
    [{ name: "(anonymous)", complexity: 2 }],
  );
  assert.equal(standalone.metrics.functions, 1);
  assert.deepEqual(
    folded.metrics.units.map(({ name, complexity }) => ({ name, complexity })),
    [{ name: "run", complexity: 2 }],
  );
});

it("leaves abstract Scala defs out of the units", () => {
  const { metrics } = measureSource(
    "contract.scala",
    "trait T { def a: Int; def b: Int = 1 }",
    grammars,
  );

  assert.equal(metrics.functions, 1);
});

it("measures a broken Scala file instead of refusing it", async () => {
  const { metrics } = measureSource("broken.scala", await readFixture("broken.scala"), grammars);

  assert.equal(metrics.loc, 4);
  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.complexity]),
    [["pick", 2]],
  );
});

it("measures a Java file with BOM and CRLF like a plain one", () => {
  const text =
    "\uFEFFpackage a.b;\r\n\r\nclass T {\r\n  int f(int x) {\r\n    if (x > 0) {\r\n      return 1;\r\n    }\r\n    return 0;\r\n  }\r\n}\r\n";

  const { metrics } = measureSource("T.java", text, grammars);

  assert.equal(metrics.parse_error, false);
  assert.equal(metrics.loc, 10);
  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.start_line, unit.complexity]),
    [["f", 4, 2]],
  );
});

it("flags a Scala file that does not parse", async () => {
  const broken = measureSource("broken.scala", await readFixture("broken.scala"), grammars);
  const clean = measureSource("shape.scala", await readFixture("shape.scala"), grammars);

  assert.equal(broken.metrics.parse_error, true);
  assert.equal(clean.metrics.parse_error, false);
});

it("counts every trailing && and || of a Scala chain, and a lone trailing operator", () => {
  const units = unitsOf(
    "chain.scala",
    [
      "object Chain {",
      "  def chain(a: Boolean, b: Boolean, c: Boolean) = {",
      "    a &&",
      "    b ||",
      "    c",
      "  }",
      "  def lone(a: Boolean, b: Boolean) = {",
      "    a ||",
      "    b",
      "  }",
      "}",
      "",
    ].join("\n"),
  );

  assert.equal(units.get("chain"), 3);
  assert.equal(units.get("lone"), 2);
});

it("counts a Java switch label with a when guard once and the && inside the guard", () => {
  const units = unitsOf(
    "Guards.java",
    [
      "class Guards {",
      "  int both(Object o, boolean x) {",
      "    switch (o) {",
      "      case String s when s.isEmpty() && x -> { return 1; }",
      "      case Integer i -> { return 2; }",
      "      default -> { return 0; }",
      "    }",
      "  }",
      "  int guardOnly(Object o) {",
      "    switch (o) {",
      "      case String s when s.isEmpty() -> { return 1; }",
      "      default -> { return 0; }",
      "    }",
      "  }",
      "  int patternLabel(Object o) {",
      "    switch (o) {",
      "      case String s: return 1;",
      "      default: return 0;",
      "    }",
      "  }",
      "}",
      "",
    ].join("\n"),
  );

  assert.equal(units.get("both"), 4);
  assert.equal(units.get("guardOnly"), 2);
  assert.equal(units.get("patternLabel"), 2);
});

it("leaves a bare case _ inside a Scala catch at the catch itself", () => {
  const units = unitsOf(
    "Caught.scala",
    "object Caught {\n  def bare(t: String) = try t.toInt catch {\n    case _ => 0\n  }\n}\n",
  );

  assert.equal(units.get("bare"), 2);
});

it("flags a TypeScript file that does not parse", async () => {
  const broken = measureSource("broken.ts", "export function ( {", grammars);
  const clean = measureSource("shape.ts", await readFixture("shape.ts"), grammars);

  assert.equal(broken.metrics.parse_error, true);
  assert.equal(clean.metrics.parse_error, false);
});

it("counts every && of a brace-less Scala def whose chain continues on the next lines", () => {
  const units = unitsOf(
    "Chain.scala",
    "object V {\n  def ok(x: Option[Int]): Boolean = x.isDefined &&\n    x.get > 0 &&\n    x.get < 10\n  def next(x: Int): Int = if (x > 0) 1 else 0\n}\n",
  );

  assert.deepEqual([...units], [
    ["ok", 3],
    ["next", 2],
  ]);
});

it("folds a lambda on a continuation line into the brace-less def", () => {
  const { metrics } = measureSource(
    "Lambda.scala",
    "object V {\n  def ok(x: Option[Int]): Boolean = x.isDefined &&\n    x.exists(v => v > 0 || v < -1) &&\n    x.get < 10\n}\n",
    grammars,
  );

  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.complexity]),
    [["ok", 4]],
  );
  assert.equal(metrics.functions, 1);
});

it("counts a nested brace-less def continuation in the nested def only", () => {
  const units = unitsOf(
    "Nested.scala",
    "object N {\n  def outer(y: Int): Boolean = {\n    def inner(z: Int): Boolean = z > 0 &&\n      z < 9 &&\n      z != 5\n    inner(y)\n  }\n}\n",
  );

  assert.deepEqual([...units], [
    ["outer", 1],
    ["inner", 3],
  ]);
});

it("detects the trailing operator at the end of the def, inside an if alternative", () => {
  const units = unitsOf(
    "Alternative.scala",
    "object V {\n  def ok(c: Boolean, d: Boolean, e: Boolean): Boolean = if (c) d else c &&\n    d &&\n    e\n}\n",
  );

  assert.deepEqual([...units], [["ok", 4]]);
});

it("keeps the chain across a trailing line comment", () => {
  const units = unitsOf(
    "Commented.scala",
    "object V {\n  def ok(a: Boolean, b: Boolean, c: Boolean): Boolean = a && // why\n    b &&\n    c\n}\n",
  );

  assert.deepEqual([...units], [["ok", 3]]);
});

it("does not continue a chain across a blank line", () => {
  const units = unitsOf(
    "Blank.scala",
    "object V {\n  def ok(a: Boolean, x: Boolean): Boolean = a &&\n\n  if (x) 1\n}\n",
  );

  assert.deepEqual([...units], [["ok", 2]]);
});

it("does not absorb a definition as the continuation", () => {
  const units = unitsOf(
    "Definition.scala",
    "object V {\n  def ok(a: Boolean): Boolean = a &&\n  def next(x: Int): Int = if (x > 0) 1 else 0\n}\n",
  );

  assert.deepEqual([...units], [
    ["ok", 2],
    ["next", 2],
  ]);
});

it("leaves a val initializer chain unmeasured and its lambda a unit", () => {
  const units = unitsOf(
    "Val.scala",
    "object V {\n  val ok = a &&\n    b.exists(v => v > 0) &&\n    c\n}\n",
  );

  assert.deepEqual([...units], [["(anonymous)", 1]]);
});
