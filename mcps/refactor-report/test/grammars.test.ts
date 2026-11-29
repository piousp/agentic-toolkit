import assert from "node:assert/strict";
import { it } from "node:test";

import { isJvmLanguage, loadGrammars } from "../src/grammars.ts";

const grammars = await loadGrammars();

it("reads a Java source into a tree rooted at program without an error", () => {
  const read = grammars.java.withTree("class Ticket {}\n", (root) => [root.type, root.hasError]);

  assert.deepEqual(read, ["program", false]);
});

it("reads a Scala source into a tree rooted at compilation_unit without an error", () => {
  const read = grammars.scala.withTree("object Ticket\n", (root) => [root.type, root.hasError]);

  assert.deepEqual(read, ["compilation_unit", false]);
});

it("returns the same handles when the grammars are loaded twice", async () => {
  assert.equal(await loadGrammars(), grammars);
});

it("isJvmLanguage accepts java and scala only", () => {
  assert.deepEqual(
    (["java", "scala", "typescript", null] as const).map(isJvmLanguage),
    [true, true, false, false],
  );
});
