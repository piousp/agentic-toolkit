import { isJvmLanguage } from "./grammars.ts";
import type { Grammars } from "./grammars.ts";
import { graphFrom } from "./imports.ts";
import type { ImportGraph } from "./imports.ts";
import { jvmFactsOf } from "./jvm-facts.ts";
import type { JvmFileFacts, JvmImport } from "./jvm-facts.ts";
import { languageOf } from "./workspace.ts";
import type { Workspace } from "./workspace.ts";

type Files = readonly [string, ...string[]];

type Index = {
  readonly byType: ReadonlyMap<string, Files>;
  readonly typesByPackage: ReadonlyMap<string, ReadonlyMap<string, Files>>;
};

function qualified(packageName: string, type: string): string {
  return packageName === "" ? type : `${packageName}.${type}`;
}

function indexTypes(facts: ReadonlyMap<string, JvmFileFacts>): Index {
  const byType = new Map<string, [string, ...string[]]>();
  const typesByPackage = new Map<string, Map<string, Files>>();
  const sorted = [...facts].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  for (const [file, fileFacts] of sorted) {
    for (const type of fileFacts.types) {
      const fqn = qualified(fileFacts.packageName, type);
      let candidates = byType.get(fqn);
      if (candidates === undefined) {
        candidates = [file];
        byType.set(fqn, candidates);
      } else candidates.push(file);
      const owner = fqn.includes(".") ? fqn.slice(0, fqn.lastIndexOf(".")) : "";
      const members = typesByPackage.get(owner);
      if (members === undefined) typesByPackage.set(owner, new Map([[fqn, candidates]]));
      else members.set(fqn, candidates);
    }
  }
  return { byType, typesByPackage };
}

function sharedDirectories(a: string, b: string): number {
  const left = a.split("/").slice(0, -1);
  const right = b.split("/").slice(0, -1);
  let shared = 0;
  while (shared < left.length && shared < right.length && left[shared] === right[shared]) shared += 1;
  return shared;
}

// Candidates arrive sorted, so a strict comparison keeps the first on a tie.
function nearest(candidates: Files, importer: string): string {
  let best = candidates[0];
  let bestShared = sharedDirectories(best, importer);
  for (const candidate of candidates.slice(1)) {
    const shared = sharedDirectories(candidate, importer);
    if (shared > bestShared) {
      best = candidate;
      bestShared = shared;
    }
  }
  return best;
}

// The longest indexed prefix covers nested types and static members.
function longestType(segments: readonly string[], index: Index, importer: string): string | undefined {
  for (let length = segments.length; length > 0; length -= 1) {
    const found = index.byType.get(segments.slice(0, length).join("."));
    if (found !== undefined) return nearest(found, importer);
  }
  return undefined;
}

function targetsOf(entry: JvmImport, index: Index, importer: string): readonly string[] {
  const type = longestType(entry.segments, index, importer);
  if (type !== undefined) return [type];
  if (!entry.wildcard) return [];
  const members = index.typesByPackage.get(entry.segments.join(".")) ?? new Map<string, Files>();
  const targets = new Set<string>();
  for (const [fqn, candidates] of members) {
    if (entry.hidden.includes(fqn.slice(fqn.lastIndexOf(".") + 1))) continue;
    targets.add(nearest(candidates, importer));
  }
  return [...targets];
}

export async function buildJvmImportGraph(
  workspace: Workspace,
  grammars: Grammars,
): Promise<ImportGraph> {
  const facts = new Map<string, JvmFileFacts>();
  for (const file of await workspace.listFiles()) {
    const language = languageOf(file);
    if (!isJvmLanguage(language)) continue;
    const text = await workspace.readText(file);
    facts.set(file, grammars[language].withTree(text, (root) => jvmFactsOf(language, root)));
  }

  const index = indexTypes(facts);
  const importers = new Map<string, Set<string>>();
  for (const [importer, fileFacts] of facts) {
    for (const entry of fileFacts.imports) {
      for (const target of targetsOf(entry, index, importer)) {
        if (target === importer) continue;
        const known = importers.get(target);
        if (known === undefined) importers.set(target, new Set([importer]));
        else known.add(importer);
      }
    }
  }

  return graphFrom(importers);
}
