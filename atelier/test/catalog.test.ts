/**
 * The catalog: where the shell's providers come from, and where their credentials
 * are resolved.
 *
 * Every case here is offline and in process. A case about the configuration writes
 * its own providers file into a throwaway directory, points the environment at it,
 * and reads the catalog back: no case reaches a provider, and no case holds a real
 * credential. The catalog is a value, so the assertions are about what it holds —
 * the pair the file declares, the endpoint it reaches the client with, and the
 * credential source it never stores.
 */

import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";

import { builtinModels } from "@earendil-works/pi-ai/providers/all";

import {
  AUTH_DIR_VARIABLE,
  PROVIDERS_FILE_VARIABLE,
  checkCredential,
  loadCatalog,
} from "../src/catalog.ts";
import { DOMAIN_REJECTION_CODES } from "../src/codes.ts";

/** The endpoint the configuration declares. No IP and no reachable host: nothing here is called. */
const BASE_URL = "https://models.example.invalid/v1";

/** The endpoint a second model of the same provider declares for itself. */
const MODEL_BASE_URL = "https://other.example.invalid/v1";

/** What models.json charges for a model nobody bills: four zeroes. */
const FREE = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };

/** The variable the configuration names as its credential source. */
const TOKEN_VARIABLE = "ATELIER_ACME_TOKEN";

/** Two values a provider would never accept, so a leak is unmistakable. */
const FIRST_SECRET = "acme-credential-4e1c-first";
const SECOND_SECRET = "acme-credential-4e1c-second";
const STORE_SECRET = "acme-credential-4e1c-store";

async function directoryOf(context: TestContext): Promise<string> {
  const directory = await mkdtemp(join(tmpdir(), "atelier-catalog-"));
  context.after(async () => {
    await rm(directory, { recursive: true, force: true });
  });
  return directory;
}

/** Write a providers file holding the providers a case declares, and answer its path. */
async function providersFileAt(context: TestContext, providers: unknown): Promise<string> {
  const directory = await directoryOf(context);
  const file = join(directory, "providers.json");
  await writeFile(file, JSON.stringify({ providers }, null, 2), "utf8");
  return file;
}

/** The provider a case declares: an endpoint, one API, a variable as its credential, two models. */
function acme(): Record<string, unknown> {
  return {
    name: "Acme",
    baseUrl: BASE_URL,
    api: "openai-completions",
    apiKey: `$${TOKEN_VARIABLE}`,
    models: [
      { id: "acme-chat", name: "Acme Chat", contextWindow: 200_000, maxTokens: 8_192, cost: FREE },
      { id: "acme-second", baseUrl: MODEL_BASE_URL, contextWindow: 4_096, maxTokens: 1_024, cost: FREE },
    ],
  };
}

// --- Behaviour 3 of this slice: the pair a file declares resolves into the catalog ---

test("a configuration file names a provider and its models, and each pair resolves into the catalog with the endpoint the file names", async (context) => {
  const file = await providersFileAt(context, { acme: acme() });
  const loaded = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: file });
  assert.equal(loaded.ok, true, "a file the library's own shape accepts builds a catalog");
  if (!loaded.ok) return;
  const catalog = loaded.value;

  assert.deepEqual(
    catalog.providers.map((provider) => provider.id),
    ["acme"],
    "the catalog records the provider the file added",
  );

  const model = catalog.models.getModel("acme", "acme-chat");
  assert.notEqual(model, undefined, "the catalog holds the pair the file declares");
  assert.equal(model?.provider, "acme", "the model carries the provider the file names");
  assert.equal(model?.id, "acme-chat", "the model carries the id the file names");
  assert.equal(
    model?.baseUrl,
    BASE_URL,
    "the model reaches the client with the endpoint the file names, unchanged",
  );
  assert.equal(model?.api, "openai-completions", "the model carries the API the file names");
  assert.equal(model?.name, "Acme Chat", "the display name the file names is the one the client sees");
  assert.equal(model?.contextWindow, 200_000, "the context window the file names is not replaced");
  assert.equal(model?.maxTokens, 8_192, "the output limit the file names is not replaced");

  const second = catalog.models.getModel("acme", "acme-second");
  assert.notEqual(second, undefined, "a second model of the same provider resolves");
  assert.equal(
    second?.baseUrl,
    MODEL_BASE_URL,
    "a model that names its own endpoint keeps it over the provider's",
  );

  const provider = catalog.models.getProvider("acme");
  assert.notEqual(provider, undefined, "the provider itself is registered");
  assert.equal(provider?.baseUrl, BASE_URL, "the provider is registered with the endpoint the file names");
});

test("with no providers file the catalog is the one the library ships, so the shell behaves exactly as before", async () => {
  const loaded = await loadCatalog({});
  assert.equal(loaded.ok, true, "an environment that names no file builds the catalog it always built");
  if (!loaded.ok) return;
  const builtin = builtinModels();
  assert.deepEqual(
    loaded.value.models.getModels().map((model) => `${model.provider}/${model.id}`),
    builtin.getModels().map((model) => `${model.provider}/${model.id}`),
    "the fallback catalog holds exactly the models the library ships, in the same order",
  );
  assert.deepEqual(loaded.value.providers, [], "no provider was added by a file nobody named");
});

// --- Behaviour 3 of this slice: the credential is resolved at request time ---

test("the credential a provider names is read from the environment when the request is made, and the catalog keeps no copy of it", async (context) => {
  const file = await providersFileAt(context, { acme: acme() });
  // The same environment object the catalog was built from, so a case can show
  // that the value is read per request and never captured at build time.
  const environment: Record<string, string> = { [PROVIDERS_FILE_VARIABLE]: file };
  const loaded = await loadCatalog(environment);
  assert.equal(loaded.ok, true, `the configuration builds: ${loaded.ok ? "" : loaded.error[0]?.detail}`);
  if (!loaded.ok) return;
  const catalog = loaded.value;

  assert.equal(
    await catalog.models.getAuth("acme"),
    undefined,
    "a variable that is unset resolves no credential, so nothing is guessed",
  );

  environment[TOKEN_VARIABLE] = FIRST_SECRET;
  const first = await catalog.models.getAuth("acme");
  assert.equal(first?.auth.apiKey, FIRST_SECRET, "the credential is read from the variable the file names");

  environment[TOKEN_VARIABLE] = SECOND_SECRET;
  const again = await catalog.models.getAuth("acme");
  assert.equal(
    again?.auth.apiKey,
    SECOND_SECRET,
    "no credential is kept from one request to the next: the variable is read again",
  );

  const held = JSON.stringify(catalog.models.getAllModels()) + JSON.stringify(catalog.providers);
  assert.equal(held.includes(FIRST_SECRET), false, "the catalog holds no copy of a resolved credential");
  assert.equal(held.includes(SECOND_SECRET), false, "the catalog holds no copy of a resolved credential");
  assert.equal(held.includes(TOKEN_VARIABLE), true, "the catalog holds the name of the source, and only the name");
});

test("a provider that names no variable takes its credential from the auth store under the directory the environment names", async (context) => {
  const directory = await directoryOf(context);
  const file = join(directory, "providers.json");
  await writeFile(
    file,
    JSON.stringify({
      providers: {
        acme: {
          baseUrl: BASE_URL,
          api: "openai-completions",
          models: [{ id: "acme-chat", contextWindow: 8_192, maxTokens: 1_024, cost: FREE }],
        },
      },
    }),
    "utf8",
  );
  // The harness's own store: one credential per provider id, as auth.json holds it.
  await writeFile(
    join(directory, "auth.json"),
    JSON.stringify({ acme: { type: "api_key", key: STORE_SECRET } }),
    "utf8",
  );

  const loaded = await loadCatalog({
    [PROVIDERS_FILE_VARIABLE]: file,
    [AUTH_DIR_VARIABLE]: directory,
  });
  assert.equal(loaded.ok, true, `the configuration builds: ${loaded.ok ? "" : loaded.error[0]?.detail}`);
  if (!loaded.ok) return;

  const auth = await loaded.value.models.getAuth("acme");
  assert.equal(
    auth?.auth.apiKey,
    STORE_SECRET,
    "the store the environment names is the credential source when the provider names no variable",
  );
  assert.equal(
    String(auth?.source).includes(STORE_SECRET),
    false,
    "the source label names where the credential came from, never the credential",
  );
});

// --- Behaviour 4 of this slice: an unresolvable credential fails closed ---

test("a configuration whose credential source does not resolve fails closed with a code from the closed vocabulary, and its detail carries no credential material", async (context) => {
  const file = await providersFileAt(context, { acme: acme() });
  const loaded = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: file });
  assert.equal(loaded.ok, true, "the configuration builds whatever its credential resolves to");
  if (!loaded.ok) return;

  const unresolved = await checkCredential(loaded.value, "acme");
  assert.equal(unresolved.ok, false, "an unset variable is an unresolvable credential, not a usable one");
  if (unresolved.ok) return;
  const failure = unresolved.error[0];
  assert.notEqual(failure, undefined, "the refusal carries its reason");
  if (failure === undefined) return;
  assert.ok(
    DOMAIN_REJECTION_CODES.includes(failure.code),
    `the failure uses a code from the closed vocabulary, and it is ${failure.code}`,
  );
  assert.equal(failure.code, "MODEL_UNAVAILABLE", "an unusable model boundary is the code the shell already blocks on");
  assert.match(failure.detail, new RegExp(TOKEN_VARIABLE), "the failure names the source that did not resolve");
  assert.equal(failure.detail.includes(FIRST_SECRET), false, "the failure carries no credential material");
  assert.equal(failure.detail.includes(STORE_SECRET), false, "the failure carries no credential material");

  // A provider the file did not declare is not this check's business: the shell's
  // own catalog keeps behaving exactly as it did.
  const builtin = await checkCredential(loaded.value, "acme-nowhere");
  assert.equal(builtin.ok, true, "a provider no file declared is left to the model client");
});

test("a resolved credential never reaches a failure detail, and a catalog that cannot be built names the file and never its contents", async (context) => {
  const file = await providersFileAt(context, {
    acme: { ...acme(), apiKey: "$ATELIER_ACME_ABSENT" },
  });
  const loaded = await loadCatalog({
    [PROVIDERS_FILE_VARIABLE]: file,
    [AUTH_DIR_VARIABLE]: await directoryOf(context),
    ["ATELIER_ACME_ABSENT"]: FIRST_SECRET,
  });
  assert.equal(loaded.ok, true, "a credential that resolves builds a catalog");
  if (!loaded.ok) return;

  const resolved = await checkCredential(loaded.value, "acme");
  assert.equal(resolved.ok, true, `a credential the environment holds resolves: ${resolved.ok ? "" : resolved.error[0]?.detail}`);
  if (!resolved.ok) return;
  assert.equal(
    resolved.value.includes(FIRST_SECRET),
    false,
    "the source label a caller sees carries no credential material",
  );

  // A file that is not a providers document is refused by naming it, and nothing
  // else: the refusal never echoes what the file held.
  const directory = await directoryOf(context);
  const broken = join(directory, "broken.json");
  await writeFile(broken, JSON.stringify({ providers: { acme: { baseUrl: FIRST_SECRET } } }), "utf8");
  const refused = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: broken });
  assert.equal(refused.ok, false, "a file the catalog cannot accept is refused");
  if (refused.ok) return;
  const failure = refused.error[0];
  assert.equal(failure?.code, "MODEL_UNAVAILABLE", "the refusal uses the code the model boundary uses");
  assert.match(failure?.detail ?? "", /broken\.json/, "the refusal names the file it could not accept");
  assert.equal(
    (failure?.detail ?? "").includes(FIRST_SECRET),
    false,
    "the refusal echoes nothing the file held: a base URL is not a place for a secret, and neither is an error",
  );
});

// --- Behaviour 1 of this slice: a declared model keeps the compat flags it declares ---

/** The quirks a provider declares for an endpoint that refuses the newer message role. */
const DECLARED_COMPAT = { supportsDeveloperRole: false, supportsReasoningEffort: true };

/** One model the caller declares, with whatever quirks the case is about. */
function modelWith(extra: Record<string, unknown>): Record<string, unknown> {
  return { id: "acme-chat", name: "Acme Chat", contextWindow: 8_192, maxTokens: 1_024, cost: FREE, ...extra };
}

test("a model that declares compat reaches the client with exactly those flags, and a model that declares none carries none to invent", async (context) => {
  const file = await providersFileAt(context, {
    acme: {
      ...acme(),
      models: [modelWith({ compat: DECLARED_COMPAT }), { ...modelWith({}), id: "acme-plain" }],
    },
  });
  const loaded = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: file });
  assert.equal(loaded.ok, true, `a file that declares compat builds a catalog: ${loaded.ok ? "" : loaded.error[0]?.detail}`);
  if (!loaded.ok) return;

  const declared = loaded.value.models.getModel("acme", "acme-chat");
  assert.notEqual(declared, undefined, "the model the file declares resolves into the catalog");
  assert.deepEqual(
    declared?.compat,
    DECLARED_COMPAT,
    "the model the client resolves carries exactly the compat flags the file declared, so the quirk the endpoint demands is the one the library applies",
  );

  const plain = loaded.value.models.getModel("acme", "acme-plain");
  assert.notEqual(plain, undefined, "a model of the same provider that declares no compat resolves too");
  assert.equal(
    plain?.compat,
    undefined,
    "a model that declares no compat carries none: the library's own detection decides, and the catalog invents no flags",
  );
});

// --- Behaviour 2 of this slice: a compat this build cannot honour fails closed ---

test("a compat that is not an object is refused with MODEL_UNAVAILABLE, naming the field path and echoing nothing the file held", async (context) => {
  const file = await providersFileAt(context, { acme: { ...acme(), models: [modelWith({ compat: FIRST_SECRET })] } });
  const refused = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: file });
  assert.equal(refused.ok, false, "a compat that is not an object is refused, not passed through to a request");
  if (refused.ok) return;
  const failure = refused.error[0];
  assert.equal(failure?.code, "MODEL_UNAVAILABLE", "the refusal uses the code the model boundary blocks on");
  assert.match(
    failure?.detail ?? "",
    /providers\.acme\.models\[0\]\.compat\b/,
    "the refusal names the field path that failed, so a caller can find it in its own file",
  );
  assert.equal(
    (failure?.detail ?? "").includes(FIRST_SECRET),
    false,
    "the refusal echoes nothing the file held: a compat is not a place for a secret, and neither is an error",
  );
});

test("a compat field whose value is not the type the library declares is refused with MODEL_UNAVAILABLE, naming its path", async (context) => {
  const file = await providersFileAt(context, {
    acme: { ...acme(), models: [modelWith({ compat: { supportsDeveloperRole: FIRST_SECRET } })] },
  });
  const refused = await loadCatalog({ [PROVIDERS_FILE_VARIABLE]: file });
  assert.equal(
    refused.ok,
    false,
    "a flag the library would misread is refused rather than sent, because a wrong type reads as true at the provider",
  );
  if (refused.ok) return;
  const failure = refused.error[0];
  assert.equal(failure?.code, "MODEL_UNAVAILABLE", "the refusal uses the code the model boundary blocks on");
  assert.match(
    failure?.detail ?? "",
    /providers\.acme\.models\[0\]\.compat\.supportsDeveloperRole\b/,
    "the refusal names the flag that carries the wrong type, not only the object it sits in",
  );
  assert.equal(
    (failure?.detail ?? "").includes(FIRST_SECRET),
    false,
    "the refusal echoes nothing the file held: the value that failed is never repeated back",
  );
});
