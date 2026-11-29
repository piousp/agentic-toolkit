import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { it } from "node:test";
import { fileURLToPath } from "node:url";

// Digests from: shasum -a 256 node_modules/tree-sitter-{java,scala}/tree-sitter-*.wasm
// web-tree-sitter evals JavaScript embedded in a grammar wasm (em_asm sections); neither
// pinned grammar carries them, so a swapped or tampered file must be noticed.
const PINNED = [
  {
    specifier: "tree-sitter-java/tree-sitter-java.wasm",
    sha256: "4fdeac4ca6ca089f06c6f7e562abcac1733cd465728cc7031ebb73c2019122c4",
  },
  {
    specifier: "tree-sitter-scala/tree-sitter-scala.wasm",
    sha256: "b7ec2bb29c19827abcefd18ed5cb5a43596009f96a5d53c5b9d1f9676d7521c3",
  },
];
const EVAL_MARKERS = ["__em_js__", "__start_em_asm"];

for (const { specifier, sha256 } of PINNED) {
  const bytes = readFileSync(fileURLToPath(import.meta.resolve(specifier)));

  it(`${specifier} matches its pinned sha256`, () => {
    assert.equal(createHash("sha256").update(bytes).digest("hex"), sha256);
  });

  for (const marker of EVAL_MARKERS) {
    it(`${specifier} embeds no ${marker} section`, () => {
      assert.equal(bytes.includes(marker), false);
    });
  }
}
