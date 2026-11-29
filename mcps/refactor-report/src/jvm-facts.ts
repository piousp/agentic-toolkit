import type { JvmLanguage, SyntaxNode } from "./grammars.ts";

export type JvmImport = {
  readonly segments: readonly string[];
  readonly wildcard: boolean;
  // Scala only: names hidden by `X => _` in the same selector list as the wildcard.
  readonly hidden: readonly string[];
};
export type JvmFileFacts = {
  readonly packageName: string;
  // Names relative to packageName; a package object member is "pp.Member".
  readonly types: readonly string[];
  readonly imports: readonly JvmImport[];
};

const JAVA_TYPES: ReadonlySet<string> = new Set([
  "class_declaration",
  "interface_declaration",
  "enum_declaration",
  "record_declaration",
  "annotation_type_declaration",
]);
const SCALA_TYPES: ReadonlySet<string> = new Set([
  "class_definition",
  "object_definition",
  "trait_definition",
]);

function typeNames(root: SyntaxNode, kinds: ReadonlySet<string>): string[] {
  const names: string[] = [];
  for (const child of root.namedChildren) {
    const name = kinds.has(child.type) ? child.childForFieldName("name") : null;
    if (name !== null) names.push(name.text);
  }
  return names;
}

function dotted(text: string): string[] {
  return text.split(".").filter((segment) => segment !== "");
}

function javaImport(node: SyntaxNode): JvmImport | null {
  const path = node.namedChildren.find((child) => child.type === "scoped_identifier" || child.type === "identifier");
  if (path === undefined) return null;
  const wildcard = node.namedChildren.some((child) => child.type === "asterisk");
  return { segments: dotted(path.text), wildcard, hidden: [] };
}

function selectorImports(path: readonly string[], selectors: SyntaxNode): JvmImport[] {
  const imports: JvmImport[] = [];
  const hidden: string[] = [];
  for (const item of selectors.namedChildren) {
    if (item.type === "arrow_renamed_identifier" && item.childForFieldName("alias")?.type === "wildcard") {
      const hiddenName = item.childForFieldName("name");
      if (hiddenName?.type === "identifier") hidden.push(hiddenName.text);
      continue;
    }
    const name = item.type === "identifier" ? item : item.childForFieldName("name");
    if (name?.type === "identifier") {
      imports.push({ segments: [...path, name.text], wildcard: false, hidden: [] });
    } else if (item.type === "namespace_wildcard") {
      imports.push({ segments: path, wildcard: true, hidden });
    }
  }
  return imports;
}

function scalaImports(node: SyntaxNode): JvmImport[] {
  const imports: JvmImport[] = [];
  let path: string[] = [];
  let pending = false;
  const flush = (): void => {
    if (pending) imports.push({ segments: path, wildcard: false, hidden: [] });
    path = [];
    pending = false;
  };
  for (const child of node.children) {
    if (child.type === "identifier") {
      path.push(child.text);
      pending = true;
    } else if (child.type === "namespace_wildcard") {
      imports.push({ segments: path, wildcard: true, hidden: [] });
      pending = false;
    } else if (child.type === "namespace_selectors") {
      imports.push(...selectorImports(path, child));
      pending = false;
    } else if (child.type === ",") {
      flush();
    }
  }
  flush();
  return imports;
}

function javaFacts(root: SyntaxNode): JvmFileFacts {
  const declaration = root.namedChildren.find((child) => child.type === "package_declaration");
  const packageName =
    declaration?.namedChildren.find((child) => child.type === "scoped_identifier" || child.type === "identifier")?.text ?? "";
  const imports: JvmImport[] = [];
  for (const child of root.namedChildren) {
    if (child.type !== "import_declaration") continue;
    const found = javaImport(child);
    if (found !== null) imports.push(found);
  }
  return { packageName, types: typeNames(root, JAVA_TYPES), imports };
}

function scalaFacts(root: SyntaxNode): JvmFileFacts {
  const packages: string[] = [];
  const imports: JvmImport[] = [];
  for (const child of root.namedChildren) {
    if (child.type === "package_clause" && child.childForFieldName("body") === null) {
      const name = child.namedChildren.find((part) => part.type === "package_identifier");
      if (name !== undefined) packages.push(name.text);
    }
  }
  for (const node of root.descendantsOfType("import_declaration")) {
    imports.push(...scalaImports(node));
  }
  const types = typeNames(root, SCALA_TYPES);
  for (const child of root.namedChildren) {
    const name = child.type === "package_object" ? child.childForFieldName("name") : null;
    const body = name === null ? null : child.childForFieldName("body");
    if (name !== null && body !== null) types.push(...typeNames(body, SCALA_TYPES).map((member) => `${name.text}.${member}`));
  }
  return { packageName: packages.join("."), types, imports };
}

export function jvmFactsOf(language: JvmLanguage, root: SyntaxNode): JvmFileFacts {
  return language === "java" ? javaFacts(root) : scalaFacts(root);
}
