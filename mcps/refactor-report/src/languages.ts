import type { Grammars } from "./grammars.ts";
import { jvmDeclarationsOf } from "./jvm-declarations.ts";
import { jvmUnitsOf } from "./jvm-units.ts";
import { measureFile, metricsOf } from "./metrics.ts";
import type { FileMetrics } from "./metrics.ts";
import type { MeasureLanguage } from "./contracts.ts";
import { declarationsOf, parseSource } from "./parse.ts";
import type { SymbolDeclaration } from "./parse.ts";
import { WorkspaceError, languageOf } from "./workspace.ts";

type MeasuredSource = { language: MeasureLanguage; metrics: FileMetrics };

export function measureSource(
  relativePath: string,
  text: string,
  grammars: Grammars,
): MeasuredSource {
  const language = languageOf(relativePath);
  if (language === "typescript") {
    return { language, metrics: measureFile(relativePath, text) };
  }
  if (language === "java" || language === "scala") {
    const { units, parseError } = grammars[language].withTree(text, (root) => ({
      units: jvmUnitsOf(language, root),
      parseError: root.hasError,
    }));
    return { language, metrics: metricsOf(relativePath, text, units, parseError) };
  }
  throw new WorkspaceError(
    "LANGUAGE_UNSUPPORTED",
    `${relativePath} has no supported language for measuring`,
    [relativePath],
  );
}

export function declarationsIn(
  relativePath: string,
  text: string,
  grammars: Grammars,
): readonly SymbolDeclaration[] {
  const language = languageOf(relativePath);
  if (language === "typescript") {
    return declarationsOf(parseSource(relativePath, text));
  }
  if (language === "java" || language === "scala") {
    return grammars[language].withTree(text, (root) => jvmDeclarationsOf(language, root));
  }
  throw new WorkspaceError(
    "LANGUAGE_UNSUPPORTED",
    `${relativePath} has no supported language for reading declarations`,
    [relativePath],
  );
}
