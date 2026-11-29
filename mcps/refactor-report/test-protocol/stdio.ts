import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import type { ChildProcessWithoutNullStreams } from "node:child_process";
import { readFileSync } from "node:fs";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { createInterface } from "node:readline";
import { it } from "node:test";
import type { TestContext } from "node:test";
import { fileURLToPath } from "node:url";

// The package root is derived from this file, so no machine path is written down
// and the spawn reaches the entry the build emits in the same checkout.
const PACKAGE_ROOT = fileURLToPath(new URL("..", import.meta.url));
const ENTRY = path.join(PACKAGE_ROOT, "dist", "index.js");

// The name the wire identifies is the one the manifest declares, read here so the
// expected value does not come from the code under test.
const DECLARED_PACKAGE_NAME = (
  JSON.parse(readFileSync(path.join(PACKAGE_ROOT, "package.json"), "utf8")) as { name: string }
).name;

// A version the protocol fixes and the server negotiates, not a value of this package.
const PROTOCOL_VERSION = "2025-06-18";

type JsonRpcMessage = {
  readonly jsonrpc: string;
  readonly id?: number;
  readonly result?: unknown;
  readonly error?: unknown;
};

type Peer = {
  /** Every non-empty line the entry wrote to stdout, in order. */
  stdoutLines(): readonly string[];
  /** The entry's stderr, so a failure message can say why it died. */
  stderr(): string;
  request(id: number, method: string, params?: unknown): Promise<JsonRpcMessage | null>;
  notify(method: string, params?: unknown): void;
};

function parseLine(line: string): JsonRpcMessage | null {
  try {
    const parsed: unknown = JSON.parse(line);
    if (parsed === null || typeof parsed !== "object") {
      return null;
    }
    const message = parsed as { jsonrpc?: unknown };
    return message.jsonrpc === "2.0" ? (parsed as JsonRpcMessage) : null;
  } catch {
    return null;
  }
}

// The stdio binding frames one JSON-RPC message per line. The peer keeps the raw
// text as well, because a line that is not protocol output is exactly the defect
// this seam has to catch.
function openPeer(child: ChildProcessWithoutNullStreams): Peer {
  const stdoutLines: string[] = [];
  const waiting = new Map<number, (message: JsonRpcMessage | null) => void>();
  let stderrText = "";
  let open = true;

  child.stderr.on("data", (chunk: Buffer) => {
    stderrText += chunk.toString("utf8");
  });

  const lines = createInterface({ input: child.stdout });
  lines.on("line", (line: string) => {
    if (line.trim() === "") {
      return;
    }
    stdoutLines.push(line);
    const message = parseLine(line);
    if (message === null || message.id === undefined) {
      return;
    }
    const resolve = waiting.get(message.id);
    if (resolve !== undefined) {
      waiting.delete(message.id);
      resolve(message);
    }
  });

  // A closed stream answers every outstanding request with nothing, so a wait
  // ends in an assertion the test owns instead of a hang.
  lines.on("close", () => {
    open = false;
    for (const [id, resolve] of waiting) {
      waiting.delete(id);
      resolve(null);
    }
  });

  const send = (message: Record<string, unknown>): void => {
    if (!open) {
      return;
    }
    child.stdin.write(`${JSON.stringify(message)}\n`);
  };

  return {
    stdoutLines: () => stdoutLines,
    stderr: () => stderrText,
    request: (id, method, params) =>
      new Promise<JsonRpcMessage | null>((resolve) => {
        waiting.set(id, resolve);
        send({ jsonrpc: "2.0", id, method, ...(params === undefined ? {} : { params }) });
      }),
    notify: (method, params) => {
      send({ jsonrpc: "2.0", method, ...(params === undefined ? {} : { params }) });
    },
  };
}

// The root is the working directory the entry resolves its workspace from, so a case
// that needs a tree of its own spawns the same build in that tree and a case that reads
// this package spawns it here.
function startEntry(t: TestContext, root: string = PACKAGE_ROOT): Peer {
  const child = spawn(process.execPath, [ENTRY], {
    cwd: root,
    stdio: ["pipe", "pipe", "pipe"],
  });
  t.after(() => {
    child.kill("SIGKILL");
  });
  return openPeer(child);
}

function spelled(message: JsonRpcMessage | null): string {
  return message === null ? "nothing" : JSON.stringify(message);
}

// The result of a request that answered with one; no answer and an error answer
// are failures whose message says which of the two happened.
function resultOf(
  message: JsonRpcMessage | null,
  label: string,
  peer: Peer,
): Record<string, unknown> {
  if (message === null) {
    assert.fail(
      `${label} answered nothing; stdout: ${JSON.stringify(peer.stdoutLines())}; stderr: ${peer.stderr()}`,
    );
  }
  if (message.error !== undefined) {
    assert.fail(`${label} answered an error: ${JSON.stringify(message.error)}`);
  }
  const result = message.result;
  assert.equal(typeof result, "object", `${label} answered no result: ${spelled(message)}`);
  return result as Record<string, unknown>;
}

// The lines the entry wrote that are not JSON-RPC messages; an empty list is the
// guarantee that stdout carries protocol and nothing else.
function noiseOf(peer: Peer): string[] {
  return peer.stdoutLines().filter((line) => parseLine(line) === null);
}

// The verbs the listing advertises, sorted so the assertion names the set and not
// the order the registry happens to keep.
function toolNamesOf(result: Record<string, unknown>): string[] {
  const tools = result.tools;
  assert.equal(
    Array.isArray(tools),
    true,
    `tools/list answered no tools array: ${JSON.stringify(result)}`,
  );
  return (tools as readonly { readonly name?: unknown }[])
    .map((tool) => String(tool.name))
    .sort();
}

// The opening exchange every MCP client performs, answered by the entry itself;
// each case starts from a connection the server considers initialized.
async function initialize(peer: Peer): Promise<JsonRpcMessage | null> {
  const answered = await peer.request(1, "initialize", {
    protocolVersion: PROTOCOL_VERSION,
    capabilities: {},
    clientInfo: { name: "protocol-check", version: "0.0.0" },
  });
  peer.notify("notifications/initialized");
  return answered;
}

it(
  "answers initialize over stdio and writes nothing but protocol lines to stdout",
  { timeout: 20_000 },
  async (t) => {
    const peer = startEntry(t);
    const answered = await initialize(peer);

    assert.deepEqual(
      noiseOf(peer),
      [],
      `stdout carried lines that are not JSON-RPC messages; stderr: ${peer.stderr()}`,
    );
    const result = resultOf(answered, "initialize", peer);
    assert.equal(result.protocolVersion, PROTOCOL_VERSION);
    assert.equal(typeof result.serverInfo, "object", "initialize answered no serverInfo");
    assert.equal(
      (result.serverInfo as Record<string, unknown>).name,
      DECLARED_PACKAGE_NAME,
      "the server identifies itself with the name the manifest declares",
    );
  },
);

it("lists exactly the measure and preview verbs over stdio", { timeout: 20_000 }, async (t) => {
  const peer = startEntry(t);
  resultOf(await initialize(peer), "initialize", peer);

  const answered = await peer.request(2, "tools/list");
  const result = resultOf(answered, "tools/list", peer);

  assert.deepEqual(toolNamesOf(result), ["measure", "preview"]);
});

// The error body travels as one text block, so a caller parses that block: the shape
// of the document is the contract, not the prose a transport might write around it.
function textBodyOf(result: Record<string, unknown>, label: string): unknown {
  const content = result.content;
  assert.equal(
    Array.isArray(content),
    true,
    `${label} answered no content array: ${JSON.stringify(result)}`,
  );
  const [first] = content as readonly { readonly type?: unknown; readonly text?: unknown }[];
  assert.equal(first?.type, "text", `${label} answered no text block: ${JSON.stringify(result)}`);
  const text = String(first?.text);
  try {
    return JSON.parse(text);
  } catch {
    assert.fail(`${label} answered a body that is not JSON: ${JSON.stringify(text)}`);
  }
}

// The schema each verb advertises, read by name so the assertion names the verb.
function inputSchemaOf(result: Record<string, unknown>, name: string): Record<string, unknown> {
  const tools = result.tools;
  assert.equal(
    Array.isArray(tools),
    true,
    `tools/list answered no tools array: ${JSON.stringify(result)}`,
  );
  const listed = (tools as readonly { readonly name?: unknown }[]).find(
    (tool) => tool.name === name,
  );
  assert.notEqual(listed, undefined, `tools/list advertises no ${name} verb`);
  const schema = (listed as { readonly inputSchema?: unknown }).inputSchema;
  assert.equal(
    typeof schema,
    "object",
    `the ${name} verb advertises no inputSchema: ${JSON.stringify(listed)}`,
  );
  return schema as Record<string, unknown>;
}

// The schema each verb advertises for its answer, read by name so the assertion names
// the verb: a client that validates a result reads this schema and nothing else.
function outputSchemaOf(result: Record<string, unknown>, name: string): Record<string, unknown> {
  const tools = result.tools;
  assert.equal(
    Array.isArray(tools),
    true,
    `tools/list answered no tools array: ${JSON.stringify(result)}`,
  );
  const listed = (tools as readonly { readonly name?: unknown }[]).find(
    (tool) => tool.name === name,
  );
  assert.notEqual(listed, undefined, `tools/list advertises no ${name} verb`);
  const schema = (listed as { readonly outputSchema?: unknown }).outputSchema;
  assert.equal(
    typeof schema,
    "object",
    `the ${name} verb advertises no outputSchema: ${JSON.stringify(listed)}`,
  );
  return schema as Record<string, unknown>;
}

// R1: a request either verb declares no field for is refused by that verb's own
// validation, so the answer carries the typed body both surfaces print (D8) instead
// of a sentence the transport wrote. The listing keeps `additionalProperties: false`
// in the same case, so a fix that drops the strict schema from the wire cannot pass.
it(
  "refuses an argument neither verb declares with the typed PARAM_INVALID body",
  { timeout: 20_000 },
  async (t) => {
    const peer = startEntry(t);
    resultOf(await initialize(peer), "initialize", peer);

    const listed = resultOf(await peer.request(2, "tools/list"), "tools/list", peer);
    for (const name of ["measure", "preview"]) {
      assert.equal(
        inputSchemaOf(listed, name).additionalProperties,
        false,
        `the ${name} schema still refuses a field it does not declare`,
      );
    }

    let id = 3;
    for (const name of ["measure", "preview"]) {
      const label = `${name} tools/call`;
      const answered = await peer.request(id, "tools/call", { name, arguments: { bogus: 1 } });
      id += 1;
      const result = resultOf(answered, label, peer);

      assert.equal(
        result.isError,
        true,
        `${label} answered a request it cannot serve as a success: ${spelled(answered)}`,
      );
      assert.equal(
        Object.hasOwn(result, "structuredContent"),
        false,
        `${label} answered structured content for a refused request: ${spelled(answered)}`,
      );
      const body = textBodyOf(result, label) as { readonly error?: { readonly code?: unknown } };
      assert.equal(
        body.error?.code,
        "PARAM_INVALID",
        `${label} answered a code other than the one a refused request carries: ${spelled(answered)}`,
      );
    }
  },
);

// R11/D8: the answer to a successful measure travels twice — the text block a transcript
// holds and the structured copy a client reads without parsing it — and the SDK validates
// that copy against the schema the listing advertises, so a document that stops matching
// the published shape cannot reach the wire as a success. The two spellings are asserted
// against each other, which is what makes one document out of the two.
it(
  "advertises an output schema for measure and answers a measured tree with the same document in structured content",
  { timeout: 30_000 },
  async (t) => {
    const peer = startEntry(t);
    resultOf(await initialize(peer), "initialize", peer);

    const listed = resultOf(await peer.request(2, "tools/list"), "tools/list", peer);
    const outputSchema = outputSchemaOf(listed, "measure");
    assert.equal(
      outputSchema.type,
      "object",
      `the measure outputSchema does not describe an object: ${JSON.stringify(outputSchema)}`,
    );
    assert.deepEqual(
      Object.keys(outputSchema.properties ?? {}).sort(),
      ["files", "metricset", "root", "scope", "verb"],
      `the measure outputSchema does not name the fields the measure document carries: ${JSON.stringify(outputSchema)}`,
    );

    // The tree is the package's own sources: the entry is spawned in the package root, so
    // the module selector reads files that ship with this package and no machine path is
    // written down.
    const label = "measure tools/call over the package sources";
    const answered = await peer.request(3, "tools/call", {
      name: "measure",
      arguments: { scope: { mode: "area", area: { kind: "module", path: "src" } } },
    });
    const result = resultOf(answered, label, peer);

    assert.notEqual(
      result.isError,
      true,
      `${label} answered an error for a request it can serve: ${spelled(answered)}`,
    );
    assert.equal(
      Object.hasOwn(result, "structuredContent"),
      true,
      `${label} answered no structured content against the schema it advertises: ${spelled(answered)}`,
    );
    assert.deepEqual(
      result.structuredContent,
      textBodyOf(result, label),
      `${label} answered a structured copy that spells a different document than its text block: ${spelled(answered)}`,
    );
  },
);

type MeasuredFile = { readonly path?: unknown; readonly language?: unknown };

// A tree holding one file is measured by the entry spawned in it; the structured copy
// is asserted against the text block here, and what the callers assert on is returned.
async function measureOverStdio(
  t: TestContext,
  relativePath: string,
  text: string,
): Promise<{ listed: Record<string, unknown>; files: readonly MeasuredFile[] | undefined }> {
  const root = await mkdtemp(path.join(tmpdir(), "refactor-report-protocol-measure-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  await mkdir(path.dirname(path.join(root, relativePath)), { recursive: true });
  await writeFile(path.join(root, relativePath), text, "utf8");
  const peer = startEntry(t, root);
  resultOf(await initialize(peer), "initialize", peer);

  const listed = resultOf(await peer.request(2, "tools/list"), "tools/list", peer);
  const label = `measure tools/call over ${relativePath}`;
  const answered = await peer.request(3, "tools/call", {
    name: "measure",
    arguments: { scope: { mode: "area", area: { kind: "module", path: path.dirname(relativePath) } } },
  });
  const result = resultOf(answered, label, peer);

  assert.notEqual(result.isError, true, `${label} answered an error: ${spelled(answered)}`);
  assert.deepEqual(
    result.structuredContent,
    textBodyOf(result, label),
    `${label} answered a structured copy that spells a different document than its text block: ${spelled(answered)}`,
  );
  const body = result.structuredContent as { readonly files?: readonly MeasuredFile[] };
  return { listed, files: body.files };
}

// A Java file is measured by the same entry: the structured copy matches the text body,
// and the advertised schema lists the languages a file entry can carry.
it(
  "measures a Java file over stdio and advertises the language enum of the file entries",
  { timeout: 30_000 },
  async (t) => {
    const { listed, files } = await measureOverStdio(
      t,
      "src/Ticket.java",
      "public class Ticket {\n  int id() {\n    return 1;\n  }\n}\n",
    );

    const outputSchema = outputSchemaOf(listed, "measure");
    const schemaFiles = (outputSchema.properties as Record<string, Record<string, unknown>>).files;
    const item = schemaFiles?.items as {
      readonly properties?: Record<string, { readonly enum?: unknown }>;
    };
    assert.deepEqual(
      item.properties?.language?.enum,
      ["typescript", "java", "scala"],
      `the files item schema does not list the measured languages: ${JSON.stringify(item)}`,
    );
    assert.deepEqual(
      files?.map((file) => [file.path, file.language]),
      [["src/Ticket.java", "java"]],
    );
  },
);

it("measures a Scala file over stdio", { timeout: 30_000 }, async (t) => {
  const { files } = await measureOverStdio(
    t,
    "src/Order.scala",
    "package fixture.orders\nobject Order { def total(x: Int): Int = if (x > 0) x else 0 }\n",
  );

  assert.deepEqual(
    files?.map((file) => [file.path, file.language]),
    [["src/Order.scala", "scala"]],
  );
});

// R5: a preview reports the change a recipe would make, and the tree it reads is not
// this package's sources, so the case makes a tree of its own — the way the CLI round
// trip does — and spawns the same build in it. `rulesets/extract.yaml` ships with the
// package, and its `http-status-const` rule rewrites the literal `"200"` of the source
// below, which is what makes the answer a change to report at all.
const EXTRACT_DIGEST = "72e6628994f02c10ddd1ea11d28f77c64cfb13e783e33a0cfb6ff7852a91dd9d";

const PREVIEW_RECIPE = `extract.yaml#sha256:${EXTRACT_DIGEST.slice(0, 12)}`;

const PREVIEW_RULE = "http-status-const";

const PREVIEW_PATH = "src/ticket.ts";

const PREVIEW_SOURCE = 'export function accepted(ticket: Ticket): boolean {\n  return ticket.status === "200";\n}\n';

async function makePreviewTree(t: TestContext): Promise<string> {
  const root = await mkdtemp(path.join(tmpdir(), "refactor-report-protocol-"));
  t.after(() => rm(root, { recursive: true, force: true }));
  const absolute = path.join(root, PREVIEW_PATH);
  await mkdir(path.dirname(absolute), { recursive: true });
  await writeFile(absolute, PREVIEW_SOURCE, "utf8");
  return root;
}

// R5/R11: a preview answer is advertised with the schema it is validated against and
// travels twice, as a measure answer does: the text block a transcript holds and the
// structured copy a client reads without parsing it. `applied` is the field that says
// nothing was written, so it is asserted on the structured copy and on the advertised
// shape, which pins it to false instead of a boolean a caller would have to check.
it(
  "advertises an output schema for preview and answers a planned change with the same document in structured content",
  { timeout: 30_000 },
  async (t) => {
    const peer = startEntry(t, await makePreviewTree(t));
    resultOf(await initialize(peer), "initialize", peer);

    const listed = resultOf(await peer.request(2, "tools/list"), "tools/list", peer);
    const outputSchema = outputSchemaOf(listed, "preview");
    assert.equal(
      outputSchema.type,
      "object",
      `the preview outputSchema does not describe an object: ${JSON.stringify(outputSchema)}`,
    );
    const properties = (outputSchema.properties ?? {}) as Readonly<
      Record<string, Record<string, unknown>>
    >;
    assert.deepEqual(
      Object.keys(properties).sort(),
      [
        "applied",
        "change_digest",
        "evidence",
        "files",
        "language",
        "metricset",
        "paths",
        "ruleset",
        "verb",
      ],
      `the preview outputSchema does not name the fields the preview document carries: ${JSON.stringify(outputSchema)}`,
    );
    assert.equal(
      properties.applied?.const,
      false,
      `the preview outputSchema does not pin applied to false: ${JSON.stringify(properties.applied)}`,
    );

    const label = "preview tools/call over a tree of its own";
    const answered = await peer.request(3, "tools/call", {
      name: "preview",
      arguments: {
        recipe: { ruleset: PREVIEW_RECIPE, rules: [PREVIEW_RULE] },
        paths: [PREVIEW_PATH],
      },
    });
    const result = resultOf(answered, label, peer);

    assert.notEqual(
      result.isError,
      true,
      `${label} answered an error for a request it can serve: ${spelled(answered)}`,
    );
    assert.equal(
      Object.hasOwn(result, "structuredContent"),
      true,
      `${label} answered no structured content against the schema it advertises: ${spelled(answered)}`,
    );
    assert.deepEqual(
      result.structuredContent,
      textBodyOf(result, label),
      `${label} answered a structured copy that spells a different document than its text block: ${spelled(answered)}`,
    );

    const structured = result.structuredContent as {
      readonly applied?: unknown;
      readonly files?: readonly { readonly status?: unknown }[];
    };
    assert.equal(
      structured.applied,
      false,
      `${label} answered a structured copy that does not carry applied false: ${spelled(answered)}`,
    );
    assert.ok(
      (structured.files ?? []).some((file) => file.status === "modified"),
      `${label} answered no modified entry, so the shape of a planned change never travelled: ${spelled(answered)}`,
    );
  },
);

// R1: the advertised schema leaves which mode a scope carries to the resolver, so a
// request that names no mode is a document the service reads and not a shape the
// transport refuses. The answer names the absence with its own code, which is what
// makes the distinction reachable from the wire at all.
it(
  "answers a measure request carrying no scope mode with the typed SCOPE_MISSING body",
  { timeout: 20_000 },
  async (t) => {
    const peer = startEntry(t);
    resultOf(await initialize(peer), "initialize", peer);

    const label = "measure tools/call with an empty scope";
    const answered = await peer.request(2, "tools/call", {
      name: "measure",
      arguments: { scope: {} },
    });
    const result = resultOf(answered, label, peer);

    assert.equal(
      result.isError,
      true,
      `${label} answered a request it cannot serve as a success: ${spelled(answered)}`,
    );
    assert.equal(
      Object.hasOwn(result, "structuredContent"),
      false,
      `${label} answered structured content for a refused request: ${spelled(answered)}`,
    );
    const body = textBodyOf(result, label) as { readonly error?: { readonly code?: unknown } };
    assert.equal(
      body.error?.code,
      "SCOPE_MISSING",
      `${label} answered a code other than the one a request with no scope mode carries: ${spelled(answered)}`,
    );
  },
);
