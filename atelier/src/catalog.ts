/**
 * The catalog: the providers the shell's generations run through, and where the
 * credentials those providers need come from.
 *
 * A caller declares its own providers in a JSON file named by an environment
 * variable, in the shape the model library already accepts: one entry per provider
 * with its base URL, its API, the variable its credential is read from, and the
 * models it serves. Each entry becomes a `Provider` through the library's own
 * `createProvider`, so the catalog is composed of the library's providers and not
 * of an adapter written here. Without that file the catalog is the one the library
 * ships, so the shell behaves exactly as it did before the file existed.
 *
 * Four things hold here:
 *
 * - The endpoint the file names is the endpoint the model carries. A model reaches
 *   the client with the base URL, the API and the identifiers the file declared,
 *   and nothing here rewrites them: a second endpoint the file did not name would
 *   be an account this repository was written on.
 * - The credential is resolved at request time and nowhere else. The catalog holds
 *   the NAME of the variable a provider's key is read from, or the directory of the
 *   harness's own auth store; the key itself is read when a request asks for it and
 *   is never captured, cached or written.
 * - Nothing here writes, echoes, logs or reports a credential. A refusal names the
 *   source that did not resolve and the file it came from, and never a value, so an
 *   error message can be pasted into a report.
 * - A configuration this build cannot honour fails closed with MODEL_UNAVAILABLE,
 *   the code the model boundary already blocks on, instead of falling back to a
 *   catalog the caller did not ask for.
 */

import { readFile } from "node:fs/promises";
import { join } from "node:path";

import type {
  Api,
  ApiKeyAuth,
  AuthContext,
  Credential,
  CredentialInfo,
  CredentialStore,
  Model,
  Models,
  OpenAICompletionsCompat,
  OpenAIResponsesCompat,
  ProviderStreams,
} from "@earendil-works/pi-ai";
import { createModels, createProvider } from "@earendil-works/pi-ai";
import { openAICompletionsApi } from "@earendil-works/pi-ai/api/openai-completions.lazy";
import { openAIResponsesApi } from "@earendil-works/pi-ai/api/openai-responses.lazy";
import { builtinModels } from "@earendil-works/pi-ai/providers/all";
import { CompatSchemasByApi } from "@earendil-works/pi-ai/providers/compat-schema";
import { compile } from "@earendil-works/pi-schema";

import type { Result, ValidationError } from "./schema.ts";

/** The variable that names the JSON file declaring this machine's providers. */
export const PROVIDERS_FILE_VARIABLE = "ATELIER_PROVIDERS_FILE";

/** The variable that names the directory of the harness's own auth store. */
export const AUTH_DIR_VARIABLE = "ATELIER_AUTH_DIR";

/** The file the harness keeps its credentials in, inside that directory. */
export const AUTH_FILE_NAME = "auth.json";

/**
 * The APIs a declared provider may name: the two the library ships an
 * implementation for that speak to a configured endpoint. A provider that names
 * another one is refused rather than vendored here.
 */
const SUPPORTED_APIS = ["openai-completions", "openai-responses"] as const;
type SupportedApi = (typeof SUPPORTED_APIS)[number];

/** The implementation of each supported API, loaded through the library's lazy wrappers. */
const API_IMPLEMENTATIONS: Readonly<Record<SupportedApi, () => ProviderStreams>> = {
  "openai-completions": openAICompletionsApi,
  "openai-responses": openAIResponsesApi,
};

/** The context window a model without one is given, as models.json documents it. */
const DEFAULT_CONTEXT_WINDOW = 128_000;

/** The output limit a model without one is given, as models.json documents it. */
const DEFAULT_MAX_TOKENS = 16_384;

/**
 * The compat flags a model may declare: the two APIs this shell supports each
 * publish their own set, and the flags are the library's, not this shell's.
 */
type DeclaredCompat = OpenAICompletionsCompat | OpenAIResponsesCompat;

/**
 * The library's own schema for each supported API's compat, compiled by the
 * library's own checker. The field names and their types are read from there and
 * from nowhere else: a name written here instead would be a flag the library
 * silently ignores, which is the quirk a file declares compat to remove.
 */
const COMPAT_VALIDATORS = {
  "openai-completions": compile(CompatSchemasByApi["openai-completions"]),
  "openai-responses": compile(CompatSchemasByApi["openai-responses"]),
} as const;

/** One provider a configuration declared: its id, and the variable its key is read from. */
export interface ConfiguredProvider {
  readonly id: string;
  /** The variable the provider's credential is read from, or null when it names none. */
  readonly apiKeyVariable: string | null;
}

/** The catalog the shell runs through, and what a configuration declared into it. */
export interface Catalog {
  readonly models: Models;
  /** The providers the configuration added, in the order it declared them. */
  readonly providers: readonly ConfiguredProvider[];
  /** The directory of the auth store the environment names, or null when it names none. */
  readonly authDirectory: string | null;
}

// --- The document a caller writes, one entry per provider ---

/** One model a provider declares, in the shape models.json accepts. */
interface DeclaredModel {
  readonly id: string;
  readonly name: string;
  readonly api: SupportedApi;
  readonly baseUrl: string;
  readonly input: readonly ("text" | "image")[];
  readonly cost: Model<Api>["cost"];
  readonly reasoning: boolean;
  readonly contextWindow: number;
  readonly maxTokens: number;
  readonly compat: DeclaredCompat | undefined;
}

/** One provider a file declares, resolved into the parts a `Provider` is built from. */
interface DeclaredProvider {
  readonly id: string;
  readonly name: string;
  readonly baseUrl: string;
  readonly apiKeyVariable: string | null;
  readonly models: readonly DeclaredModel[];
}

/** One configuration variable, or undefined when it is absent, empty or blank. */
function readVariable(
  environment: Readonly<Record<string, string | undefined>>,
  name: string,
): string | undefined {
  const value = environment[name]?.trim() ?? "";
  return value.length === 0 ? undefined : value;
}

/** The refusal a catalog this build cannot build ends with: the code the model boundary blocks on. */
function unavailable(detail: string): Result<never> {
  return { ok: false, error: [{ code: "MODEL_UNAVAILABLE", detail }] };
}

/** A detail that names where in the document a rule failed, and never what was written there. */
function at(path: string, rule: string): ValidationError {
  return { code: "MODEL_UNAVAILABLE", detail: `providers file: ${path} ${rule}` };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function stringAt(value: unknown): string | undefined {
  return typeof value === "string" && value.trim().length > 0 ? value : undefined;
}

function countAt(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0 ? value : undefined;
}

/** Whether a string is a URL this shell is willing to send a request to. */
function httpUrl(value: string): boolean {
  return /^https?:\/\/\S+$/.test(value);
}

// --- Parsing: the document, and the refusal each broken entry earns ---

/**
 * The variable one `apiKey` entry names, or undefined when it names no variable.
 *
 * Only `$NAME` and `${NAME}` are accepted. models.json also allows a literal key and
 * a `!command`; this shell accepts neither, because a credential that lives in a
 * configuration file is a credential in a file, and a credential produced by a
 * command runs code the catalog cannot vouch for. Both are refused without echoing
 * what the file held.
 */
function namedVariable(
  value: unknown,
  path: string,
  errors: ValidationError[],
): string | null | undefined {
  if (value === undefined) return null;
  const written = typeof value === "string" ? value.trim() : "";
  const match = /^\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))$/.exec(written);
  const name = match?.[1] ?? match?.[2];
  if (name === undefined) {
    errors.push(
      at(
        `${path}.apiKey`,
        "must name an environment variable as $NAME or ${NAME}; a literal key or a command is not a source this shell reads a credential from",
      ),
    );
    return undefined;
  }
  return name;
}

function apiAt(
  value: unknown,
  path: string,
  errors: ValidationError[],
): SupportedApi | undefined {
  if (value === undefined) return "openai-completions";
  const written = stringAt(value);
  const supported = SUPPORTED_APIS.find((api) => api === written);
  if (supported === undefined) {
    errors.push(
      at(
        `${path}.api`,
        `must be one of ${SUPPORTED_APIS.join(", ")}; this shell ships an implementation for those and vendors no other`,
      ),
    );
    return undefined;
  }
  return supported;
}

function baseUrlAt(
  value: unknown,
  path: string,
  errors: ValidationError[],
): string | undefined {
  const written = stringAt(value);
  if (written === undefined || !httpUrl(written)) {
    errors.push(at(path, "must be an http or https URL"));
    return undefined;
  }
  return written;
}

function costAt(
  value: unknown,
  path: string,
  errors: ValidationError[],
): Model<Api>["cost"] | undefined {
  if (!isRecord(value)) {
    errors.push(at(path, "must be an object holding input, output, cacheRead and cacheWrite"));
    return undefined;
  }
  const fields = ["input", "output", "cacheRead", "cacheWrite"] as const;
  const numbers: Record<string, number> = {};
  for (const field of fields) {
    const cost = value[field];
    if (typeof cost !== "number" || !Number.isFinite(cost) || cost < 0) {
      errors.push(at(`${path}.${field}`, "must be a number of US dollars per million tokens, and at least 0"));
      return undefined;
    }
    numbers[field] = cost;
  }
  return {
    input: numbers["input"] ?? 0,
    output: numbers["output"] ?? 0,
    cacheRead: numbers["cacheRead"] ?? 0,
    cacheWrite: numbers["cacheWrite"] ?? 0,
  };
}

function inputAt(
  value: unknown,
  path: string,
  errors: ValidationError[],
): readonly ("text" | "image")[] | undefined {
  if (value === undefined) return ["text"];
  if (!Array.isArray(value) || value.length === 0) {
    errors.push(at(path, 'must be a non-empty list holding "text", "image" or both'));
    return undefined;
  }
  const modalities: ("text" | "image")[] = [];
  for (const entry of value) {
    if (entry !== "text" && entry !== "image") {
      errors.push(at(path, 'must hold only "text" and "image"'));
      return undefined;
    }
    modalities.push(entry);
  }
  return modalities;
}

/** A path the library's checker reports as a JSON Pointer, as the dotted path a document uses. */
function pointerPath(pointer: string): string {
  if (pointer === "") return "";
  return pointer
    .split("/")
    .slice(1)
    .map((segment) => `.${segment}`)
    .join("");
}

/**
 * The compat one model declares, or the refusal its shape earns.
 *
 * A flag reaches the model only when the library's schema for the model's API
 * accepts it. A value of the wrong type would otherwise be read as an answer it is
 * not — `"false"` is truthy — and the request would carry the quirk the file meant
 * to remove. The refusal names the flag's path and never the value that failed.
 */
function compatAt(
  value: unknown,
  path: string,
  api: SupportedApi | undefined,
  errors: ValidationError[],
): DeclaredCompat | undefined {
  if (value === undefined) return undefined;
  // The refusal of the API is already recorded, and no schema can be chosen here.
  if (api === undefined) return undefined;
  const parsed = COMPAT_VALIDATORS[api].validate(value);
  if (parsed.ok) return parsed.value;
  const failure = parsed.errors[0];
  errors.push(
    at(
      `${path}${failure === undefined ? "" : pointerPath(failure.path)}`,
      failure === undefined
        ? "must be the compat the library declares for this API"
        : `${failure.message}, as the library declares it for this API`,
    ),
  );
  return undefined;
}

function modelAt(
  value: unknown,
  path: string,
  provider: { readonly api: SupportedApi; readonly baseUrl: string },
  errors: ValidationError[],
): DeclaredModel | undefined {
  if (!isRecord(value)) {
    errors.push(at(path, "must be an object describing one model"));
    return undefined;
  }
  const id = stringAt(value["id"]);
  if (id === undefined) {
    errors.push(at(`${path}.id`, "must be the model identifier the endpoint answers to"));
    return undefined;
  }
  const apiValue = value["api"];
  const api = apiAt(apiValue, path, errors);
  const baseUrlValue = value["baseUrl"];
  const baseUrl =
    baseUrlValue === undefined ? provider.baseUrl : baseUrlAt(baseUrlValue, `${path}.baseUrl`, errors);
  const cost = costAt(value["cost"], `${path}.cost`, errors);
  const input = inputAt(value["input"], `${path}.input`, errors);
  const refusalsBefore = errors.length;
  const compat = compatAt(value["compat"], `${path}.compat`, api, errors);
  // A compat that was declared and refused leaves no model: the flags the file
  // meant to apply would be missing from the request without a word.
  const compatRefused = errors.length !== refusalsBefore;
  const reasoningValue = value["reasoning"];
  if (reasoningValue !== undefined && typeof reasoningValue !== "boolean") {
    errors.push(at(`${path}.reasoning`, "must be true or false"));
  }
  const contextWindow =
    value["contextWindow"] === undefined
      ? DEFAULT_CONTEXT_WINDOW
      : countAt(value["contextWindow"]);
  if (contextWindow === undefined) {
    errors.push(at(`${path}.contextWindow`, "must be a whole number of tokens"));
  }
  const maxTokens =
    value["maxTokens"] === undefined ? DEFAULT_MAX_TOKENS : countAt(value["maxTokens"]);
  if (maxTokens === undefined) {
    errors.push(at(`${path}.maxTokens`, "must be a whole number of tokens"));
  }
  const name = stringAt(value["name"]) ?? id;
  if (
    api === undefined ||
    baseUrl === undefined ||
    cost === undefined ||
    input === undefined ||
    contextWindow === undefined ||
    maxTokens === undefined ||
    compatRefused
  ) {
    return undefined;
  }
  return {
    id,
    name,
    api,
    baseUrl,
    input,
    cost,
    reasoning: reasoningValue === true,
    contextWindow,
    maxTokens,
    compat,
  };
}

function providerAt(
  value: unknown,
  path: string,
  errors: ValidationError[],
): DeclaredProvider | undefined {
  if (!isRecord(value)) {
    errors.push(at(path, "must be an object describing one provider"));
    return undefined;
  }
  const id = path.slice(path.lastIndexOf(".") + 1);
  const baseUrl = baseUrlAt(value["baseUrl"], `${path}.baseUrl`, errors);
  const api = apiAt(value["api"], path, errors);
  const apiKeyVariable = namedVariable(value["apiKey"], path, errors);
  const declared = value["models"];
  if (!Array.isArray(declared) || declared.length === 0) {
    errors.push(at(`${path}.models`, "must be a non-empty list of the models the endpoint serves"));
    return undefined;
  }
  const models: DeclaredModel[] = [];
  for (const [index, entry] of declared.entries()) {
    if (api === undefined || baseUrl === undefined) break;
    const model = modelAt(entry, `${path}.models[${index}]`, { api, baseUrl }, errors);
    if (model !== undefined) models.push(model);
  }
  if (baseUrl === undefined || apiKeyVariable === undefined || models.length !== declared.length) {
    return undefined;
  }
  return {
    id,
    name: stringAt(value["name"]) ?? id,
    baseUrl,
    apiKeyVariable,
    models,
  };
}

/** Parse the document a providers file holds, or the refusal its first broken entry earns. */
function parseProvidersFile(
  text: string,
  file: string,
): Result<readonly DeclaredProvider[]> {
  let document: unknown;
  try {
    document = JSON.parse(text);
  } catch {
    // The parser's own message carries the offset and never the bytes, but a
    // refusal that names the file alone is the one a report can quote.
    return unavailable(`the providers file ${JSON.stringify(file)} is not JSON`);
  }
  if (!isRecord(document)) {
    return unavailable(`the providers file ${JSON.stringify(file)} holds no object`);
  }
  const declared = document["providers"];
  if (!isRecord(declared) || Object.keys(declared).length === 0) {
    return unavailable(
      `the providers file ${JSON.stringify(file)} declares no providers under "providers"`,
    );
  }
  const errors: ValidationError[] = [];
  const providers: DeclaredProvider[] = [];
  for (const id of Object.keys(declared)) {
    const provider = providerAt(declared[id], `providers.${id}`, errors);
    if (provider !== undefined) providers.push(provider);
  }
  const first = errors[0];
  if (first !== undefined) {
    return {
      ok: false,
      error: [
        {
          code: first.code,
          detail: `${first.detail}, in the providers file ${JSON.stringify(file)}`,
        },
      ],
    };
  }
  return { ok: true, value: providers };
}

// --- Credentials: the two sources this shell reads, resolved per request ---

/**
 * The auth a declared provider resolves: the stored credential the library finds
 * first, or the variable the file named, read again on every request.
 *
 * The value is returned as request auth and is not kept anywhere: the catalog holds
 * the variable's name, and this closure reads it when the request is made. There is
 * no login here, because this shell never prompts for or stores a credential.
 */
function apiKeyAuthOf(providerName: string, variable: string | null): ApiKeyAuth {
  return {
    name: `${providerName} API key`,
    resolve: async ({ ctx, credential, signal }) => {
      signal.throwIfAborted();
      if (credential?.key !== undefined && credential.key.length > 0) {
        return { auth: { apiKey: credential.key }, source: "stored credential" };
      }
      if (variable === null) return undefined;
      const key = await ctx.env(variable);
      signal.throwIfAborted();
      if (key === undefined) return undefined;
      return { auth: { apiKey: key }, source: variable };
    },
  };
}

/** The environment the credential variables are read from, and the run's own, never a file beside it. */
function authContextFor(
  environment: Readonly<Record<string, string | undefined>>,
): AuthContext {
  return {
    async env(name: string): Promise<string | undefined> {
      return readVariable(environment, name);
    },
    // No provider this catalog builds resolves a credential by looking for a file,
    // so `false` is the whole answer, and no ambient file can supply a key.
    async fileExists(): Promise<boolean> {
      return false;
    },
  };
}

/**
 * The harness's own auth store, read-only: one credential per provider id, the
 * shape `auth.json` holds.
 *
 * Reading it is the whole of this store's job. `modify` and `delete` refuse, because
 * a credential this shell resolves is never written anywhere: the store is the
 * harness's, and the shell only borrows from it.
 */
function credentialStoreAt(directory: string): CredentialStore {
  const file = join(directory, AUTH_FILE_NAME);

  async function readStore(): Promise<Record<string, unknown>> {
    let text: string;
    try {
      text = await readFile(file, "utf8");
    } catch {
      // A store that is not there holds no credential: the request fails closed
      // later, and an absent file is not an error a caller has to read about.
      return {};
    }
    try {
      const document: unknown = JSON.parse(text);
      return isRecord(document) ? document : {};
    } catch {
      return {};
    }
  }

  return {
    async read(providerId: string): Promise<Credential | undefined> {
      const document = await readStore();
      const entry = document[providerId];
      if (!isRecord(entry) || entry["type"] !== "api_key") return undefined;
      const key = stringAt(entry["key"]);
      if (key === undefined) return undefined;
      return { type: "api_key", key };
    },
    async list(): Promise<readonly CredentialInfo[]> {
      const document = await readStore();
      const listed: CredentialInfo[] = [];
      for (const [providerId, entry] of Object.entries(document)) {
        if (!isRecord(entry)) continue;
        const type = entry["type"];
        if (type !== "api_key" && type !== "oauth") continue;
        listed.push({ providerId, type });
      }
      return listed;
    },
    modify: async (): Promise<Credential | undefined> => {
      throw new Error("this shell never writes a credential to the auth store");
    },
    delete: async (): Promise<void> => {
      throw new Error("this shell never writes a credential to the auth store");
    },
  };
}

// --- The catalog itself ---

/** One declared provider, built through the library's own factory. */
function providerOf(declared: DeclaredProvider): ReturnType<typeof createProvider> {
  const apiIds = [...new Set(declared.models.map((model) => model.api))];
  const streams: Partial<Record<Api, ProviderStreams>> = {};
  for (const api of apiIds) streams[api] = API_IMPLEMENTATIONS[api]();
  const models: Model<Api>[] = declared.models.map((model) => ({
    id: model.id,
    name: model.name,
    api: model.api,
    provider: declared.id,
    baseUrl: model.baseUrl,
    input: [...model.input],
    cost: model.cost,
    reasoning: model.reasoning,
    contextWindow: model.contextWindow,
    maxTokens: model.maxTokens,
    // The flags the file declared travel with the model. A model that declared
    // none carries none, so the library's own detection decides what the endpoint
    // accepts instead of a set of flags this shell guessed.
    ...(model.compat === undefined ? {} : { compat: model.compat }),
  }));
  return createProvider({
    id: declared.id,
    name: declared.name,
    baseUrl: declared.baseUrl,
    auth: { apiKey: apiKeyAuthOf(declared.name, declared.apiKeyVariable) },
    models,
    api: streams,
  });
}

/**
 * The catalog a caller's process gets: the configured one when the environment
 * names a providers file, and the library's own catalog when it does not.
 *
 * A file the shell cannot honour is refused here, before a step runs, so a
 * misconfigured catalog blocks the step that consults a model instead of quietly
 * resolving a pair in a catalog the caller did not ask for.
 */
export async function loadCatalog(
  environment: Readonly<Record<string, string | undefined>>,
): Promise<Result<Catalog>> {
  const file = readVariable(environment, PROVIDERS_FILE_VARIABLE);
  if (file === undefined) {
    return { ok: true, value: { models: builtinModels(), providers: [], authDirectory: null } };
  }
  let text: string;
  try {
    text = await readFile(file, "utf8");
  } catch {
    return unavailable(`the providers file ${JSON.stringify(file)} cannot be read`);
  }
  const parsed = parseProvidersFile(text, file);
  if (!parsed.ok) return parsed;

  const authDirectory = readVariable(environment, AUTH_DIR_VARIABLE) ?? null;
  const models = createModels({
    ...(authDirectory === null ? {} : { credentials: credentialStoreAt(authDirectory) }),
    authContext: authContextFor(environment),
  });
  for (const declared of parsed.value) models.setProvider(providerOf(declared));
  return {
    ok: true,
    value: {
      models,
      providers: parsed.value.map((declared) => ({
        id: declared.id,
        apiKeyVariable: declared.apiKeyVariable,
      })),
      authDirectory,
    },
  };
}

/**
 * Whether a provider a configuration declared can resolve its credential right now,
 * and the source it resolves from. A provider no configuration declared is left to
 * the model client, which is what the shell always did.
 *
 * A credential that does not resolve fails closed: the step blocks instead of
 * sending a request no endpoint will authenticate. The refusal names the provider
 * and the source that did not resolve, and carries no credential material.
 */
export async function checkCredential(
  catalog: Catalog,
  providerId: string,
): Promise<Result<string>> {
  const declared = catalog.providers.find((provider) => provider.id === providerId);
  if (declared === undefined) return { ok: true, value: "the model client" };
  let resolved;
  try {
    resolved = await catalog.models.getAuth(providerId);
  } catch {
    // The failure is named here rather than repeated: a store's own message is not
    // trusted to be free of what it was reading.
    return unavailable(
      `the credential for ${JSON.stringify(providerId)} cannot be read from the source the providers file names`,
    );
  }
  if (resolved === undefined) {
    const sources: string[] = [];
    if (declared.apiKeyVariable !== null) sources.push(`${declared.apiKeyVariable} is unset`);
    sources.push(
      catalog.authDirectory === null
        ? `${AUTH_DIR_VARIABLE} names no auth store`
        : `the auth store under ${AUTH_DIR_VARIABLE} holds no credential for ${JSON.stringify(providerId)}`,
    );
    return unavailable(
      `the credential for ${JSON.stringify(providerId)} does not resolve: ${sources.join(", and ")}`,
    );
  }
  return { ok: true, value: resolved.source ?? "the configured credential" };
}
