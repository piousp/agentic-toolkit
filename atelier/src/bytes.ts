/**
 * Single owner of the size measurements the evidence respects: the byte length
 * of a text, the sha256 of its bytes, and the size limits themselves. Pure
 * functions over Node built-ins only; no state, no I/O, no clock.
 */

import { createHash } from "node:crypto";

/** A raw ticket counts against this limit; one byte more fails closed. */
export const TICKET_MAX_BYTES = 64 * 1024;

/** One goal document counts against this limit; one byte more fails closed. */
export const GOAL_MAX_BYTES = 128 * 1024;

/** A rendered diff counts against this limit; one byte more fails closed. */
export const DIFF_MAX_BYTES = 256 * 1024;

/** One review output counts against this limit; one byte more fails closed. */
export const JUDGE_OUTPUT_MAX_BYTES = 64 * 1024;

/** One stream of a check receipt counts against this limit; oversize fails closed. */
export const CHECK_STREAM_MAX_BYTES = 1024 * 1024;

/** Lowercase hex sha256 of the UTF-8 bytes of a text. */
export function sha256Hex(text: string): string {
  return createHash("sha256").update(text, "utf8").digest("hex");
}

/** Size of a text in bytes, the way the evidence limits count it. */
export function byteSize(text: string): number {
  return Buffer.byteLength(text, "utf8");
}
