import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CHECK_STREAM_MAX_BYTES,
  DIFF_MAX_BYTES,
  JUDGE_OUTPUT_MAX_BYTES,
  TICKET_MAX_BYTES,
  byteSize,
  sha256Hex,
} from "../src/bytes.ts";

// --- Behaviour 1: the size measurement counts bytes, not characters ---

test("byteSize measures the UTF-8 bytes of a text, not its characters", () => {
  assert.equal(byteSize(""), 0, "an empty text measures zero bytes");
  assert.equal(byteSize("abc"), 3, "three ASCII characters measure three bytes");
  assert.equal(byteSize("ñ"), 2, "one two-byte character measures two bytes");
  assert.equal(byteSize("\u{1F600}"), 4, "one four-byte character measures four bytes");
});

// --- Behaviour 2: the hash is the sha256 of the accepted text ---

test("sha256Hex is the lowercase hex sha256 of the UTF-8 bytes", () => {
  // Expected digests computed with coreutils sha256sum, never with this code.
  assert.equal(
    sha256Hex(""),
    "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "the empty text has the empty sha256",
  );
  assert.equal(
    sha256Hex("abc"),
    "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    "abc has the published sha256 of abc",
  );
  assert.equal(
    sha256Hex("ñ"),
    "024bb90888ca89a15a19e9bdd8c712bfb070465fce1ef25e43c170ea44fc5e5f",
    "a multi-byte character is hashed as its UTF-8 bytes",
  );
});

// --- Behaviour 3: the design sizes are the limits the evidence obeys ---

test("the evidence limits are the sizes the design fixes", () => {
  assert.equal(TICKET_MAX_BYTES, 65536, "a raw ticket is capped at 64 KiB");
  assert.equal(JUDGE_OUTPUT_MAX_BYTES, 65536, "judge output is capped at 64 KiB");
  assert.equal(DIFF_MAX_BYTES, 262144, "a rendered diff is capped at 256 KiB");
  assert.equal(CHECK_STREAM_MAX_BYTES, 1048576, "one check stream is capped at 1 MiB");
});
