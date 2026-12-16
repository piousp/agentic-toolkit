# Draft comments

Read at step 8 before writing any `draft`. BLOCK, HIGH and MEDIUM always carry one; LOW, NIT, GAP and QUESTION admit one when the reviewer has something concrete to say; FYI, which is not a finding, carries none. The draft is the comment to post, addressed to the author of the change, in English. A GAP that carries a draft asks the question its missing test answers. Everything below rules the draft `interpretation.json` holds, the one `render` writes into the report and the page; the page also lets a reader edit it, and that text is posted as it stands, because nothing here measures it: the server, like `postit`, asks only that it be non-empty, and refuses an empty body naming the id of its item.

## Shape

- One line of prose, about 30 words. `render` rejects more than 42.
- Words are the whitespace-separated tokens of the prose (`+1` is one). Fenced code blocks and inline backtick spans do not count, and the hedge check skips them.
- Code is optional; § Code says when. With code, the draft is the prose line, a line break, then one fenced block, and nothing after the block.
- FYI: the item has no entry. GAP keeps its own suggested fix, the test it asks for; the draft, when there is one, is the question that test answers.
- The locations decide where the draft lands, never whether it exists: an item with several is commented on its first, and an item with none, or whose only location carries a path and no line, goes out as a general comment on the pull request, because an inline comment needs a line.
- An item whose `draft` is null is still postable (FYI aside) on a pull request target: the page opens an empty field for it, and the comment is whatever the reader types. Do not write a draft to fill it; an unedited, empty field is refused by the server naming the id, and nothing is posted.

## Include suggestion

The finding dialog of a postable item has an `Include suggestion` checkbox right before the draft field. It is unchecked by default and enabled only for an item that has a fix and an inline location with a line; for a general comment, or an item with no fix, it is disabled and its label says why. The fix is illustrative: committing the suggestion replaces the commented line, or the range `path:N-M`, with the code of the fix, so the reader checks it before posting; the dialog names the location it replaces. Checking the box appends a blank line and a fenced block with the info string `suggestion`, holding the fix code without its language fence, to the draft in the field, which stays editable; checking it also marks the item for posting, as the `Add to review` button of the dialog does; unchecking it removes that block and nothing else and leaves the item marked. Nothing here measures the block: it is part of the text the reader posts. A suggestion block in a general comment, a comment with no line, or in the review body is refused by the server and by `postit`, naming the id or `body`, because GitHub can apply a suggestion only to a line.

## Tone and hedges

| Severity | Draft | Hedges | Tone |
|---|---|---|---|
| BLOCK | required | none | Direct. Name the concrete failing case. |
| HIGH | required | none | Direct but soft, with one concrete case. |
| MEDIUM | required | at most one | Hesitant: the one hedge carries the doubt. |
| LOW, NIT, GAP, QUESTION | optional | at most one | Hesitant: the one hedge carries the doubt. |
| FYI | none | at most one | Not a finding: no entry, no draft and no box. |

Hedges are counted case-insensitively, as whole words, every occurrence, from this vocabulary of 27 terms: `maybe`, `perhaps`, `possibly`, `might`, `probably`, `potentially`, `likely`, `unlikely`, `apparently`, `seem`, `seems`, `it seems`, `appear`, `appears`, `it appears`, `looks like`, `it looks like`, `unclear`, `not sure`, `not certain`, `i think`, `i suspect`, `i believe`, `i wonder`, `as far as i can tell`, `if i understand correctly`, `unless i am missing something`.

A phrase counts once, not once per word: `it seems` is one hedge and does not also count `seem` or `seems`, and `it looks like` is one hedge and does not also count `looks like`. `could`, `would` and `should` are not hedges for this check.

Open with the observation or the question, never with a hedge by default. `Maybe` opening draft after draft is a defect of the review's quality: across one round the repeated opener reads as a template instead of a reading of this change. Lead with the concrete case or the question, keep the hedge beside the clause it qualifies, and keep `Maybe` at the start only when the uncertainty itself is the point of the comment.

## Content

- [NEVER] state a defect the item does not support: no scenario, input or consequence beyond what its members cite. When the item is a doubt, the comment asks.
- No praise and no padding. No em dash (U+2014), code included.

## Already raised

A match is the only case with a `+1`: no match means no `+1`. When no candidate matches, `existing_comment` is null, the reason goes to `no_match_reason` and never into the draft, and the draft is written as if the pull request had no comment on it: no `+1`, no mention of the other comments.

When `existing_comment` is set, the draft opens with `+1`. `same concern as <author> above` may follow, then at most one short addition. [NEVER] repeat the original comment. The item's hedge budget still applies. The page tags the row `already raised by <author>` and leaves its box operable: the `+1` goes out as a new comment when the reader posts it.

## Code

Code is allowed, never required, and only when both hold:
- the item has exactly one location and it carries a line or a range (`path:N` or `path:N-M`); `render` rejects a fenced block on an item with no location, a whole-file location or more than one location;
- the fix is concrete and local: a small function or a few lines at that one place.

A fix that spans several functions or classes has no anchor, so it gets no code at any severity, BLOCK and HIGH included. An inline span names a symbol or an expression; it never carries a fix that needs a block.

The anchor belongs to the code block alone: a draft with no block needs no location.

## Checked by render

| Rule | Checked by |
|---|---|
| A line of prose, then at most one fenced block: the second line opens the fence, the last line closes it, no other fence inside | render |
| At most 42 words outside code | render |
| No em dash (U+2014) anywhere in the draft | render |
| Hedge budget by severity (0 for BLOCK and HIGH, 1 for the rest), from the list above | render |
| Opens with `+1` when `existing_comment` is set | render |
| A non-empty string for BLOCK, HIGH and MEDIUM, null or a non-empty string for LOW, NIT, GAP and QUESTION, null for FYI | render |
| Fenced block only on an item with one located anchor | render |
| English, addressed to the author | judgment |
| About 30 words, one idea | judgment |
| Tone by severity; BLOCK and HIGH name the failing case | judgment |
| No unsupported defect; a doubt asks | judgment |
| No praise or padding | judgment |
| Openings vary across a round: `Maybe` is not the opener of every draft | judgment |
| After `+1`, one short addition at most, never a repeat | judgment |
| Code only for a concrete local fix | judgment |

A draft `render` accepts can still break every judgment row.

## Examples

The text after each label is the draft.

~~~text
BLOCK: This throws IndexOutOfBoundsException on an empty list, since `get(0)` runs before the size check. Could we guard it?
HIGH: If the first attempt throws, the retry budget never drops, so a failing call retries forever. Could we decrement it before the call?
MEDIUM: Worth checking, perhaps: a retry after a timeout now reuses the old token, so the second call gets a 401. Intended?
LOW: Worth reusing `Backoff.next()` here instead of the second delay formula, perhaps?
NIT: Small one, maybe name tmp delayMillis?
QUESTION: Not sure, but does any consumer read maxAttempts as zero-based?
GAP: A test could cover the empty cart, perhaps, the case this change was made for?
Already raised, LOW: +1, same concern as jdoe above. Maybe decrement the budget before the call?
Already raised, HIGH: +1, same concern as jdoe above. Decrementing the budget before the call closes the loop.
Code, one anchor, HIGH:
Could we return early here? An empty list reaches `get(0)` and throws.
```java
if (items.isEmpty()) return List.of();
```
~~~

Words and hedges outside code, as `render` counts them: BLOCK 17/0, HIGH 23/0, MEDIUM 21/1, LOW 10/1, NIT 6/1, QUESTION 10/1, GAP 15/1, `+1` LOW 13/1, `+1` HIGH 15/0, code example 11/0.
