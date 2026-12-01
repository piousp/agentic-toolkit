# Draft comments

Read at step 8 before writing any `draft`. Every item except GAP and FYI gets one: the comment to post on that line of the pull request, addressed to the author of the change, in English.

## Shape

- One line of prose, about 30 words. `render` rejects more than 42.
- Words are the whitespace-separated tokens of the prose (`+1` is one). Fenced code blocks and inline backtick spans do not count, and the hedge check skips them.
- Code is optional; § Code says when. With code, the draft is the prose line, a line break, then one fenced block, and nothing after the block.
- GAP: `draft` is null. FYI: the item has no entry.

## Tone and hedges

| Severity | Hedges | Tone |
|---|---|---|
| BLOCK | none | Direct. Name the concrete failing case. |
| HIGH | none | Direct but soft, with one concrete case. |
| MEDIUM, LOW, NIT, QUESTION | at most one | Hesitant: the one hedge carries the doubt. |

Hedges are counted case-insensitively, as whole words, every occurrence: `maybe`, `perhaps`, `possibly`, `might`, `probably`, `not sure`, `i think`, `i wonder`, `seems`, `it looks like`.

## Content

- [NEVER] state a defect the item does not support: no scenario, input or consequence beyond what its members cite. When the item is a doubt, the comment asks.
- No praise and no padding. No em dash (U+2014), code included.

## Already raised

When `existing_comment` is set, the draft opens with `+1`. `same concern as <author> above` may follow, then at most one short addition. [NEVER] repeat the original comment. The item's hedge budget still applies.

## Code

Code is allowed, never required, and only when both hold:
- the item has exactly one location and it carries a line or a range (`path:N` or `path:N-M`); `render` rejects a fenced block on an item with no location, a whole-file location or more than one location;
- the fix is concrete and local: a small function or a few lines at that one place.

A fix that spans several functions or classes has no anchor, so it gets no code at any severity, BLOCK and HIGH included. An inline span names a symbol or an expression; it never carries a fix that needs a block.

## Checked by render

| Rule | Checked by |
|---|---|
| A line of prose, then at most one fenced block: the second line opens the fence, the last line closes it, no other fence inside | render |
| At most 42 words outside code | render |
| No em dash (U+2014) anywhere in the draft | render |
| Hedge budget by severity (0 for BLOCK and HIGH, 1 for the rest), from the list above | render |
| Opens with `+1` when `existing_comment` is set | render |
| Null for GAP, a non-empty string for every other severity | render |
| Fenced block only on an item with one located anchor | render |
| English, addressed to the author | judgment |
| About 30 words, one idea | judgment |
| Tone by severity; BLOCK and HIGH name the failing case | judgment |
| No unsupported defect; a doubt asks | judgment |
| No praise or padding | judgment |
| After `+1`, one short addition at most, never a repeat | judgment |
| Code only for a concrete local fix | judgment |

A draft `render` accepts can still break every judgment row.

## Examples

The text after each label is the draft.

~~~text
BLOCK: This throws IndexOutOfBoundsException on an empty list, since `get(0)` runs before the size check. Could we guard it?
HIGH: If the first attempt throws, the retry budget never drops, so a failing call retries forever. Could we decrement it before the call?
MEDIUM: Maybe worth checking: a retry after a timeout now reuses the old token, so the second call gets a 401. Intended?
LOW: Maybe worth reusing `Backoff.next()` here instead of the second delay formula?
NIT: Small one, maybe name tmp delayMillis?
QUESTION: Not sure, but does any consumer read maxAttempts as zero-based?
Already raised, LOW: +1, same concern as jdoe above. Maybe decrement the budget before the call?
Already raised, HIGH: +1, same concern as jdoe above. Decrementing the budget before the call closes the loop.
Code, one anchor, HIGH:
Could we return early here? An empty list reaches `get(0)` and throws.
```java
if (items.isEmpty()) return List.of();
```
~~~

Words and hedges outside code, as `render` counts them: BLOCK 17/0, HIGH 23/0, MEDIUM 21/1, LOW 10/1, NIT 6/1, QUESTION 10/1, `+1` LOW 13/1, `+1` HIGH 15/0, code example 11/0.
