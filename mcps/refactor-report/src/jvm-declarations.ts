import type { JvmLanguage, SyntaxNode } from "./grammars.ts";
import type { SymbolDeclaration, SymbolKind } from "./parse.ts";

const NODE_KINDS: Record<JvmLanguage, Readonly<Record<string, SymbolKind>>> = {
  java: {
    class_declaration: "class",
    interface_declaration: "class",
    enum_declaration: "class",
    record_declaration: "class",
    method_declaration: "function",
    constructor_declaration: "function",
    compact_constructor_declaration: "function",
  },
  scala: {
    class_definition: "class",
    object_definition: "class",
    trait_definition: "class",
    function_definition: "function",
    function_declaration: "function",
  },
};

export function jvmDeclarationsOf(
  language: JvmLanguage,
  root: SyntaxNode,
): readonly SymbolDeclaration[] {
  const kinds = NODE_KINDS[language];
  return root.descendantsOfType(Object.keys(kinds)).flatMap((node) => {
    const kind = kinds[node.type];
    const name = node.childForFieldName("name")?.text;
    return kind === undefined || name === undefined || name === ""
      ? []
      : [{ kind, name, start_line: node.startPosition.row + 1 }];
  });
}
