import { readdir, readFile, realpath, stat } from "node:fs/promises";
import path from "node:path";

import type { Stats } from "node:fs";
import type { MeasureLanguage } from "./contracts.ts";
import type { ErrorCode } from "./errors.ts";

// D2/M1: the root is process.cwd(), resolved once per entry and injected; the
// response layer echoes it as "." and never exposes the absolute path.
export const REPORTED_ROOT = ".";

export class WorkspaceError extends Error {
  readonly code: ErrorCode;
  readonly paths: string[] | undefined;

  constructor(code: ErrorCode, detail: string, paths?: string[]) {
    super(detail);
    this.name = "WorkspaceError";
    this.code = code;
    this.paths = paths;
  }
}

export type Workspace = {
  readonly root: string;
  listFiles(): Promise<string[]>;
  readText(relativePath: string): Promise<string>;
  readBytes(relativePath: string): Promise<Buffer>;
};

const LANGUAGE_BY_EXTENSION: ReadonlyMap<string, MeasureLanguage> = new Map([
  [".ts", "typescript"],
  [".tsx", "typescript"],
  [".mts", "typescript"],
  [".cts", "typescript"],
  [".java", "java"],
  [".scala", "scala"],
]);

export function languageOf(relativePath: string): MeasureLanguage | null {
  return LANGUAGE_BY_EXTENSION.get(path.extname(relativePath)) ?? null;
}

export function isMeasurablePath(relativePath: string): boolean {
  return languageOf(relativePath) !== null;
}

function assertSupportedExtension(requested: string): void {
  if (!isMeasurablePath(requested)) {
    throw new WorkspaceError(
      "LANGUAGE_UNSUPPORTED",
      `only .ts, .tsx, .mts, .cts, .java and .scala are measured; cannot read ${requested}`,
    );
  }
}

function isInsideRoot(root: string, candidate: string): boolean {
  return candidate === root || candidate.startsWith(root + path.sep);
}

function assertInsideRoot(root: string, candidate: string, detail: string): void {
  if (!isInsideRoot(root, candidate)) {
    throw new WorkspaceError("PATH_OUTSIDE_ROOT", detail);
  }
}

// The lexical root check, before any read: absolute paths and `..` escapes are refused.
export function assertPathInsideRoot(root: string, relativePath: string): void {
  if (path.isAbsolute(relativePath)) {
    throw new WorkspaceError(
      "PATH_OUTSIDE_ROOT",
      "workspace paths are relative to the root; an absolute path cannot be read",
    );
  }
  assertInsideRoot(
    root,
    path.resolve(root, relativePath),
    `path escapes the workspace root: ${relativePath}`,
  );
}

// A path that cannot be resolved is a read failure, not an escape: readText turns
// the missing file into FILE_UNREADABLE. Only a target outside the root is an escape.
async function resolveOrNull(candidate: string): Promise<string | null> {
  try {
    return await realpath(candidate);
  } catch {
    return null;
  }
}

async function readOrUnreadable(absolute: string, requested: string): Promise<Buffer> {
  try {
    return await readFile(absolute);
  } catch {
    throw new WorkspaceError("FILE_UNREADABLE", `cannot read ${requested}`);
  }
}

const SKIPPED_DIRECTORIES: ReadonlySet<string> = new Set([
  "node_modules",
  "dist",
  ".git",
  "target",
  ".bsp",
  ".metals",
  ".bloop",
]);

async function statOrNull(candidate: string): Promise<Stats | null> {
  try {
    return await stat(candidate);
  } catch {
    return null;
  }
}

async function walkDirectory(
  root: string,
  absoluteDirectory: string,
  relativeDirectory: string,
  visited: Set<string>,
  files: string[],
): Promise<void> {
  const realDirectory = await resolveOrNull(absoluteDirectory);
  if (realDirectory === null || visited.has(realDirectory)) {
    return;
  }
  visited.add(realDirectory);

  let entries;
  try {
    entries = await readdir(absoluteDirectory, { withFileTypes: true });
  } catch {
    return;
  }

  for (const entry of entries) {
    const relative = relativeDirectory === "" ? entry.name : `${relativeDirectory}/${entry.name}`;
    const absolute = path.join(absoluteDirectory, entry.name);
    if (entry.isSymbolicLink()) {
      const target = await resolveOrNull(absolute);
      if (target === null || !isInsideRoot(root, target)) {
        continue;
      }
    }
    // stat follows symlinks, so an entry is enumerated as the file or directory it points at.
    const info = await statOrNull(absolute);
    if (info === null) {
      continue;
    }
    if (info.isDirectory()) {
      if (SKIPPED_DIRECTORIES.has(entry.name)) {
        continue;
      }
      await walkDirectory(root, absolute, relative, visited, files);
      continue;
    }
    if (info.isFile()) {
      files.push(relative);
    }
  }
}

export async function openWorkspace(root: string = process.cwd()): Promise<Workspace> {
  const resolvedRoot = await realpath(path.resolve(root));

  async function readBytes(relativePath: string): Promise<Buffer> {
    assertPathInsideRoot(resolvedRoot, relativePath);
    const candidate = path.resolve(resolvedRoot, relativePath);
    assertSupportedExtension(relativePath);
    const resolved = await resolveOrNull(candidate);
    if (resolved === null) {
      return readOrUnreadable(candidate, relativePath);
    }
    assertInsideRoot(
      resolvedRoot,
      resolved,
      `path resolves outside the workspace root: ${relativePath}`,
    );
    return readOrUnreadable(resolved, relativePath);
  }

  return {
    root: resolvedRoot,
    async listFiles(): Promise<string[]> {
      const files: string[] = [];
      await walkDirectory(resolvedRoot, resolvedRoot, "", new Set(), files);
      return files.sort();
    },
    async readText(relativePath: string): Promise<string> {
      return (await readBytes(relativePath)).toString("utf8");
    },
    readBytes,
  };
}
