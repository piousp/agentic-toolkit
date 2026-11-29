import assert from "node:assert/strict";
import { it } from "node:test";

import { loadGrammars } from "../src/grammars.ts";
import { declarationsIn, measureSource } from "../src/languages.ts";

const grammars = await loadGrammars();

// Above the observed recursion limit: ~5500 terms in Java, ~6000 in Scala.
const TERMS = 7000;

const DEEP_JAVA =
  "class G { void m(int x) { String s = " +
  '"a" + '.repeat(TERMS) +
  '"a"; if (x > 0) { x = 1; } } }';

const DEEP_SCALA =
  "object G { def f(a: Int) = " +
  "a + ".repeat(TERMS) +
  "a\n  def g(x: Int) = if (x > 0) 1 else 0\n}";

it("measures a Java file with a 7000-term string concatenation", () => {
  const { metrics } = measureSource("G.java", DEEP_JAVA, grammars);

  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.complexity]),
    [["m", 2]],
  );
});

it("measures a Scala file with a 7000-term addition chain", () => {
  const { metrics } = measureSource("G.scala", DEEP_SCALA, grammars);

  assert.deepEqual(
    metrics.units.map((unit) => [unit.name, unit.complexity]),
    [
      ["f", 1],
      ["g", 2],
    ],
  );
});

it("resolves a function selector in a deeply nested Java file", () => {
  const found = declarationsIn("G.java", DEEP_JAVA, grammars).filter(
    (declaration) => declaration.kind === "function",
  );

  assert.deepEqual(
    found.map((declaration) => declaration.name),
    ["m"],
  );
});
