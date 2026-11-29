import type { JvmLanguage, SyntaxNode } from "./grammars.ts";
import { ANONYMOUS_UNIT, type ComplexityUnit } from "./metrics.ts";

type Syntax = {
  isUnit(node: SyntaxNode): boolean;
  isDecisionPoint(node: SyntaxNode): boolean;
  continues(previous: SyntaxNode, next: SyntaxNode): boolean;
};

function isLambda(node: SyntaxNode): boolean {
  return node.type === "lambda_expression";
}

function unitName(node: SyntaxNode): string {
  if (isLambda(node)) return ANONYMOUS_UNIT;
  return node.childForFieldName("name")?.text ?? ANONYMOUS_UNIT;
}

const JAVA_DECISION_TYPES: ReadonlySet<string> = new Set([
  "if_statement",
  "catch_clause",
  "ternary_expression",
  "for_statement",
  "enhanced_for_statement",
  "while_statement",
  "do_statement",
]);

function isLogicalOperator(text: string | undefined): boolean {
  return text === "&&" || text === "||";
}

function isNonDefaultSwitchLabel(node: SyntaxNode): boolean {
  return node.type === "switch_label" && node.namedChildCount > 0;
}

function isJavaLogicalExpression(node: SyntaxNode): boolean {
  return node.type === "binary_expression" && isLogicalOperator(node.childForFieldName("operator")?.type);
}

function isJavaDecisionPoint(node: SyntaxNode): boolean {
  return (
    JAVA_DECISION_TYPES.has(node.type) || isNonDefaultSwitchLabel(node) || isJavaLogicalExpression(node)
  );
}

const JAVA: Syntax = {
  isUnit(node) {
    switch (node.type) {
      case "method_declaration":
        return node.childForFieldName("body") !== null;
      case "constructor_declaration":
      case "compact_constructor_declaration":
        return true;
      default:
        return false;
    }
  },
  isDecisionPoint: isJavaDecisionPoint,
  continues() {
    return false;
  },
};

const SCALA_DEFINITIONS = new Set([
  "function_definition",
  "function_declaration",
  "val_definition",
  "val_declaration",
  "var_definition",
  "var_declaration",
  "class_definition",
  "object_definition",
  "trait_definition",
  "enum_definition",
  "given_definition",
  "type_definition",
  "import_declaration",
]);

function endsWithLogicalOperator(node: SyntaxNode): boolean {
  let last: SyntaxNode = node;
  for (let child = last.lastChild; child !== null; child = last.lastChild) last = child;
  return last.type === "operator_identifier" && (last.text === "&&" || last.text === "||");
}

const SCALA_DECISION_TYPES: ReadonlySet<string> = new Set([
  "if_expression",
  "catch_clause",
  "while_expression",
  "do_while_expression",
  "for_expression",
]);

function isCountedCaseClause(node: SyntaxNode): boolean {
  if (node.type !== "case_clause") return false;
  const guarded = node.namedChildren.some((child) => child.type === "guard");
  return !(node.namedChildren[0]?.type === "wildcard" && !guarded);
}

// A guard on a case belongs to that case, which already counts once.
function isEnumeratorGuard(node: SyntaxNode): boolean {
  return node.type === "guard" && node.parent?.type === "enumerator";
}

function isScalaLogicalInfix(node: SyntaxNode): boolean {
  return node.type === "infix_expression" && isLogicalOperator(node.childForFieldName("operator")?.text);
}

// An operator ending its line parses as a postfix expression.
function isScalaLogicalPostfix(node: SyntaxNode): boolean {
  if (node.type !== "postfix_expression") return false;
  const operator = node.lastChild;
  return operator?.type === "operator_identifier" && isLogicalOperator(operator.text);
}

function isScalaDecisionPoint(node: SyntaxNode): boolean {
  return (
    SCALA_DECISION_TYPES.has(node.type) ||
    isCountedCaseClause(node) ||
    isEnumeratorGuard(node) ||
    isScalaLogicalInfix(node) ||
    isScalaLogicalPostfix(node)
  );
}

const SCALA: Syntax = {
  isUnit(node) {
    return node.type === "function_definition";
  },
  isDecisionPoint: isScalaDecisionPoint,
  // The grammar ends a brace-less def after a trailing operator and splits the chain into siblings.
  continues(previous, next) {
    return endsWithLogicalOperator(previous) && !SCALA_DEFINITIONS.has(next.type);
  },
};

const SYNTAX: Record<JvmLanguage, Syntax> = {
  java: JAVA,
  scala: SCALA,
};

type Chains = { readonly ends: Map<number, number>; readonly taken: Set<number> };

// For each unit among the siblings, the index of the last sibling it absorbs.
function chainsOf(syntax: Syntax, siblings: readonly SyntaxNode[]): Chains {
  const ends = new Map<number, number>();
  const taken = new Set<number>();
  for (let i = 0; i < siblings.length; i++) {
    if (!syntax.isUnit(siblings[i]!)) continue;
    let tail = siblings[i]!;
    let rowEnd = tail.endPosition.row;
    let end = i;
    for (let j = i + 1; j < siblings.length; j++) {
      const next = siblings[j]!;
      if (!next.isNamed || next.startPosition.row - rowEnd > 1) break;
      if (next.type !== "comment") {
        if (!syntax.continues(tail, next)) break;
        tail = next;
        end = j;
      }
      rowEnd = next.endPosition.row;
    }
    if (end > i) {
      ends.set(i, end);
      for (let j = i + 1; j <= end; j++) taken.add(j);
      i = end;
    }
  }
  return { ends, taken };
}

function decisionPoints(syntax: Syntax, unit: SyntaxNode, absorbed: readonly SyntaxNode[]): number {
  let count = 0;
  // Iterative: a 7000-term chain overflows a recursive walk (test/deep-nesting.test.ts).
  const stack: SyntaxNode[] = [unit];
  for (const node of absorbed) {
    if (syntax.isDecisionPoint(node)) count += 1;
    stack.push(node);
  }
  for (let node = stack.pop(); node !== undefined; node = stack.pop()) {
    const children = node.children;
    const { taken } = chainsOf(syntax, children);
    for (let i = children.length - 1; i >= 0; i--) {
      const child = children[i]!;
      if (taken.has(i) || syntax.isUnit(child)) continue;
      if (syntax.isDecisionPoint(child)) count += 1;
      stack.push(child);
    }
  }
  return count;
}

type Frame = { node: SyntaxNode; enclosed: boolean; absorbed: readonly SyntaxNode[] };

export function jvmUnitsOf(language: JvmLanguage, root: SyntaxNode): readonly ComplexityUnit[] {
  const syntax = SYNTAX[language];
  const units: ComplexityUnit[] = [];
  // Iterative: a 7000-term chain overflows a recursive walk (test/deep-nesting.test.ts).
  const stack: Frame[] = [{ node: root, enclosed: false, absorbed: [] }];
  for (let frame = stack.pop(); frame !== undefined; frame = stack.pop()) {
    const { node, enclosed, absorbed } = frame;
    const lambda = isLambda(node);
    const unit = syntax.isUnit(node);
    if (unit || (lambda && !enclosed)) {
      units.push({
        name: unitName(node),
        start_line: node.startPosition.row + 1,
        complexity: 1 + decisionPoints(syntax, node, absorbed),
      });
    }
    const inside = enclosed || unit || lambda;
    const children = node.children;
    const { ends, taken } = chainsOf(syntax, children);
    for (let i = children.length - 1; i >= 0; i--) {
      const end = ends.get(i);
      stack.push({
        node: children[i]!,
        enclosed: inside || taken.has(i),
        absorbed: end === undefined ? [] : children.slice(i + 1, end + 1),
      });
    }
  }
  return units;
}
