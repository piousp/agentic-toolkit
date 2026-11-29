import { fileURLToPath } from "node:url";

import { Language, Parser } from "web-tree-sitter";
import type { Node } from "web-tree-sitter";

import type { MeasureLanguage } from "./contracts.ts";

export type JvmLanguage = Exclude<MeasureLanguage, "typescript">;
export type SyntaxNode = Node;
export type Grammar = {
  readonly language: JvmLanguage;
  withTree<T>(text: string, read: (root: SyntaxNode) => T): T;
};
export type Grammars = Readonly<Record<JvmLanguage, Grammar>>;

const WASM_SPECIFIERS: Readonly<Record<JvmLanguage, string>> = {
  java: "tree-sitter-java/tree-sitter-java.wasm",
  scala: "tree-sitter-scala/tree-sitter-scala.wasm",
};

export function isJvmLanguage(language: MeasureLanguage | null): language is JvmLanguage {
  return language === "java" || language === "scala";
}

let loading: Promise<Grammars> | undefined;

async function load(): Promise<Grammars> {
  await Parser.init();
  const handles: Partial<Record<JvmLanguage, Grammar>> = {};
  for (const language of Object.keys(WASM_SPECIFIERS) as JvmLanguage[]) {
    const wasm = fileURLToPath(import.meta.resolve(WASM_SPECIFIERS[language]));
    const parser = new Parser();
    parser.setLanguage(await Language.load(wasm));
    handles[language] = Object.freeze({
      language,
      withTree<T>(text: string, read: (root: SyntaxNode) => T): T {
        const tree = parser.parse(text);
        if (tree === null) throw new Error(`the ${language} parser returned no tree`);
        try {
          // read must not return or retain a Node: the tree is deleted when it returns
          return read(tree.rootNode);
        } finally {
          tree.delete();
        }
      },
    });
  }
  return Object.freeze(handles) as Grammars;
}

export function loadGrammars(): Promise<Grammars> {
  loading ??= load();
  return loading;
}
