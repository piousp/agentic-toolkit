/**
 * The seat adapter: the instructions one seat runs with, and the pair it runs on.
 *
 * Every seat the pipeline staffs is configured the same way, and this module is
 * where that is decided once: the instructions are the body of an AGENT.md
 * document, and the model is a provider and a model identifier read from two
 * environment variables named after the seat. Both are decided from arguments and
 * from nothing else, so a seat carries no provider, no model and no account of
 * its own.
 */

import type { ModelRef } from "@earendil-works/pi-durable";

import type { ModelLibrary } from "./agents.ts";
import type { Result } from "./schema.ts";

/** The delimiter that opens and closes a document's frontmatter block. */
const FRONTMATTER_DELIMITER = "---";

/**
 * The instructions a seat runs with: the body of its AGENT.md document, which is
 * what follows the frontmatter block that declares the seat.
 */
export function loadSeatPrompt(raw: string): Result<string> {
  const lines = raw.split("\n");
  if (lines[0]?.trim() !== FRONTMATTER_DELIMITER) {
    return { ok: true, value: raw.trim() };
  }
  const closing = lines.findIndex(
    (line, index) => index > 0 && line.trim() === FRONTMATTER_DELIMITER,
  );
  if (closing === -1) {
    return {
      ok: false,
      error: [
        {
          code: "SCHEMA_UNSUPPORTED",
          detail:
            "the seat prompt has an unterminated frontmatter block, so where its body starts cannot be located",
        },
      ],
    };
  }
  return { ok: true, value: lines.slice(closing + 1).join("\n").trim() };
}

// --- The pair a seat runs on ---

/**
 * The pair one seat runs with, read from the two variables named after the seat
 * itself. Both halves are required, and a pair the model client does not hold is
 * refused: no default is chosen and no other pair is substituted.
 */
export function resolveSeatModel(
  environment: Readonly<Record<string, string | undefined>>,
  library: ModelLibrary,
  seat: string,
): Result<ModelRef> {
  const providerVariable = `${seat}_PROVIDER`;
  const modelVariable = `${seat}_MODEL`;
  const provider = readVariable(environment, providerVariable);
  const modelId = readVariable(environment, modelVariable);
  const missing = [
    provider === undefined ? providerVariable : null,
    modelId === undefined ? modelVariable : null,
  ].filter((name): name is string => name !== null);
  if (provider === undefined || modelId === undefined) {
    return unavailable(
      `the seat ${seat} has no model configured: ${missing.join(" and ")} ${missing.length === 1 ? "is" : "are"} unset, and no default is chosen`,
    );
  }
  if (library.getModel(provider, modelId) === undefined) {
    return unavailable(
      `the model client holds no ${provider}/${modelId} for the seat ${seat}, and no other pair is substituted`,
    );
  }
  return { ok: true, value: { provider, modelId } };
}

/** One configuration variable, or undefined when it is absent, empty or blank. */
function readVariable(
  environment: Readonly<Record<string, string | undefined>>,
  name: string,
): string | undefined {
  const value = environment[name]?.trim() ?? "";
  return value.length === 0 ? undefined : value;
}

/** The refusal a seat without a usable model ends with. */
function unavailable(detail: string): Result<never> {
  return { ok: false, error: [{ code: "MODEL_UNAVAILABLE", detail }] };
}
