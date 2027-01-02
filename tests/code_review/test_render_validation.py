"""Cases for render and its validation of interpretation.json in skills/coding/pablo-code-review/scripts/code_review.py."""

import contextlib
import io
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import (
    AGENTS,
    FIXTURES,
    SCRIPTS,
    add_history,
    code_review,
    document,
    output,
)
from support.cli import Result, run_script
from support.paths import ROOT

pytestmark = pytest.mark.in_process

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
GOLDEN = PIPELINE / "expected-report.md"
GOLDEN_ALL = PIPELINE / "expected-report-all.md"
GOLDEN_FINDINGS = PIPELINE / "expected-findings.md"
ROUND = "acme-widget-pr12-r1"
BLOB = "https://git.example.test/acme/widget/blob/0123456789abcdef0123456789abcdef01234567"
SHOW_ALL = "block,high,gap,medium,low,nit,question"
SEED = {"PYTHONHASHSEED": "0"}
SECTION_HEADINGS = (
    "### Convergent",
    "### Code-review",
    "### Code-QA",
    "### Deterministic",
    "### Test-review",
)
T = "code-review: interpretation.json: "


def runner_for(tmp):
    """A runner bound to the repository root and the temp dir `tmp`."""

    def runner(argv, *, cwd=None, env=None, timeout=120):
        return run_script(argv, cwd=ROOT if cwd is None else cwd, env=env, tmp=tmp, timeout=timeout)

    return runner


def work_at(directory):
    """A copy of the pipeline work dir at `directory/work` whose reports name its own diff."""
    work = directory / "work"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PIPE / "manifest.json", work / "manifest.json")
    shutil.copyfile(PIPE / "diff.patch", work / "diff.patch")
    for agent in AGENTS:
        text = (PIPE / f"{agent}.md").read_text(encoding="utf-8")
        (work / f"{agent}.md").write_text(text.replace("@WORK@", str(work)), encoding="utf-8")
    return work


def collected(run, work):
    """The work dir `work` collected and then carrying the pipeline merge file."""
    done = code_review(run, "collect", work)
    assert done.code == 0, str(done)
    add_history(work)
    shutil.copyfile(MERGE, work / "merge.json")
    return work


def judged(run, work):
    """The work dir `work` finalized, carrying the interpretation and the comments of the pipeline."""
    done = code_review(run, "finalize", work)
    assert done.code == 0, str(done)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    return work


def pipeline(run, directory, seed="0"):
    """A fresh copy of the pipeline fixture collected, finalized and rendered under PYTHONHASHSEED=<seed>; returns the render result and the work dir."""
    work = work_at(directory)
    shutil.copyfile(MERGE, work / "merge.json")
    environment = {"PYTHONHASHSEED": seed}
    done = code_review(run, "collect", work, env=environment)
    assert done.code == 0, str(done)
    add_history(work)
    done = code_review(run, "finalize", work, env=environment)
    assert done.code == 0, str(done)
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    return code_review(run, "render", work, env=environment), work


@dataclass(frozen=True)
class Rounds:
    """The round renders the cases read, built once for the session."""

    root: Path
    gold: Path
    work: Path
    report: Path
    html: Path
    rendered: Result
    all_dir: Path
    report_all: Path
    html_all: Path
    base: Path
    lowed: Result
    low_report: Path
    add_dir: Path
    added: Result
    report_add: Path


@pytest.fixture(scope="session")
def rounds(tmp_path_factory):
    """The golden render, its widened copy, its --show low and --add question copies and the base work dir."""
    root = tmp_path_factory.mktemp("render-validation")
    run = runner_for(root)

    gold = root / "golden"
    rendered, work = pipeline(run, gold)
    assert rendered.code == 0, str(rendered)

    all_dir = root / "golden-all"
    shutil.copytree(work, all_dir / "work")
    widened = code_review(run, "render", all_dir / "work", "--show", SHOW_ALL, env=SEED)
    assert widened.code == 0, str(widened)

    low_dir = root / "golden-show-low"
    shutil.copytree(work, low_dir / "work")
    lowed = code_review(run, "render", low_dir / "work", "--show", "low", env=SEED)
    assert lowed.code == 0, str(lowed)

    add_dir = root / "golden-add"
    shutil.copytree(all_dir / "work", add_dir / "work")
    added = code_review(run, "render", add_dir / "work", "--add", "question", env=SEED)
    assert added.code == 0, str(added)

    base = judged(run, collected(run, work_at(root / "render-base")))

    return Rounds(
        root=root,
        gold=gold,
        work=work,
        report=gold / f"{ROUND}.md",
        html=gold / f"{ROUND}.html",
        rendered=rendered,
        all_dir=all_dir,
        report_all=all_dir / f"{ROUND}.md",
        html_all=all_dir / f"{ROUND}.html",
        base=base,
        lowed=lowed,
        low_report=low_dir / f"{ROUND}.md",
        add_dir=add_dir,
        added=added,
        report_add=add_dir / f"{ROUND}-added.md",
    )


def rendered_with(run, base, tmp_path, name, code):
    """The render result and the out dir of a copy of the base work dir whose interpretation.json `code` rewrites."""
    directory = tmp_path / f"render-{name}"
    work = directory / "work"
    shutil.copytree(base, work)
    path = work / "interpretation.json"
    scope = {"doc": document(path), "path": str(path), "json": json, "sys": sys}
    exec(code, scope)
    path.write_text(json.dumps(scope["doc"], indent=2), encoding="utf-8")
    return code_review(run, "render", work), directory


def rendered_text(run, base, tmp_path, name, code):
    """The render result and the out dir of a copy of the base work dir whose interpretation.json text `code` rewrites."""
    directory = tmp_path / f"render-{name}"
    work = directory / "work"
    shutil.copytree(base, work)
    path = work / "interpretation.json"
    scope = {"text": path.read_text(encoding="utf-8"), "path": str(path), "sys": sys}
    exec(code, scope)
    path.write_text(scope["text"], encoding="utf-8")
    return code_review(run, "render", work), directory


def rejected(run, rounds, tmp_path, name, code, want):
    """A render the validation refuses: exit 1, exactly the expected lines and no report beside the work dir."""
    result, directory = rendered_with(run, rounds.base, tmp_path, name, code)
    listing = sorted(entry.name for entry in directory.iterdir())

    assert result.code == 1, str(result)
    assert output(result) == want, f"got {output(result)!r}, want {want!r}"
    assert not (directory / f"{ROUND}.md").exists(), f"report written, out dir holds {listing}"
    assert not (directory / f"{ROUND}.html").exists(), f"page written, out dir holds {listing}"


def accepted(run, rounds, tmp_path, name, code):
    """A render the validation accepts: exit 0 and the report beside the work dir; returns the result and the out dir."""
    result, directory = rendered_with(run, rounds.base, tmp_path, name, code)
    listing = sorted(entry.name for entry in directory.iterdir())

    assert result.code == 0, str(result)
    assert (directory / f"{ROUND}.md").is_file(), f"no report, out dir holds {listing}, output {output(result)!r}"
    return result, directory


def violations(base, code):
    """The violations validate_interpretation reports on the base work dir after `code` rewrites the documents."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    scope = {
        "doc": document(base / "interpretation.json"),
        "items_doc": document(base / "items.json"),
        "comments": document(base / "comments.json"),
        "prior": document(base / "manifest.json")["prior"],
        "json": json,
    }
    scope["nodes"] = scope["items_doc"]["nodes"]
    exec(code, scope)
    return "\n".join(
        review_render.validate_interpretation(
            scope["doc"], scope["items_doc"], scope["nodes"], scope["prior"], scope["comments"]
        )
    )


def mermaid_violations(block):
    """The violations validate_mermaid reports on `block`, one per line."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return "\n".join(review_render.validate_mermaid(block))


def render_expr(expression):
    """The value the one pure function of the renderer `expression` names, printed as the case printed it."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return str(eval(expression, {"review_render": review_render}))


def check(script, *args):
    """What one check script printed, stripped, with json, re and sys in scope and argv[1:] the arguments."""
    buffer = io.StringIO()
    saved = sys.argv
    sys.argv = ["-", script, *[str(arg) for arg in args]]
    try:
        with contextlib.redirect_stdout(buffer):
            exec(compile(script, "<check>", "exec"), {"json": json, "re": re, "sys": sys, "os": os})
    finally:
        sys.argv = saved
    return buffer.getvalue().strip()


def detail_of(identifier, path):
    """The lines of the report section headed `### <identifier> `."""
    inside, kept = False, []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("### "):
            inside = line.startswith(f"### {identifier} ")
        if inside:
            kept.append(line)
    return kept


def lines_of(path):
    """The lines of the file at `path`."""
    return Path(path).read_text(encoding="utf-8").splitlines()

# The validation of interpretation.json through render: a broken interpretation exits 1 with its violations and writes nothing.

def test_a_missing_id_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a missing id is rejected"""
    rejected(run, rounds, tmp_path, "missing-id", 'del doc["items"]["H1"]', f"{T}items: missing id H1")


def test_an_invented_id_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an invented id is rejected"""
    rejected(
        run, rounds, tmp_path, "invented-id", 'doc["items"]["H9"] = doc["items"]["H1"]', f"{T}items: unknown id H9"
    )


def test_an_em_dash_in_a_draft_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an em dash in a draft is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "em-dash",
        'doc["items"]["B1"]["draft"] += "\\u2014"',
        f"{T}items.B1.draft: contains an em dash (U+2014)",
    )


# The optional severities: nothing but null says there is no draft, and a draft there is as welcome as on the three that
# require one. A GAP with a draft of its own keeps the question it asks (written after the contract widened).

def test_a_null_draft_on_a_low_nit_gap_or_question_item_is_accepted(rounds):
    """pablo-code-review render: a null draft on a LOW, NIT, GAP or QUESTION item is accepted"""
    got = violations(
        rounds.base,
        'for name in ("L1", "N1", "G1", "Q4"):\n    doc["items"][name]["draft"] = None',
    )

    assert got == "", f"got {got!r}"


def test_a_null_draft_on_a_block_high_or_medium_item_is_still_rejected(rounds):
    """pablo-code-review render: a null draft on a BLOCK, HIGH or MEDIUM item is still rejected"""
    got = violations(
        rounds.base,
        'for name in ("B1", "H1", "H2"):\n    doc["items"][name]["draft"] = None',
    )

    assert got == (
        "interpretation.json: items.B1.draft: must be a non-empty string\n"
        "interpretation.json: items.H1.draft: must be a non-empty string\n"
        "interpretation.json: items.H2.draft: must be a non-empty string"
    ), f"got {got!r}"


def test_a_draft_on_a_fyi_item_is_rejected_wherever_an_item_is_measured(rounds):
    """pablo-code-review render: a draft on a FYI item is rejected wherever an item is measured, FYI being no item of the round"""
    got = violations(
        rounds.base,
        'item = {"id": "F1", "severity": "FYI", "locations": []}\n'
        'entry = {"explanation": "one line", "example": None, "fix": None, '
        '"draft": "Ask for the changelog entry here.", "existing_comment": None}\n'
        'doc["items"]["F1"] = entry',
    )

    assert got == "interpretation.json: items: unknown id F1", f"got {got!r}"


def test_an_empty_draft_on_an_optional_item_is_rejected(rounds):
    """pablo-code-review render: an empty draft on an optional item is rejected, null being the way to say there is none"""
    got = violations(rounds.base, 'doc["items"]["L1"]["draft"] = ""')

    assert got == "interpretation.json: items.L1.draft: must be null or a non-empty string", f"got {got!r}"


def test_a_gap_item_carries_the_question_it_posts(run, rounds, tmp_path):
    """pablo-code-review render: a GAP item carries the question it posts"""
    accepted(
        run,
        rounds,
        tmp_path,
        "gap-draft",
        'doc["items"]["G1"]["draft"] = "Could we add a test where the discount is larger than the subtotal?"',
    )


def test_a_gap_without_its_test_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a GAP without its test is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "gap-no-fix",
        'doc["items"]["G1"]["fix"] = None',
        f"{T}items.G1.fix: must be a code block for GAP: the test it asks for",
    )


def test_a_malformed_fix_on_an_item_the_default_tier_hides_is_still_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a malformed fix on an item the default tier hides is still rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "hidden-fix",
        'doc["items"]["N1"]["fix"] = "rename it"',
        f"{T}items.N1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence",
    )


def test_a_fix_that_is_not_one_fenced_code_block_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a fix that is not one fenced code block is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "fix-shape",
        'doc["items"]["B1"]["fix"] = "if (items.isEmpty()) return List.of();"',
        f"{T}items.B1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence",
    )


def test_a_fix_with_two_fenced_blocks_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a fix with two fenced blocks is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "fix-two-blocks",
        'doc["items"]["B1"]["fix"] = "```ts\\nx\\n```\\n```ts\\ny\\n```"',
        f"{T}items.B1.fix: must be null or one fenced code block: the opening line, some lines, the closing fence",
    )


def test_a_fix_is_one_fenced_block_with_nothing_around_it(run, rounds, tmp_path):
    """pablo-code-review render: a fix is one fenced block with nothing around it"""
    accepted(
        run,
        rounds,
        tmp_path,
        "fix-block",
        'doc["items"]["B1"]["fix"] = "```ts\\nconst requestId = idempotencyKey(order.id);\\n```"',
    )


def test_a_hedge_in_a_block_draft_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a hedge in a BLOCK draft is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "hedge-block",
        'doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we create", "Maybe create")',
        f"{T}items.B1.draft: 1 hedge found (maybe), BLOCK allows 0",
    )


def test_a_draft_of_43_words_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a draft of 43 words is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "long-draft",
        'doc["items"]["B1"]["draft"] += " now"',
        f"{T}items.B1.draft: 43 words outside code, the limit is 42",
    )


def test_words_inside_an_inline_code_span_are_not_counted(run, rounds, tmp_path):
    """pablo-code-review render: words inside an inline code span are not counted"""
    accepted(run, rounds, tmp_path, "span-words", 'doc["items"]["B1"]["draft"] += " `one two three four five`"')


def test_words_inside_a_fenced_code_block_are_not_counted(run, rounds, tmp_path):
    """pablo-code-review render: words inside a fenced code block are not counted"""
    accepted(
        run,
        rounds,
        tmp_path,
        "block-words",
        'doc["items"]["L2"]["draft"] = "Maybe pass the retry count in as a parameter?\\n```ts\\n" '
        '+ " ".join(["const x = 1;"] * 20) + "\\n```"',
    )


def test_a_hedge_word_inside_an_inline_code_span_is_not_counted(run, rounds, tmp_path):
    """pablo-code-review render: a hedge word inside an inline code span is not counted"""
    accepted(
        run,
        rounds,
        tmp_path,
        "span-hedge",
        'doc["items"]["N1"]["draft"] = "Small one, maybe name `perhaps` roundedCents?"',
    )


def test_two_hedges_on_a_nit_draft_are_rejected(run, rounds, tmp_path):
    """pablo-code-review render: two hedges on a NIT draft are rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "nit-two-hedges",
        'doc["items"]["N1"]["draft"] = "Small one, maybe name `tmp` roundedCents, perhaps?"',
        f"{T}items.N1.draft: 2 hedges found (maybe, perhaps), NIT allows 1",
    )


def test_two_hedges_on_a_medium_draft_are_rejected(rounds):
    """pablo-code-review render: two hedges on a MEDIUM draft are rejected"""
    got = violations(
        rounds.base,
        'next(i for i in items_doc["items"] if i["id"] == "B1")["severity"] = "MEDIUM"\n'
        'doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we", "Maybe we").replace('
        '"timeouts included", "perhaps included")',
    )

    assert got == "interpretation.json: items.B1.draft: 2 hedges found (maybe, perhaps), MEDIUM allows 1", f"got {got!r}"


def test_one_hedge_on_a_medium_draft_is_accepted(rounds):
    """pablo-code-review render: one hedge on a MEDIUM draft is accepted (written after the budget table landed)"""
    got = violations(
        rounds.base,
        'next(i for i in items_doc["items"] if i["id"] == "B1")["severity"] = "MEDIUM"\n'
        'doc["items"]["B1"]["draft"] = doc["items"]["B1"]["draft"].replace("Could we", "Maybe we")',
    )

    assert got == "", f"got {got!r}"


# Every term of the vocabulary of the reference is one hedge in a BLOCK draft, whatever its case, reported in lowercase.
HEDGE_TERMS = (
    "maybe", "perhaps", "possibly", "might", "probably", "potentially", "likely", "unlikely", "apparently",
    "seem", "seems", "it seems", "appear", "appears", "it appears", "looks like", "it looks like", "unclear",
    "not sure", "not certain", "i think", "i suspect", "i believe", "i wonder", "as far as i can tell",
    "if i understand correctly", "unless i am missing something",
)


@pytest.mark.parametrize("term", HEDGE_TERMS, ids=[f"hedge-term-{term.replace(' ', '-')}" for term in HEDGE_TERMS])
def test_every_hedge_term_of_the_vocabulary_is_one_hedge_in_a_block_draft_in_lowercase(rounds, term):
    """pablo-code-review render: the hedge '<term>' of the vocabulary is one hedge in a BLOCK draft, in lowercase"""
    got = violations(
        rounds.base, 'doc["items"]["B1"]["draft"] = "Send it, ' + term.upper() + ', before the next attempt."'
    )

    assert got == f"interpretation.json: items.B1.draft: 1 hedge found ({term}), BLOCK allows 0", f"got {got!r}"


# A phrase of the vocabulary is reported as the phrase itself, not as the shorter term it contains: a BLOCK draft that
# carries one names it, so a vocabulary that lost the phrase falls back to the term and the case goes red on the name it
# reads.
HEDGE_PHRASES = ("It seems", "It appears", "It looks like")


@pytest.mark.parametrize(
    "phrase", HEDGE_PHRASES, ids=[f"hedge-phrase-{phrase.lower().replace(' ', '-')}" for phrase in HEDGE_PHRASES]
)
def test_every_hedge_phrase_is_reported_as_the_phrase(rounds, phrase):
    """pablo-code-review render: the phrase hedge '<lower>' is one hedge in a BLOCK draft, reported as the phrase"""
    got = violations(
        rounds.base,
        'doc["items"]["B1"]["draft"] = "' + phrase + ' the retry still sends the old idempotency key."',
    )

    assert got == (
        f"interpretation.json: items.B1.draft: 1 hedge found ({phrase.lower()}), BLOCK allows 0"
    ), f"got {got!r}"


def test_a_phrase_hedge_and_another_term_are_two_hedges_not_three(rounds):
    """pablo-code-review render: a phrase hedge and another term are two hedges, not three"""
    got = violations(rounds.base, 'doc["items"]["N1"]["draft"] = "Small one, it seems unclear what tmp holds?"')

    assert got == "interpretation.json: items.N1.draft: 2 hedges found (it seems, unclear), NIT allows 1", f"got {got!r}"


def test_could_would_should_and_a_word_that_only_contains_a_term_are_not_hedges(rounds):
    """pablo-code-review render: 'could', 'would', 'should' and a word that only contains a term are not hedges"""
    got = violations(
        rounds.base,
        'doc["items"]["B1"]["draft"] = "The rounding gap seemingly disappears: could we assert 25.005, '
        'and would a caller still send it, and should it drop the key?"',
    )

    assert got == "", f"got {got!r}"


def test_a_phrase_hedge_inside_an_inline_code_span_is_not_counted(rounds):
    """pablo-code-review render: a phrase hedge inside an inline code span is not counted"""
    got = violations(
        rounds.base, 'doc["items"]["H1"]["draft"] = "Add the assertion for 25.005; the `it seems` wording can go."'
    )

    assert got == "", f"got {got!r}"


def test_a_hedge_of_the_vocabulary_inside_a_fenced_code_block_is_not_counted(rounds):
    """pablo-code-review render: a hedge of the vocabulary inside a fenced code block is not counted"""
    got = violations(
        rounds.base,
        'doc["items"]["H1"]["draft"] = "Add the boundary assertion for 25.005?\\n```ts\\n'
        '// it appears the helper rounds down\\nconst x = roundCents(25.005);\\n```"',
    )

    assert got == "", f"got {got!r}"


def test_a_draft_with_a_second_prose_line_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a draft with a second prose line is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "two-prose-lines",
        'doc["items"]["H1"]["draft"] += "\\nCould we rethrow?"',
        f"{T}items.H1.draft: must be one line of prose, optionally followed by one fenced code block and nothing else",
    )


def test_text_after_the_fenced_block_of_a_draft_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: text after the fenced block of a draft is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "text-after-block",
        'doc["items"]["L2"]["draft"] += "\\nAnd one more thing."',
        f"{T}items.L2.draft: must be one line of prose, optionally followed by one fenced code block and nothing else",
    )


def test_a_draft_with_two_fenced_blocks_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a draft with two fenced blocks is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "two-blocks",
        'doc["items"]["L2"]["draft"] += "\\n```ts\\nx\\n```"',
        f"{T}items.L2.draft: must be one line of prose, optionally followed by one fenced code block and nothing else",
    )


def test_a_fenced_block_on_an_item_with_several_locations_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a fenced block on an item with several locations is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "block-several-locations",
        'doc["items"]["H2"]["draft"] += "\\n```ts\\nx\\n```"',
        f"{T}items.H2.draft: a fenced code block needs an item with exactly one location that carries a line",
    )


def test_a_fenced_block_on_an_item_with_no_location_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a fenced block on an item with no location is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "block-no-location",
        'doc["items"]["Q4"]["draft"] += "\\n```ts\\nx\\n```"',
        f"{T}items.Q4.draft: a fenced code block needs an item with exactly one location that carries a line",
    )


def test_a_fenced_block_on_an_item_with_a_whole_file_location_is_rejected(rounds):
    """pablo-code-review render: a fenced block on an item with a whole-file location is rejected"""
    got = violations(
        rounds.base,
        'next(i for i in items_doc["items"] if i["id"] == "L2")["locations"] = '
        '[{"path": "src/pay.ts", "start": None, "end": None}]',
    )

    assert got == (
        "interpretation.json: items.L2.draft: a fenced code block needs an item with exactly one location that carries a line"
    ), f"got {got!r}"


def test_an_existing_comment_id_that_comments_json_does_not_hold_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an existing_comment id that comments.json does not hold is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "unfetched-comment",
        'doc["items"]["H2"]["existing_comment"] = 9999',
        f"{T}items.H2.existing_comment: comment id 9999 is not in comments.json",
    )


def test_an_existing_comment_is_rejected_when_comments_json_is_absent(run, rounds, tmp_path):
    """pablo-code-review render: an existing_comment is rejected when comments.json is absent"""
    rejected(
        run,
        rounds,
        tmp_path,
        "comments-absent",
        'import os; os.remove(os.path.join(os.path.dirname(path), "comments.json"))',
        f"{T}items.H2.existing_comment: must be null when comments.json is absent or not checked",
    )


def test_an_existing_comment_is_rejected_when_comments_json_was_not_checked(rounds):
    """pablo-code-review render: an existing_comment is rejected when comments.json was not checked"""
    got = violations(rounds.base, 'comments["status"] = "not_checked"; comments["comments"] = []')

    assert got == (
        "interpretation.json: items.H2.existing_comment: must be null when comments.json is absent or not checked"
    ), f"got {got!r}"


def test_an_already_raised_draft_must_open_with_plus_one(run, rounds, tmp_path):
    """pablo-code-review render: an already-raised draft must open with +1"""
    rejected(
        run,
        rounds,
        tmp_path,
        "no-plus-one",
        'doc["items"]["H2"]["draft"] = "Could we rethrow after logging?"',
        f'{T}items.H2.draft: must start with "+1" when existing_comment is set',
    )


def test_a_quote_in_a_node_label_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a quote in a node label is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "label-quote",
        'doc["mermaid"]["nodes"]["n1"] = "new \\"rounding\\" helper"',
        f"{T}mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'-",
    )


def test_an_edge_to_an_unknown_node_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an edge to an unknown node is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "edge-unknown-node",
        'doc["mermaid"]["edges"][0]["to"] = "n9"',
        f"{T}mermaid.edges[0]: unknown node n9",
    )


def test_a_self_loop_edge_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a self-loop edge is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "edge-self-loop",
        'doc["mermaid"]["edges"][0]["to"] = "n2"',
        f"{T}mermaid.edges[0]: self-loop on n2",
    )


def test_a_duplicate_edge_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a duplicate edge is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "edge-duplicate",
        'doc["mermaid"]["edges"].append(dict(doc["mermaid"]["edges"][0], label=None))',
        f"{T}mermaid.edges[2]: duplicate edge n2 -> n1",
    )


def test_a_bad_character_in_an_edge_label_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a bad character in an edge label is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "edge-label",
        'doc["mermaid"]["edges"][0]["label"] = "uses [x]"',
        f"{T}mermaid.edges[0].label: label must be null or 1-40 characters from A-Za-z0-9 .,:/_()+=?!'-",
    )


def test_a_template_node_with_no_label_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a template node with no label is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "node-missing",
        'del doc["mermaid"]["nodes"]["n3"]; doc["mermaid"]["edges"] = doc["mermaid"]["edges"][:1]',
        f"{T}mermaid.nodes: missing node n3",
    )


def test_a_label_for_a_node_outside_the_template_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a label for a node outside the template is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "node-unknown",
        'doc["mermaid"]["nodes"]["n9"] = "extra"',
        f"{T}mermaid.nodes: unknown node n9",
    )


def test_a_flowchart_of_the_three_line_shapes_is_a_valid_mermaid_block():
    """pablo-code-review render: a flowchart of the three line shapes is a valid mermaid block"""
    got = mermaid_violations(
        'flowchart TD\n  n1["src/a.ts: parse step (H1)"]\n  n2["src/b.ts: render step"]\n'
        "  n1 --> n2\n  n2 -->|uses| n1"
    )

    assert got == "", f"got {got!r}"


def test_a_self_loop_edge_in_a_mermaid_block_is_rejected():
    """pablo-code-review render: a self-loop edge in a mermaid block is rejected"""
    got = mermaid_violations('flowchart TD\n  n1["src/a.ts: parse step"]\n  n1 --> n1')

    assert got == "mermaid: line 3: self-loop on n1", f"got {got!r}"


def test_a_duplicate_edge_in_a_mermaid_block_is_rejected():
    """pablo-code-review render: a duplicate edge in a mermaid block is rejected"""
    got = mermaid_violations(
        'flowchart TD\n  n1["src/a.ts: parse step"]\n  n2["src/b.ts: render step"]\n'
        "  n1 --> n2\n  n1 -->|uses| n2"
    )

    assert got == "mermaid: line 5: duplicate edge n1 -> n2", f"got {got!r}"


def test_an_edge_end_that_no_node_line_declares_is_rejected():
    """pablo-code-review render: an edge end that no node line declares is rejected"""
    got = mermaid_violations('flowchart TD\n  n1["src/a.ts: parse step"]\n  n1 --> n2')

    assert got == "mermaid: line 3: node n2 is not declared", f"got {got!r}"


def test_subgraph_and_end_lines_in_a_mermaid_block_are_rejected():
    """pablo-code-review render: subgraph and end lines in a mermaid block are rejected"""
    got = mermaid_violations('flowchart TD\n  subgraph g\n  n1["src/a.ts: parse step"]\n  end')

    assert got == (
        "mermaid: line 2: subgraph and end are not allowed\n"
        "mermaid: line 4: subgraph and end are not allowed"
    ), f"got {got!r}"


def test_a_node_label_with_a_raw_quote_in_a_mermaid_block_is_rejected():
    """pablo-code-review render: a node label with a raw quote in a mermaid block is rejected"""
    got = mermaid_violations('flowchart TD\n  n1["src/a.ts: say "hi""]')

    assert got == "mermaid: line 2: not a node line, an edge line or the flowchart line", f"got {got!r}"


def test_a_mermaid_block_that_does_not_open_with_the_flowchart_line_is_rejected():
    """pablo-code-review render: a mermaid block that does not open with the flowchart line is rejected"""
    got = mermaid_violations('graph TD\n  n1["src/a.ts: parse step"]')

    assert got == 'mermaid: line 1: must be "flowchart TD"', f"got {got!r}"


def test_a_duplicate_json_key_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a duplicate JSON key is rejected"""
    result, directory = rendered_text(
        run,
        rounds.base,
        tmp_path,
        "duplicate-keys",
        'text = text.replace("\\"prior\\": [],", "\\"prior\\": [],\\n  \\"prior\\": [],")',
    )

    assert result.code == 1, str(result)
    assert output(result) == f'{T}$: duplicate key "prior"', f"got {output(result)!r}"


def test_an_interpretation_json_that_is_not_json_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an interpretation.json that is not JSON is rejected"""
    result, directory = rendered_text(run, rounds.base, tmp_path, "invalid-json", 'text = "{"')

    assert result.code == 1, str(result)
    assert output(result) == f"{T}$: not valid JSON at line 1 column 2", f"got {output(result)!r}"


def test_an_unknown_top_level_key_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an unknown top-level key is rejected"""
    rejected(run, rounds, tmp_path, "top-unknown-key", 'doc["extra"] = 1', f'{T}$: unknown key "extra"')


def test_a_missing_top_level_key_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a missing top-level key is rejected"""
    rejected(run, rounds, tmp_path, "top-missing-key", 'del doc["objectives"]', f'{T}$: missing key "objectives"')


# The per-item decision (schema v2): every item carries no_match_reason, and an item with candidate comments and no
# existing_comment says why none of them is the finding.

def test_an_item_without_the_no_match_reason_key_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an item without the no_match_reason key is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "reason-missing",
        'del doc["items"]["L1"]["no_match_reason"]',
        f'{T}items.L1: missing key "no_match_reason"',
    )


def test_a_misspelt_candidates_key_is_still_an_unknown_key(run, rounds, tmp_path):
    """pablo-code-review render: a misspelt candidates key is still an unknown key"""
    rejected(
        run,
        rounds,
        tmp_path,
        "reason-misspelt",
        'doc["items"]["L1"]["candidate"] = [9001]',
        f'{T}items.L1: unknown key "candidate"',
    )


CANDIDATES_COPIED = (
    'doc["items"]["L1"]["candidates"] = [{"id": 1}, "free text"]\n'
    'doc["items"]["H1"]["candidates"] = []'
)


def test_a_candidates_list_copied_from_the_template_is_accepted(run, rounds, tmp_path):
    """pablo-code-review render: a candidates list copied from the template is accepted"""
    accepted(run, rounds, tmp_path, "candidates-copied", CANDIDATES_COPIED)


def test_a_candidates_list_is_never_read_the_report_equals_the_golden(run, rounds, tmp_path):
    """pablo-code-review render: a candidates list is never read: the report equals the golden"""
    result, directory = accepted(run, rounds, tmp_path, "candidates-copied", CANDIDATES_COPIED)
    report = directory / f"{ROUND}.md"

    assert report.read_bytes() == GOLDEN.read_bytes(), (
        f"report differs from {GOLDEN}, output {output(result)!r}, report {report.read_text(encoding='utf-8')[:400]!r}"
    )


def test_an_item_with_six_candidates_no_match_and_no_reason_is_refused_with_the_count(rounds):
    """pablo-code-review render: an item with six candidates, no match and no reason is refused with the count"""
    got = violations(rounds.base, 'doc["items"]["G1"]["no_match_reason"] = None')

    assert got == (
        "interpretation.json: items.G1.no_match_reason: must be a single non-empty line when existing_comment is null "
        "and the item has 6 candidate comments"
    ), f"got {got!r}"


def test_the_count_line_is_singular_for_one_candidate(rounds):
    """pablo-code-review render: the count line is singular for one candidate"""
    got = violations(
        rounds.base,
        'doc["items"]["B1"]["no_match_reason"] = None\ncomments["candidates"]["B1"] = [9004]',
    )

    assert got == (
        "interpretation.json: items.B1.no_match_reason: must be a single non-empty line when existing_comment is null "
        "and the item has 1 candidate comment"
    ), f"got {got!r}"


def test_comments_that_were_not_checked_ask_for_no_decision(rounds):
    """pablo-code-review render: comments that were not checked ask for no decision"""
    got = violations(
        rounds.base,
        'comments["status"] = "not_checked"\ndoc["items"]["H2"]["existing_comment"] = None\n'
        'for entry in doc["items"].values():\n    entry["no_match_reason"] = None',
    )

    assert got == "", f"got {got!r}"


def test_a_reason_beside_an_existing_comment_is_refused(rounds):
    """pablo-code-review render: a reason beside an existing_comment is refused"""
    got = violations(rounds.base, 'doc["items"]["H2"]["no_match_reason"] = "None of them says this."')

    assert got == "interpretation.json: items.H2.no_match_reason: must be null when existing_comment is set", f"got {got!r}"


BAD_REASONS = ('""', '"  "', '"a\\nb"', "7")


@pytest.mark.parametrize("bad", BAD_REASONS, ids=[f"reason-shape-{bad}" for bad in BAD_REASONS])
def test_a_no_match_reason_that_is_not_one_non_empty_line_is_rejected(rounds, bad):
    """pablo-code-review render: a no_match_reason of '<bad>' is not one non-empty line"""
    got = violations(rounds.base, f'doc["items"]["G1"]["no_match_reason"] = {bad}')

    assert got == "interpretation.json: items.G1.no_match_reason: must be null or a single non-empty line", f"got {got!r}"


def test_a_reason_on_an_item_with_no_candidates_is_accepted(rounds):
    """pablo-code-review render: a reason on an item with no candidates is accepted"""
    got = violations(rounds.base, 'doc["items"]["H1"]["no_match_reason"] = "Nothing earlier touches the rounding helper."')

    assert got == "", f"got {got!r}"


def test_render_refuses_an_item_with_candidates_and_no_decision_and_writes_no_report(run, rounds, tmp_path):
    """pablo-code-review render: render refuses an item with candidates and no decision, and writes no report"""
    rejected(
        run,
        rounds,
        tmp_path,
        "decision-render",
        'doc["items"]["G1"]["no_match_reason"] = None',
        f"{T}items.G1.no_match_reason: must be a single non-empty line when existing_comment is null "
        "and the item has 6 candidate comments",
    )


def test_a_round_that_decides_every_item_renders(run, rounds, tmp_path):
    """pablo-code-review render: a round that decides every item renders"""
    accepted(run, rounds, tmp_path, "decision-golden", "pass")


def test_the_reasons_reach_neither_the_report_nor_the_page(run, rounds, tmp_path):
    """pablo-code-review render: the reasons reach neither the report nor the page"""
    result, directory = accepted(run, rounds, tmp_path, "decision-golden", "pass")
    report = directory / f"{ROUND}.md"
    page = directory / f"{ROUND}.html"
    text = report.read_text(encoding="utf-8") + page.read_text(encoding="utf-8")

    assert report.read_bytes() == GOLDEN.read_bytes(), f"report differs from {GOLDEN}, output {output(result)!r}"
    assert "No earlier comment" not in text, f"a reason reached the report or the page, output {output(result)!r}"


def test_a_v1_file_is_refused_with_the_line_naming_v2(run, rounds, tmp_path):
    """pablo-code-review render: a v1 file is refused with the line naming v2"""
    rejected(
        run,
        rounds,
        tmp_path,
        "schema-value",
        'doc["schema"] = "pablo-code-review/interpretation/v1"',
        f'{T}schema: must be "pablo-code-review/interpretation/v2"',
    )


def test_an_empty_objectives_list_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an empty objectives list is rejected"""
    rejected(
        run, rounds, tmp_path, "objectives-empty", 'doc["objectives"] = []', f"{T}objectives: must be a non-empty list"
    )


def test_an_objective_that_is_not_one_non_empty_line_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an objective that is not one non-empty line is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "objective-lines",
        'doc["objectives"] = ["first line\\nsecond line", "  "]',
        f"{T}objectives[0]: must be a single non-empty line\n"
        f"{T}objectives[1]: must be a single non-empty line",
    )


def test_an_item_with_an_unknown_key_or_a_missing_key_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an item with an unknown key or a missing key is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "item-keys",
        'doc["items"]["H1"]["note"] = "x"; del doc["items"]["L1"]["example"]',
        f'{T}items.H1: unknown key "note"\n{T}items.L1: missing key "example"',
    )


def test_an_empty_explanation_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an empty explanation is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "explanation-empty",
        'doc["items"]["L1"]["explanation"] = "  "',
        f"{T}items.L1.explanation: must be a non-empty string",
    )


def test_an_explanation_line_that_starts_with_a_heading_mark_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an explanation line that starts with a heading mark is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "explanation-heading",
        'doc["items"]["L1"]["explanation"] = "First line.\\n# A heading"',
        f'{T}items.L1.explanation: must not have a line starting with "#"',
    )


def test_an_explanation_with_a_code_fence_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an explanation with a code fence is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "explanation-fence",
        'doc["items"]["L1"]["explanation"] = "Use this:\\n```\\nx\\n```"',
        f"{T}items.L1.explanation: must not contain a code fence",
    )


def test_a_block_item_without_an_example_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: a BLOCK item without an example is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "example-required",
        'doc["items"]["B1"]["example"] = None',
        f"{T}items.B1.example: must be a non-empty string for BLOCK, HIGH and MEDIUM",
    )


def test_an_example_that_is_neither_a_string_nor_null_is_rejected(run, rounds, tmp_path):
    """pablo-code-review render: an example that is neither a string nor null is rejected"""
    rejected(
        run,
        rounds,
        tmp_path,
        "example-type",
        'doc["items"]["L1"]["example"] = 5',
        f"{T}items.L1.example: must be a string or null",
    )


# A round whose optional items carry no draft reaches its report and its page: the explanation of such an item keeps its
# title and leaves the draft comment out, where the old contract could not write that round at all.

def test_a_round_whose_low_nit_gap_and_question_items_carry_no_draft_renders(run, rounds, tmp_path):
    """pablo-code-review render: a round whose LOW, NIT, GAP and QUESTION items carry no draft renders"""
    accepted(
        run,
        rounds,
        tmp_path,
        "draft-optional",
        'for name in ("L1", "N1", "G1", "Q4"):\n    doc["items"][name]["draft"] = None',
    )


def test_a_prior_item_with_no_status_row_is_rejected(rounds):
    """pablo-code-review render: a prior item with no status row is rejected"""
    got = violations(rounds.base, 'prior = [{"id": "r1:H1"}]; doc["prior"] = []')

    assert got == "interpretation.json: prior: missing id r1:H1", f"got {got!r}"


def test_a_prior_row_for_an_id_the_manifest_does_not_list_is_rejected(rounds):
    """pablo-code-review render: a prior row for an id the manifest does not list is rejected"""
    got = violations(
        rounds.base,
        'doc["prior"] = [{"id": "r1:H9", "status": "open", "reason": None, "current_id": None}]',
    )

    assert got == "interpretation.json: prior: unknown id r1:H9", f"got {got!r}"


def test_a_prior_id_given_twice_is_rejected(rounds):
    """pablo-code-review render: a prior id given twice is rejected"""
    got = violations(
        rounds.base,
        'prior = [{"id": "r1:H1"}]; row = {"id": "r1:H1", "status": "open", "reason": None, '
        '"current_id": None}; doc["prior"] = [row, dict(row)]',
    )

    assert got == "interpretation.json: prior: duplicate id r1:H1", f"got {got!r}"


def test_a_current_id_that_is_not_a_non_fyi_item_or_on_a_row_that_is_not_open_is_rejected(rounds):
    """pablo-code-review render: a current_id that is not a non-FYI item, or on a row that is not open, is rejected"""
    got = violations(
        rounds.base,
        'prior = [{"id": "r1:H1"}, {"id": "r1:H2"}]\n'
        'doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": None, "current_id": "B1"}, '
        '{"id": "r1:H2", "status": "open", "reason": None, "current_id": "F1"}]',
    )

    assert got == (
        "interpretation.json: prior[0].current_id: only allowed with status open\n"
        "interpretation.json: prior[1].current_id: must be the id of a non-FYI item"
    ), f"got {got!r}"


def test_a_prior_status_outside_open_resolved_and_outdated_is_rejected(rounds):
    """pablo-code-review render: a prior status outside open, resolved and outdated is rejected"""
    got = violations(
        rounds.base,
        'prior = [{"id": "r1:H1"}]\n'
        'doc["prior"] = [{"id": "r1:H1", "status": "fixed", "reason": None, "current_id": None}]',
    )

    assert got == "interpretation.json: prior[0].status: must be open, resolved or outdated", f"got {got!r}"


def test_prior_rows_that_cover_the_manifest_ids_exactly_once_are_accepted(rounds):
    """pablo-code-review render: prior rows that cover the manifest ids exactly once are accepted (written after the rule landed)"""
    got = violations(
        rounds.base,
        'prior = [{"id": "r1:H1"}, {"id": "r1:B1"}]\n'
        'doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "fixed in the retry path", '
        '"current_id": None}, {"id": "r1:B1", "status": "open", "reason": None, "current_id": "B1"}]',
    )

    assert got == "", f"got {got!r}"


def test_a_prior_row_with_an_unknown_or_missing_key_is_rejected(rounds):
    """pablo-code-review render: a prior row with an unknown or missing key is rejected"""
    got = violations(
        rounds.base, 'doc["prior"] = [{"id": "r1:H9", "status": "open", "note": "x", "current_id": None}]'
    )

    assert got == (
        'interpretation.json: prior[0]: missing key "reason"\n'
        'interpretation.json: prior[0]: unknown key "note"'
    ), f"got {got!r}"


def test_a_prior_reason_that_is_not_one_non_empty_line_or_null_is_rejected(rounds):
    """pablo-code-review render: a prior reason that is not one non-empty line or null is rejected"""
    got = violations(
        rounds.base,
        'prior = [{"id": "r1:H1"}]\n'
        'doc["prior"] = [{"id": "r1:H1", "status": "resolved", "reason": "two\\nlines", "current_id": None}]',
    )

    assert got == "interpretation.json: prior[0].reason: must be null or a single non-empty line", f"got {got!r}"


def test_several_violations_are_all_reported_sorted_one_per_line(run, rounds, tmp_path):
    """pablo-code-review render: several violations are all reported, sorted, one per line"""
    rejected(
        run,
        rounds,
        tmp_path,
        "several-violations",
        'doc["items"]["H1"]["draft"] += "\\u2014"; del doc["items"]["L1"]; '
        'doc["mermaid"]["nodes"]["n1"] = "a\\"b"; doc["objectives"] = []',
        f"{T}items.H1.draft: contains an em dash (U+2014)\n"
        f"{T}items: missing id L1\n"
        f"{T}mermaid.nodes.n1: label must be 1-60 characters from A-Za-z0-9 .,:/_()+=?!'-" + "\n"
        f"{T}objectives: must be a non-empty list",
    )


def test_an_item_that_is_not_an_object_is_rejected(rounds):
    """pablo-code-review render: an item that is not an object is rejected"""
    got = violations(rounds.base, 'doc["items"]["H1"] = "text"')

    assert got == "interpretation.json: items.H1: must be an object", f"got {got!r}"


def test_a_mermaid_section_that_is_not_an_object_is_rejected(rounds):
    """pablo-code-review render: a mermaid section that is not an object is rejected"""
    got = violations(rounds.base, 'doc["mermaid"] = []')

    assert got == "interpretation.json: mermaid: must be an object", f"got {got!r}"


def test_mermaid_nodes_that_are_not_an_object_are_rejected(rounds):
    """pablo-code-review render: mermaid nodes that are not an object are rejected"""
    got = violations(rounds.base, 'doc["mermaid"]["nodes"] = ["n1"]')

    assert got == "interpretation.json: mermaid.nodes: must be an object", f"got {got!r}"


def test_mermaid_edges_that_are_not_a_list_are_rejected(rounds):
    """pablo-code-review render: mermaid edges that are not a list are rejected"""
    got = violations(rounds.base, 'doc["mermaid"]["edges"] = {}')

    assert got == "interpretation.json: mermaid.edges: must be a list", f"got {got!r}"


def test_a_mermaid_edge_that_is_not_an_object_is_rejected(rounds):
    """pablo-code-review render: a mermaid edge that is not an object is rejected"""
    got = violations(rounds.base, 'doc["mermaid"]["edges"].append("n1")')

    assert got == "interpretation.json: mermaid.edges[2]: must be an object", f"got {got!r}"


def test_a_prior_section_that_is_not_a_list_is_rejected(rounds):
    """pablo-code-review render: a prior section that is not a list is rejected"""
    got = violations(rounds.base, 'doc["prior"] = {}')

    assert got == "interpretation.json: prior: must be a list", f"got {got!r}"


def test_a_prior_row_that_is_not_an_object_is_rejected(rounds):
    """pablo-code-review render: a prior row that is not an object is rejected"""
    got = violations(rounds.base, 'doc["prior"] = ["r1:H1"]')

    assert got == "interpretation.json: prior[0]: must be an object", f"got {got!r}"


def test_a_one_line_draft_with_an_inline_code_fence_is_rejected_by_the_shape_rule(rounds):
    """pablo-code-review render: a one-line draft with an inline code fence is rejected by the shape rule"""
    got = violations(rounds.base, 'doc["items"]["L1"]["draft"] = "Use ```x``` here"')

    assert got == (
        "interpretation.json: items.L1.draft: must be one line of prose, optionally followed by one fenced code block "
        "and nothing else"
    ), f"got {got!r}"


# The checks the bash cases ran over the report and the page, each one a script with json, re and sys in scope.

DIVIDER_CHECK = r'''
def check(path):
    text = open(path).read()
    lines = text.split("\n")
    start = lines.index("## Explanation")
    body = lines[start + 1 :]
    heads = [n for n, line in enumerate(body) if re.match(r"### [A-Z]+[0-9]+ ", line)]
    bars = [n for n, line in enumerate(body) if line == "---"]
    if len(bars) != len(heads) - 1 or not heads or body[0].startswith("---"):
        return 0
    if any(not (body[n - 1] == "" and body[n + 1] == "") for n in bars):
        return 0
    if any(not (heads[k] < bars[k] < heads[k + 1]) for k in range(len(bars))):
        return 0
    if text.rstrip("\n").endswith("---") or lines.count("---") != len(bars) + 2:
        return 0
    return 1
'''


HTML_PAYLOAD = r'''
def payload(path):
    page = open(path).read()
    found = re.findall(r"<script type=\"application/json\" id=\"report\">(.*?)</script>", page, re.S)
    return json.loads(found[0]) if len(found) == 1 else None
def without_front(path):
    lines = open(path).read().split("\n")
    body = "\n".join(lines[lines.index("---", 1) + 1 :]).lstrip("\n")
    return re.sub(r"^## \[Open the interactive version \(HTML\)\]\(\./[^()\s]+\.html\)\n\n", "", body, count=1, flags=re.M)
'''


CSS_ANALYZER = r'''
def css_rules(style):
    """Every rule of a sheet in source order, nested at-rules walked, as (head, body); an at-rule carries its own body."""
    found = []
    def walk(text):
        pos = 0
        while True:
            opening = text.find("{", pos)
            if opening < 0:
                return
            head = " ".join(text[pos:opening].split())
            depth = 0
            for at in range(opening, len(text)):
                depth += {"{": 1, "}": -1}.get(text[at], 0)
                if depth == 0:
                    break
            body = text[opening + 1:at]
            found.append((head, body))
            if head.startswith("@"):
                walk(body)
            pos = at + 1
    walk(style)
    return found

def css_declarations(style):
    """The declarations of every plain rule: selector -> property -> value, a later rule over an earlier one."""
    rules = {}
    for head, body in css_rules(style):
        if head.startswith("@"):
            continue
        declared = [part.split(":", 1) for part in body.split(";") if ":" in part]
        for selector in head.split(","):
            rules.setdefault(" ".join(selector.split()), {}).update((k.strip(), v.strip()) for k, v in declared)
    return rules
'''


STYLE_CHECK = CSS_ANALYZER + r'''
def edges(declared):
    if "margin" in declared:
        parts = declared["margin"].split()
        return parts[0], parts[2] if len(parts) > 2 else parts[0]
    return declared.get("margin-top", "0"), declared.get("margin-bottom", "0")

def stands(value):
    return value not in ("0", "0px", "0rem", "0em", "0%")

def check(path):
    page = open(path).read()
    style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    rules = css_declarations(style)
    if "!important" in style:
        return 0
    if not all("line-height" in rules.get(tag, {}) for tag in ("h1", "h2", "h3")):
        return 0
    if not all(all(stands(edge) for edge in edges(rules.get(tag, {}))) for tag in ("h2", "h3")):
        return 0
    return 1 if all(all(stands(edge) for edge in edges(rules.get(tag, {}))) for tag in ("p", "ul", "ol")) else 0
'''


CASCADE_CHECK = CSS_ANALYZER + r'''
def weight(selector):
    ids = len(re.findall(r"#[\w-]+", selector))
    rest = re.sub(r"#[\w-]+", " ", selector)
    classes = len(re.findall(r"[.:][\w-]+|\[[^\]]*\]", rest))
    return (ids, classes, len(re.sub(r"[.:][\w-]+|\[[^\]]*\]|[>+~]", " ", rest).split()))

def wins(rules, sheet, prop, value):
    target = sheet.split()[-1]
    found = [(weight(sel), decl[prop]) for sel, decl in rules.items() if sel.split()[-1] == target and prop in decl]
    if not found:
        return 0
    top = max(seen for seen, _ in found)
    return 1 if top >= weight(sheet) and all(declared == value for seen, declared in found if seen == top) else 0

def check(style, sheet, wanted):
    if "!important" in style:
        return 0
    rules = css_declarations(style)
    return 1 if all(wins(rules, sheet, prop, value) for prop, value in wanted) else 0
'''


TOKEN_CHECK = CSS_ANALYZER + r'''
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    bodies = [body.replace(" ", "") for head, body in css_rules(style) if ":root" in [part.strip() for part in head.split(",")]]
    names = ["block", "high", "medium", "low", "nit", "gap", "question", "fyi"]
    if len(bodies) != 2:
        return 0
    return 1 if all(all("--s-" + name + ":" in body for name in names) for body in bodies) else 0
'''


TABLE_CHECK = CSS_ANALYZER + r'''
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    rules = {}
    for head, body in css_rules(style):
        if not head.startswith("@"):
            rules.setdefault(head, body)
    head_rule = rules.get("thead th", "").replace(" ", "")
    stripes = [key for key in rules if key.startswith("tbody tr:nth-child(") and ("even" in key or "odd" in key)]
    hover = [key for key in rules if key.startswith("tbody tr:hover")]
    return 1 if "position:sticky" in head_rule and stripes and hover else 0
'''


NOWRAP_CHECK = r'''
def check(style):
    def one_line(cell):
        return re.search(r"[.]" + cell + r"[^{}]*\{[^{}]*white-space:\s*nowrap", style) is not None
    return 1 if one_line("source-cell") and one_line("place-cell") else 0
'''


POSTIT_BOX_CHECK = CSS_ANALYZER + r'''
def number(value):
    found = re.search(r"([0-9]*[.]?[0-9]+)", value or "")
    return float(found.group(1)) if found else 0.0

def check(style):
    if "!important" in style:
        return 0
    rules = css_declarations(style)
    pick = lambda selector: rules.get("input[type=checkbox]" + selector, {})
    box, tick, on, ontick = pick(""), pick("::after"), pick(":checked"), pick(":checked::after")
    focus, off, hover = pick(":focus-visible"), pick(":disabled"), pick(":hover:not(:disabled)")
    light, _, dark = style.partition("@media (prefers-color-scheme: dark)")
    size = re.search(r"--box:\s*([0-9.]+)rem", light)
    if not size or not 1.5 <= float(size.group(1)) <= 1.8 or "--box:" in dark:
        return 0
    if box.get("appearance") != "none" or box.get("-webkit-appearance") != "none":
        return 0
    if box.get("width") != "var(--box)" or box.get("height") != "var(--box)":
        return 0
    border = box.get("border", "")
    if "var(--fg)" not in border or "solid" not in border or number(border) < 0.15 or "rem" not in border:
        return 0
    if tick.get("content") != "\"\"" or "rotate" not in tick.get("transform", "") or tick.get("opacity") != "0":
        return 0
    if ontick.get("opacity") != "1" or on.get("background") != "var(--accent)" or "var(--accent)" not in on.get("border-color", ""):
        return 0
    if "var(--accent)" not in focus.get("outline", "") or "border-color" not in hover:
        return 0
    if not 0.55 <= number(off.get("opacity")) < 1 or off.get("border-style") != "dashed" or off.get("cursor") != "not-allowed":
        return 0
    if "url(" in style:
        return 0
    return 1 if all(token in dark for token in ("--fg:", "--bg:", "--accent:")) else 0
'''


POSTIT_OFF_CHECK = r'''
def check(style):
    if "!important" in style:
        return 0
    found = re.search(r"input\[type=checkbox\]:disabled\s*\{([^}]*)\}", style)
    if not found:
        return 0
    body = found.group(1).replace(" ", "")
    opacity = re.search(r"opacity:([.0-9]+)", body)
    return 1 if opacity and 0.55 <= float(opacity.group(1)) < 1 and "cursor:not-allowed" in body and "border-style:dashed" in body else 0
'''


REVIEW_BUTTON_STYLE_CHECK = CSS_ANALYZER + r'''
def number(value):
    found = re.search(r"([0-9]*[.]?[0-9]+)", value or "")
    return float(found.group(1)) if found else 0.0

def check(style):
    rules = css_declarations(style)
    button, marked, off = rules.get(".finding-review", {}), rules.get(".finding-review.marked", {}), rules.get(".finding-review:disabled", {})
    cell, label = rules.get(".postit-cell", {}), rules.get(".postit-suggest-label", {})
    if not button or number(button.get("min-height")) < 2.75 or "rem" not in button.get("min-height", "") or button.get("font-size") != "1rem":
        return 0
    if button.get("background") != "var(--accent)" or not marked.get("background") or marked.get("background") == button.get("background"):
        return 0
    if off.get("cursor") != "not-allowed" or off.get("border-style") != "dashed" or "opacity" in off:
        return 0
    pad = re.findall(r"([0-9.]+)rem", cell.get("padding-left", "") + " " + cell.get("padding-right", ""))
    if len(pad) != 2 or min(float(x) for x in pad) < 0.6:
        return 0
    return 1 if number(label.get("min-height")) >= 2.45 and "rem" in label.get("min-height", "") and "!important" not in style else 0
'''


RAISED_TAG_CHECK = r'''
def check(style):
    found = re.search(r"[.]raised-tag\s*\{([^}]*)\}", style)
    declarations = [one.strip() for one in found.group(1).split(";") if one.strip()] if found else []
    nowrap = any(re.fullmatch(r"white-space\s*:\s*nowrap", one) for one in declarations)
    return 1 if declarations and nowrap and "!important" not in style else 0
'''


PRINT_CHECK = CSS_ANALYZER + r'''
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    bodies = [body for head, body in css_rules(style) if head == "@media print"]
    if not bodies:
        return 0
    body = bodies[0]
    hidden = re.search(r"[.]bar[^{}]*\{[^{}]*display:\s*none", body)
    shown = re.search(r"details[^{}]*\{[^{}]*display:\s*block", body)
    return 1 if hidden and shown else 0
'''


CONFIRM_STYLE_CHECK = CSS_ANALYZER + r'''
def check(path):
    style = re.search(r"<style>(.*?)</style>", open(path).read(), re.S).group(1)
    rules = css_declarations(style)
    if not rules.get(".postit-confirm") or any("postit-fallback" in selector for selector in rules) or "!important" in style:
        return 0
    bodies = [body for head, body in css_rules(style) if head == "@media print"]
    return 1 if bodies and re.search(r"[.]postit-confirm[^{}]*\{[^{}]*display:\s*none", bodies[0]) else 0
'''


FINDING_CHECK = r'''
def check(style):
    found = re.search(r"(?:^|\n)[.]finding \{([^{}]*)\}", style)
    if not found:
        return 0
    body = found.group(1)
    padding = re.search(r"padding:\s*([^;]+)", body)
    if not padding or padding.group(1).strip() in ("0", "0px", "0rem", "0em"):
        return 0
    return 1 if re.search(r"background:\s*var[(]--surface[)]", body) and re.search(r"border-left:[^;]*var[(]--sev", body) else 0
'''


FINDING_PRE_CHECK = CSS_ANALYZER + r'''
def token(scope, name):
    found = re.search(r"--" + re.escape(name) + r":\s*([^;}]+)", scope)
    return found.group(1).strip() if found else ""

def background(declared):
    found = re.search(r"var\(--([A-Za-z0-9-]+)\)", declared.get("background", ""))
    return found.group(1) if found else ""

def check(path):
    page = open(path).read()
    found = re.search(r"<style>(.*?)</style>", page, re.S)
    if not found:
        return 0
    style = found.group(1)
    rules = css_declarations(style)
    card, block, outer = rules.get(".finding", {}), rules.get(".finding pre", {}), rules.get("pre", {})
    if not card or not block or not outer:
        return 0
    if not ("border" in outer and "border-radius" in outer):
        return 0
    if any(re.search(r"^(none|0)", block[prop]) for prop in ("border", "border-radius") if prop in block):
        return 0
    card_token, block_token = background(card), background(block)
    if not card_token or not block_token or card_token == block_token:
        return 0
    light, _, dark = style.partition("@media (prefers-color-scheme: dark)")
    mine = [token(light, block_token), token(dark, block_token)]
    theirs = [token(light, card_token), token(dark, card_token)]
    return 1 if all(mine) and all(theirs) and mine[0] != theirs[0] and mine[1] != theirs[1] else 0
'''


SCRIPT_CHECK = r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    wanted = ["severityChips", "headerGrid", "diffBlocks"]
    if not js or not all(re.search(r"function " + name + r"\(", js) for name in wanted):
        return 0
    body = block(js, "main")
    return 1 if all(name + "();" in body for name in wanted) else 0
'''


SEVERITY_CHECK = CSS_ANALYZER + r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js or "severityChip(" not in block(js, "decorateTables"):
        return 0
    chip = block(js, "severityChip")
    if not re.search(r"[\"]sev sev-[\"]", chip) or "toLowerCase()" not in chip or "replaceChildren(" not in chip:
        return 0
    style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    effective = {prop for selector, declared in css_declarations(style).items() if ".sev" in [part.strip() for part in selector.split(",")] for prop in declared}
    return 1 if all(prop in effective for prop in ("border-radius", "background", "color")) else 0
'''


PILL_CHECK = CSS_ANALYZER + r'''
def rules(style):
    found = []
    for head, body in css_rules(style):
        if head.startswith("@"):
            continue
        selectors = [sel.strip() for sel in head.split(",")]
        props = [part.split(":", 1)[0].strip() for part in body.split(";") if ":" in part]
        found.append((selectors, props))
    return found

def check(style):
    if "!important" in style:
        return 0
    shared = [props for selectors, props in rules(style) if ".chip" in selectors and ".sev" in selectors]
    if len(shared) != 1:
        return 0
    recipe = set(shared[0])
    if not {"display", "border-radius", "font-weight", "text-transform", "white-space"} <= recipe:
        return 0
    modifiers = {name: [props for selectors, props in rules(style) if selectors == [name]] for name in (".chip", ".sev")}
    if not all(len(alone) == 1 for alone in modifiers.values()):
        return 0
    return 1 if all(set(alone[0]) - recipe for alone in modifiers.values()) else 0
'''


DIFF_CHECK = r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js or js.count("innerHTML") != 1:
        return 0
    painted = block(js, "diffBlocks")
    highlighted = block(js, "highlightCode")
    painter = block(js, "paintDiff")
    if "isFragment(" not in painted or "isFragment(" not in highlighted:
        return 0
    if "mermaid" not in painted:
        return 0
    if "textContent" not in painter or "innerHTML" in painter:
        return 0
    return 1 if "escapeHtml(token.text) + " in js and "</code></pre>" in js else 0
'''


GROUPED_CHECK = r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    script = scripts[-1] if scripts else ""
    grouped = block(script, "grouped")
    calls = [call.strip() for call in re.findall(r"details\(([^()]*)\)", grouped)]
    if not calls or not all(call.split(",")[-1].strip() == "true" for call in calls):
        return 0
    section = block(script, "section")
    if "grouped(heading, nodes)" not in section:
        return 0
    return 1 if "details(rest[0], rest.slice(1), false)" in section else 0
'''


GROUP_COUNT_CHECK = r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    body = block(js, "groupCount")
    join = re.search(r"[\"]group-count[\"],\s*[\"]([^\"]*)[\"][ ]*[+]", body)
    return 1 if join and re.search(r"\S", join.group(1)) and "countFindings(" in body else 0
'''


FINDING_SEP_CHECK = r'''
def block(source, name):
    start = source.index("function " + name + "(")
    depth = 0
    for at in range(source.index("{", start), len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start:at + 1]
    return ""

def split(node):
    parts, depth, current = [], 0, ""
    for char in node:
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())
    return parts

def nodes(body):
    marker = "heading.replaceChildren("
    if marker not in body:
        return []
    inner = body[body.index(marker) + len(marker):]
    depth, at = 1, 0
    while at < len(inner) and depth:
        depth += {"(": 1, ")": -1}.get(inner[at], 0)
        at += 1
    return split(inner[:at - 1]) if depth == 0 else []

def kind(node):
    if not node.startswith("span("):
        return "other"
    if "f-id" in node:
        return "id"
    if "sev sev-" in node:
        return "sev"
    if "f-place" in node:
        return "place"
    if "f-title" in node:
        return "title"
    if re.search(r"span\(.*,\s*\"[^\"]*\S[^\"]*\"\s*\)$", node):
        return "sep"
    return "other"

def check(path):
    page = open(path).read()
    scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
    js = scripts[-1] if scripts else ""
    if not js:
        return 0
    parts = nodes(block(js, "findingBlocks"))
    if len(parts) < 5:
        return 0
    return 1 if [kind(node) for node in parts[:5]] == ["id", "sep", "sev", "sep", "place"] else 0
'''


ORDER_CHECK = r'''
import sys
sys.path.insert(0, sys.argv[2])
import review_render
items_doc = {"items": [
    {"id": name, "severity": tier, "location": "\u2014", "locations": [], "sources": ["code-qa"], "title": name}
    for name, tier in (("B10", "BLOCK"), ("B2", "BLOCK"), ("H3", "HIGH"))
]}
body = review_render.findings_body(review_render.report_order(items_doc), review_render.Places({}, None, "abc123"))
rows = [
    line.split(" | ")[0].lstrip("| ")
    for line in body.split("\n")
    if line.startswith("| ") and not line.startswith("| ID ") and not line.startswith("|---")
]
print(1 if rows == ["B2", "B10", "H3"] else 0)
'''


GROUPS_CHECK = r'''
import sys
sys.path.insert(0, sys.argv[2])
import review_render
def groups(path):
    lines = open(path).read().split("\n")
    at = lines.index("## Findings") + 1
    found = []
    while at < len(lines):
        if lines[at].startswith("## ") or lines[at].startswith("### FYI"):
            break
        if lines[at].startswith("### "):
            found.append(lines[at][4:])
        at += 1
    return found
empty = review_render.findings_block([], review_render.Places({}, None, "abc123"))
print(1 if groups(sys.argv[3]) == ["Convergent", "Code-QA", "Test-review"] and groups(sys.argv[4]) == ["Convergent", "Code-review", "Code-QA", "Test-review"] and empty == "## Findings\nNo findings." else 0)
'''


ONCE_CHECK = r'''
import sys
lines = open(sys.argv[2]).read().split("\n")
at = lines.index("## Findings") + 1
sections, rows = [], []
while at < len(lines):
    line = lines[at]
    if line.startswith("## ") or line.startswith("### FYI"):
        break
    if line.startswith("### "):
        sections.append(line[4:])
    elif line.startswith("| ") and not line.startswith("| ID ") and not line.startswith("|---"):
        rows.append(line.split(" | ")[0].lstrip("| "))
    at += 1
grouped = len(sections) == 4 and lines[lines.index("## Findings") + 1].startswith("### ")
print(1 if grouped and sorted(rows) == sorted(["B1", "H1", "H2", "L1", "L2", "N1", "G1", "G2", "Q1", "Q2", "Q3", "Q4"]) and len(rows) == len(set(rows)) else 0)
'''



# The report render, its widened copy and the page beside it, over the golden round the session built.

def test_the_report_equals_the_golden(rounds):
    """pablo-code-review render: the report equals the golden"""
    assert rounds.report.read_bytes() == GOLDEN.read_bytes(), (
        f"exit {rounds.rendered.code}, report differs from {GOLDEN}, report reads "
        f"{rounds.report.read_text(encoding='utf-8')[:400]!r}"
    )


def test_the_success_line_names_the_report_and_the_verdict(rounds):
    """pablo-code-review render: the success line names the report and the verdict"""
    first = output(rounds.rendered).splitlines()[0]

    assert first == f"code-review: report {rounds.report}; verdict: BLOCK", f"output {output(rounds.rendered)!r}"


def test_the_output_prints_the_path_of_the_html_companion_and_nothing_else(rounds):
    """pablo-code-review render: the output prints the path of the html companion and nothing else"""
    want = f"code-review: report {rounds.report}; verdict: BLOCK\ncode-review: html {rounds.html}"

    assert output(rounds.rendered) == want, f"output {output(rounds.rendered)!r}"
    assert rounds.html.is_file() and rounds.html.stat().st_size > 0, f"html {rounds.html} empty"


def test_show_brings_every_tier_back_and_the_widened_report_equals_its_golden(rounds):
    """pablo-code-review render: --show brings every tier back and the widened report equals its golden"""
    assert rounds.report_all.read_bytes() == GOLDEN_ALL.read_bytes(), (
        f"widened report differs from {GOLDEN_ALL}, report reads "
        f"{rounds.report_all.read_text(encoding='utf-8')[:400]!r}"
    )


def test_an_unknown_show_value_is_an_invocation_error(run, rounds, tmp_path):
    """pablo-code-review render: an unknown --show value is an invocation error"""
    work = tmp_path / "show-bad" / "work"
    shutil.copytree(rounds.work, work)
    result = code_review(run, "render", work, "--show", "veredicto", env=SEED)

    assert result.code == 2, str(result)
    assert output(result).startswith("code-review: --show takes severities"), f"output {output(result)!r}"


# The draft is required for BLOCK, HIGH and MEDIUM, optional for LOW, NIT, GAP and QUESTION and forbidden for FYI: the
# policy table of Severity is the one place that names it, and `item_problems` reads it from there.

def test_the_severity_policy_carries_the_draft_as_required_allowed_and_forbidden():
    """pablo-code-review render: the severity policy carries the draft as required for BLOCK, HIGH and MEDIUM, allowed for LOW, NIT, GAP and QUESTION and forbidden for FYI"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); from report_parsers import Severity; '
        'print("|".join(s.name + ":" + str(s.draft_required) + ":" + str(getattr(s, "draft_allowed", None)) '
        "for s in Severity))",
        SCRIPTS,
    )

    assert got == (
        "BLOCK:True:True|HIGH:True:True|MEDIUM:True:True|LOW:False:True|NIT:False:True|GAP:False:True"
        "|QUESTION:False:True|FYI:False:False"
    ), f"got {got!r}"


def test_a_draft_on_a_fyi_item_is_rejected_by_the_item_rules_themselves():
    """pablo-code-review render: a draft on a FYI item is rejected by the item rules themselves"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; '
        'item = {"id": "F1", "severity": "FYI", "locations": []}; '
        'entry = {"explanation": "one line", "example": None, "fix": None, '
        '"draft": "Ask for the changelog entry here.", "existing_comment": None, "no_match_reason": None}; '
        'print("|".join(review_render.item_problems("F1", entry, item, None)))',
        SCRIPTS,
    )

    assert got == "interpretation.json: items.F1.draft: must be null for FYI", f"got {got!r}"


# The login that already raised the comment of each item, by item id: the one of the author the comments.json holds for the
# comment the item points at, null when that comment carries no author, nothing on a round that admits no posting or holds
# no comments.

def test_the_page_learns_who_raised_the_comment_of_each_item_already_raised(rounds):
    """pablo-code-review render: the page learns who raised the comment of each item already raised: the login of its author, null when the comment has none, and nothing on a round that admits no posting or holds no comments"""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    manifest = document(rounds.base / "manifest.json")
    items_doc = document(rounds.base / "items.json")
    interpretation = document(rounds.base / "interpretation.json")
    comments = document(rounds.base / "comments.json")
    got = [json.dumps(review_render.raised_by(manifest, items_doc, interpretation, comments), sort_keys=True)]
    anonymous = json.loads(json.dumps(comments))
    for comment in anonymous["comments"]:
        comment["author"] = None
    got.append(json.dumps(review_render.raised_by(manifest, items_doc, interpretation, anonymous), sort_keys=True))
    rng = {**manifest, "target": {**manifest["target"], "kind": "range"}}
    got.append(json.dumps(review_render.raised_by(rng, items_doc, interpretation, comments), sort_keys=True))
    got.append(json.dumps(review_render.raised_by(manifest, items_doc, interpretation, None), sort_keys=True))

    assert "\n".join(got) == '{"H2": "jdoe"}\n{"H2": null}\n{}\n{}', f"got {got!r}"


def test_the_docstring_of_render_html_says_the_page_posts_the_checked_comments_through_serve():
    """pablo-code-review render: the docstring of render_html says the page posts the checked comments through serve, and names no clipboard"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; '
        'text = (review_render.render_html.__doc__ or "").lower(); '
        'print(1 if "post" in text and "serve" in text and "clipboard" not in text else 0)',
        SCRIPTS,
    )

    assert got == "1", "the docstring of render_html does not say the page posts, does not name serve, or still names the clipboard"


# The divider: one `---` between consecutive finding blocks of the Explanation, none before the first or after the last.

def test_the_default_report_has_one_divider_between_findings(rounds):
    """pablo-code-review render: the default report has one divider between findings, none before the first or after the last"""
    got = check(DIVIDER_CHECK + "\nprint(check(sys.argv[2]))", rounds.report)

    assert got == "1", f"divider count or position wrong in {rounds.report}"


def test_the_widened_report_has_one_divider_between_findings(rounds):
    """pablo-code-review render: the widened report has one divider between findings, none before the first or after the last"""
    got = check(DIVIDER_CHECK + "\nprint(check(sys.argv[2]))", rounds.report_all)

    assert got == "1", f"divider count or position wrong in {rounds.report_all}"


def test_the_front_matter_of_a_report_with_dividers_still_reads_back(rounds):
    """pablo-code-review render: the front matter of a report with dividers still reads back"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_model; '
        'd = review_model.read_front_matter(open(sys.argv[3]).read()); '
        'print(1 if d["round"] == 1 and d["head_sha"].startswith("0123456") else 0)',
        SCRIPTS,
        rounds.report_all,
    )

    assert got == "1", f"front matter unreadable in {rounds.report_all}"


# The html companion: it carries every tier, whatever the .md shows, and embeds the report text without its front matter.

def test_the_html_payload_is_the_widened_report_minus_its_front_matter_and_equals_the_golden_of_every_tier(rounds):
    """pablo-code-review render: the html payload is the widened report minus its front matter, and equals the golden of every tier"""
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\nprint(1 if a == without_front(sys.argv[3]) and a is not None '
        'and a.startswith("# Verdict: BLOCK (") else 0)',
        rounds.html,
        GOLDEN_ALL,
    )

    assert got == "1", "payload differs"


def test_the_detail_of_h2_says_it_was_raised_from_medium(rounds):
    """pablo-code-review render: the detail of H2 says it was raised from MEDIUM, directly under its heading and sources"""
    section = detail_of("H2", rounds.report)
    converged = [line for line in lines_of(rounds.report) if line.startswith("Converged:")]

    assert section[:4] == [
        "### H2 HIGH order.ts:12: The catch block returns an empty total",
        "Sources: code-qa F2 (LOW); code-reviewer F2 (MEDIUM)",
        f"Locations: [order.ts:10-14]({BLOB}/src/order.ts#L10-L14), [order.ts:12]({BLOB}/src/order.ts#L12)",
        "Converged: raised from MEDIUM",
    ], f"H2 section {section[:8]}"
    assert len(converged) == 1, f"converged lines {converged}"


def test_the_detail_of_b1_has_no_converged_line(rounds):
    """pablo-code-review render: the detail of B1 has no Converged line"""
    section = detail_of("B1", rounds.report)

    assert section, "the report carries no B1 section"
    assert not any("Converged:" in line for line in section), f"B1 section {section[:6]}"


def test_the_html_payload_carries_the_converged_line_of_h2_and_of_no_other_item(rounds):
    """pablo-code-review render: the html payload carries the Converged line of H2 and of no other item"""
    got = check(
        HTML_PAYLOAD
        + '\na = payload(sys.argv[2])\nprint(1 if a is not None and a.count("Converged: raised from MEDIUM") == 1 '
        'and a.count("Converged:") == 1 else 0)',
        rounds.html,
    )

    assert got == "1", "payload lost or repeated the Converged line"


def test_the_html_carries_tiers_the_default_md_leaves_out(rounds):
    """pablo-code-review render: the html carries tiers the default .md leaves out"""
    assert any(line.startswith("### L1 LOW") for line in lines_of(rounds.html)), "html lacks the LOW item"


def test_the_default_md_still_hides_the_tiers_the_html_carries(rounds):
    """pablo-code-review render: the default .md still hides the tiers the html carries"""
    report = lines_of(rounds.report)

    assert "## Not shown" in report, f"no Not shown section in {rounds.report}"
    assert not any(line.startswith("### L1 LOW") for line in report), "the default .md carries the LOW item"


def test_the_html_pins_marked_and_mermaid_to_exact_versions_on_jsdelivr(rounds):
    """pablo-code-review render: the html pins marked and mermaid to exact versions on jsdelivr"""
    page = rounds.html.read_text(encoding="utf-8")
    lines = page.splitlines()
    hits = [
        line
        for line in lines
        if re.search(r'src="https://cdn.jsdelivr.net/npm/(marked|mermaid)@', line)
    ]

    assert re.search(r'src="https://cdn.jsdelivr.net/npm/marked@[0-9][0-9.]*/lib/marked.umd.min.js"', page), (
        "marked is not pinned"
    )
    assert re.search(r'src="https://cdn.jsdelivr.net/npm/mermaid@[0-9][0-9.]*/dist/mermaid.min.js"', page), (
        "mermaid is not pinned"
    )
    assert len(hits) == 2, f"scripts loaded: {hits}"
    assert not re.search(r"@(latest|next|[0-9]+)/", page), "an unpinned version is loaded"


def test_the_html_pins_the_versions_the_renderer_records(rounds):
    """pablo-code-review render: the html pins the versions the renderer records"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render as r; page = open(sys.argv[3]).read(); '
        'print(1 if "marked@" + r.MARKED_VERSION + "/" in page and "mermaid@" + r.MERMAID_VERSION + "/" in page '
        'and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", r.MARKED_VERSION) '
        'and re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", r.MERMAID_VERSION) else 0)',
        SCRIPTS,
        rounds.html,
    )

    assert got == "1", "version mismatch"


def test_the_html_page_structure(rounds):
    """pablo-code-review render: the html page structure: noscript fallback, mermaid initialised without autostart, collapsible findings and expand/collapse buttons"""
    lines = lines_of(rounds.html)
    page = "\n".join(lines)

    assert len([line for line in lines if "<noscript><pre>" in line]) == 1, "no noscript fallback"
    for needle in (
        "startOnLoad: false",
        "mermaid.run(",
        'document.createElement("details")',
        "Expand all",
        "Collapse all",
        "prefers-color-scheme: dark",
        'querySelectorAll("#out > details")',
    ):
        assert needle in page, f"structure string missing: {needle}"
    assert len([line for line in lines if 'createElement("details")' in line]) == 1, "details created more than once"
    assert "OPEN_FINDING" not in page, "the page still carries OPEN_FINDING"


def test_the_style_layer_rules_the_vertical_rhythm_of_its_headings_and_blocks_without_important(rounds):
    """pablo-code-review render: the style layer rules the vertical rhythm of h1, h2, h3, p and ul, ol, without !important"""
    got = check(STYLE_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "a heading keeps its inherited line-height or a block keeps a zero margin"


# typebase.css@0.5.1 declares `table td, table th` and `ul li, ol li`, two elements each, which outranks a rule of one
# element whatever its position: the layer of the page has to declare its cells and its list items over the same two
# elements.

def test_the_style_layer_outranks_typebase_on_the_cells(rounds):
    """pablo-code-review render: the style layer outranks typebase on the cells: the padding and the line-height of td and th stand, without !important"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); '
        'print(check(review_render.HTML_STYLE, "table td", [("padding", ".3rem .6rem"), ("line-height", "1.45")]) '
        'and check(review_render.HTML_STYLE, "table th", [("padding", ".3rem .6rem"), ("line-height", "1.45")]))',
        SCRIPTS,
        CASCADE_CHECK,
    )

    assert got == "1", "a cell rule of one element loses to typebase's table td, or the padding or the line-height of the cells changed"


def test_the_style_layer_outranks_typebase_on_the_list_items(rounds):
    """pablo-code-review render: the style layer outranks typebase on the list items: the line-height of ul li and ol li stands, without !important"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); '
        'print(check(review_render.HTML_STYLE, "ul li", [("line-height", "1.55")]) '
        'and check(review_render.HTML_STYLE, "ol li", [("line-height", "1.55")]))',
        SCRIPTS,
        CASCADE_CHECK,
    )

    assert got == "1", "a list item rule of one element loses to typebase's ul li, or the line-height of the items changed"


# The design tokens of the report: one colour per severity, in the light scheme and in the dark one.

def test_the_page_style_declares_the_eight_severity_tokens_in_root_and_in_the_dark_block(rounds):
    """pablo-code-review render: the page style declares the eight severity tokens in :root and in the dark block"""
    got = check(TOKEN_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "a severity token is missing from :root or from the dark block"


def test_the_page_style_pins_the_table_head_alternates_the_rows_and_answers_the_row_hover(rounds):
    """pablo-code-review render: the page style pins the table head, alternates the rows and answers the row hover"""
    got = check(TABLE_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "thead th is not sticky or the rows neither alternate nor answer the pointer"


# The cells that break a row in two: the sources and the location of a finding never wrap, and the title takes what is
# left.

def test_the_style_layer_declares_white_space_nowrap_for_the_sources_and_the_location_cells():
    """pablo-code-review render: the style layer declares white-space: nowrap for the sources and the location cells"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        NOWRAP_CHECK,
    )

    assert got == "1", "the sources or the location cell still wraps"


# Every checkbox of the page is drawn by the sheet: appearance none, a box of the --box token (1.6rem), a thick border in
# the foreground token, a tick drawn with a pseudo-element and no image, a filled accent when checked, a focus ring, a
# hover, and a disabled state that stays legible (opacity not below .55, dashed border, not-allowed cursor). Both schemes
# carry the tokens.

def test_the_style_layer_draws_every_checkbox_of_the_page_with_its_own_css():
    """pablo-code-review render: the style layer draws every checkbox of the page with its own CSS: appearance none, the box token, a thick border, a drawn tick, a checked, focus, hover and legible disabled state, in both schemes and without an image or !important"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        POSTIT_BOX_CHECK,
    )

    assert got == "1", (
        "a checkbox rule misses appearance none, the --box size, the thick border, the CSS tick, the checked fill, "
        "the focus ring, the hover, or the disabled opacity/dashed/not-allowed, or the sheet carries an image or !important"
    )


# The box of an item the payload left out stays in its row, so the rows read alike: it is dashed and dimmed without going
# below .55, which keeps it legible, and it tells the pointer it takes no click.

def test_the_style_layer_dashes_and_dims_the_box_of_an_item_the_payload_left_out():
    """pablo-code-review render: the style layer dashes and dims the box of an item the payload left out without losing legibility and tells the pointer so, without !important"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        POSTIT_OFF_CHECK,
    )

    assert got == "1", (
        "the box of an item the payload left out is dimmer than .55, is not dashed, or looks like one that can be "
        "posted, or the layer reaches for !important"
    )


# The review button of the finding modal is large and prominent in both states, and a disabled one stays legible without
# opacity; the hit area of a box is 44px where the layout allows (the cell and the suggestion label carry the padding).

def test_the_style_layer_makes_the_review_button_large_and_gives_the_post_cell_a_hit_area():
    """pablo-code-review render: the style layer makes the review button large in both states, legible when disabled, and gives the post cell and the suggestion label a 44px hit area"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        REVIEW_BUTTON_STYLE_CHECK,
    )

    assert got == "1", (
        "the review button is small, has no marked state, fades to illegible when disabled, or the post cell and the "
        "suggestion label offer less than 44px"
    )


def test_the_style_layer_carries_a_rule_for_the_raised_tag_with_a_body_that_keeps_it_on_one_line():
    """pablo-code-review render: the style layer carries a rule for the raised tag with a body that keeps it on one line, without !important"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        RAISED_TAG_CHECK,
    )

    assert got == "1", (
        "the sheet has no .raised-tag rule, its body is empty or keeps the tag from staying on one line, or the layer "
        "reaches for !important"
    )


# The printed page: the sticky bar is noise on paper and every section goes out open.

def test_the_page_style_carries_a_print_block_that_hides_the_bar_and_opens_the_details(rounds):
    """pablo-code-review render: the page style carries a print block that hides the bar and opens the details"""
    got = check(PRINT_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "no print block, or it keeps the bar or a closed section"


# The confirm dialog of the posting has a rule of its own and the print block hides it like the bar; the field of the old
# copy fallback has no rule left.

def test_the_page_style_gives_the_confirm_dialog_a_rule_and_hides_it_in_the_print_block(rounds):
    """pablo-code-review render: the page style gives the confirm dialog a rule, hides it in the print block and carries no fallback field rule"""
    got = check(CONFIRM_STYLE_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", (
        "the style has no .postit-confirm rule, still has .postit-fallback or !important, or the print block keeps the "
        "dialog"
    )


# The explanation of an item reads as a block: a surface, a padding and the left edge of its severity, not bare text beside
# an edge.

def test_the_style_layer_paints_the_explanation_of_an_item_as_a_block():
    """pablo-code-review render: the style layer paints the explanation of an item as a block with a surface, a padding and its left edge"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        FINDING_CHECK,
    )

    assert got == "1", "the explanation keeps a bare left edge, with no surface or no padding"


# The code of a block inside an explanation reads as its own surface, apart from the card, and keeps its border and its
# radius.

def test_the_code_block_inside_an_explanation_carries_its_own_surface(rounds):
    """pablo-code-review render: the code block inside an explanation carries its own surface, apart from the card, in the light scheme and in the dark one"""
    got = check(FINDING_PRE_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", (
        "a block of code inside an explanation carries no background rule of its own, or it does not contrast with the "
        "card in one scheme"
    )


# The script of the page: the three decorations the report needs, and main() runs each of them.

def test_the_page_script_adds_the_severity_chips_the_header_grid_and_the_diff_colouring(rounds):
    """pablo-code-review render: the page script adds the severity chips, the header grid and the diff colouring, and main runs all three"""
    got = check(SCRIPT_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "a decoration is missing from the script or main never runs it"


# The severity of a row is the datum the report is read for: its own chip per level, painted as a pill, not bold text in a
# cell.

def test_the_script_emits_the_severity_of_a_row_as_its_chip_per_level(rounds):
    """pablo-code-review render: the script emits the severity of a row as its chip per level and the layer paints it with a radius, a background and its colour"""
    got = check(SEVERITY_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", (
        "the severity is still text in the cell, or the chip of a level carries no radius, background or colour"
    )


# The chip of the header and the severity of a row are the same pill: one rule carries what the two have in common and
# each keeps a modifier of its own, so the radius, the weight and the casing of a pill are written once.

def test_the_chip_of_the_header_and_the_severity_of_a_row_share_one_pill_rule_and_keep_a_modifier_each():
    """pablo-code-review render: the chip of the header and the severity of a row share one pill rule and keep a modifier each"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; exec(sys.argv[3]); print(check(review_render.HTML_STYLE))',
        SCRIPTS,
        PILL_CHECK,
    )

    assert got == "1", "a pill keeps its own copy of the shared recipe, or the two share no rule at all"


def test_the_module_docstring_names_the_selection_of_the_postit_beside_the_interpretation_and_the_mermaid_block():
    """pablo-code-review render: the module docstring names the selection of the postit beside the interpretation and the mermaid block"""
    got = check(
        'sys.path.insert(0, sys.argv[2]); import review_render; text = (review_render.__doc__ or "").lower(); '
        'print(1 if all(word in text for word in ("interpretation.json", "mermaid", "selection")) else 0)',
        SCRIPTS,
    )

    assert got == "1", "the module docstring still promises only the interpretation.json and the mermaid block"


# The colouring of a diff fragment: it reads the markers of a fragment, never a fix block, and it writes text, never
# markup.

def test_the_diff_colouring_reads_fragments_alone_and_writes_text(rounds):
    """pablo-code-review render: the diff colouring reads fragments alone, leaves the fix blocks to the highlighter and writes text"""
    got = check(DIFF_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "the colouring reaches a block that is no fragment, or it writes markup"


# The Findings groups of the page open with the page; the other sections keep the state they had.

def test_the_findings_groups_of_the_page_open_with_the_page_and_the_other_sections_keep_theirs(rounds):
    """pablo-code-review render: the Findings groups of the page open with the page and the other sections keep theirs"""
    got = check(GROUPED_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "a Findings group is emitted closed or another section changed its state"


# The count of a group reads apart from its label: a separator sits between the two, so no engine ever glues them.

def test_the_summary_of_a_group_separates_its_label_from_its_count(rounds):
    """pablo-code-review render: the summary of a group separates its label from its count"""
    got = check(GROUP_COUNT_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "the count of a group is appended with no separator before it"


# The metadata line of an explanation reads as three data: a separator sits between the id, the severity and the place.

def test_the_metadata_line_of_an_explanation_separates_the_id_the_severity_and_the_place(rounds):
    """pablo-code-review render: the metadata line of an explanation separates the id, the severity and the place"""
    got = check(FINDING_SEP_CHECK + "\nprint(check(sys.argv[2]))", rounds.html)

    assert got == "1", "the id, the severity and the place of an explanation are emitted with no separator between them"


# --show adds to the tier already shown: asking for LOW never drops the default tier.

def test_show_adds_the_tier_it_names_and_keeps_the_one_shown(rounds):
    """pablo-code-review render: --show adds the tier it names and keeps the one shown"""
    report = lines_of(rounds.low_report)

    assert rounds.lowed.code == 0, str(rounds.lowed)
    assert "### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice" in report, (
        f"the default tier is gone, output {output(rounds.lowed)!r}"
    )
    assert "### L1 LOW order.ts:15: Branch a | b can be one lookup" in report, "the named tier is missing"
    assert "### N1 NIT new-util.ts:3: Rename tmp to roundedCents" not in report, "a tier nobody asked for is shown"


# A diff byte outside UTF-8 survives the render: it is read as surrogateescape, like prepare wrote it.

def test_a_byte_outside_utf8_in_the_diff_does_not_stop_the_report(run, rounds, tmp_path):
    """pablo-code-review render: a byte outside UTF-8 in the diff does not stop the report"""
    directory = tmp_path / "golden-bytes"
    work = directory / "work"
    shutil.copytree(rounds.work, work)
    with (work / "diff.patch").open("ab") as handle:
        handle.write(b"\xff\n")
    result = code_review(run, "render", work, env=SEED)

    assert result.code == 0, str(result)
    assert (directory / f"{ROUND}.md").is_file(), f"no report written, output {output(result)!r}"


def test_two_full_runs_are_byte_identical(run, tmp_path):
    """pablo-code-review render: two full runs are byte-identical"""
    reports = []
    for seed in ("1", "2"):
        directory = tmp_path / f"golden-{seed}"
        result, _ = pipeline(run, directory, seed)
        assert result.code == 0, str(result)
        reports.append(directory / f"{ROUND}.md")
    first, second = (path.read_bytes() for path in reports)

    assert first == second, f"reports differ under seeds 1 and 2: {first[:400]!r} / {second[:400]!r}"


# Both reports name the three reviewers with their verdicts, in one fixed order.
AGENTS_LINE = "- Agents: code-reviewer NEEDS WORK, code-qa BLOCK, tests-reviewer BLOCK"


def test_the_report_names_the_three_reviewers_with_their_verdicts_in_one_fixed_order(rounds):
    """pablo-code-review render: the report names the three reviewers with their verdicts, in one fixed order"""
    got = [line for line in lines_of(rounds.report) if line.startswith("- Agents")]

    assert AGENTS_LINE in lines_of(rounds.report), f"report: {got[:3]}"
    assert AGENTS_LINE in lines_of(GOLDEN_FINDINGS), f"findings: {lines_of(GOLDEN_FINDINGS)[:3]}"


def with_test_rows(run, rounds, tmp_path, name="test-rows"):
    """A copy of the golden work dir whose items.json carries one tests-reviewer test row and one gap, run through findings; returns the result and the findings file."""
    directory = tmp_path / name
    work = directory / "work"
    shutil.copytree(rounds.work, work)
    path = work / "items.json"
    doc = document(path)

    def member(key, ref, agent_severity, severity, title, location, fields):
        return {
            "agent_severity": agent_severity,
            "demoted_from": None,
            "fields": fields,
            "key": key,
            "locations": [location],
            "ref": ref,
            "severity": severity,
            "source": "tests-reviewer",
            "title": title,
        }

    gap_at = {"end": 12, "path": "src/order.ts", "start": 12}
    row_at = {"end": 14, "path": "tests/checkout.spec.ts", "start": 14}
    gap_title = "a discount above the subtotal \u2192 a total of zero (boundary)"
    row_title = "the total of a two-currency cart (MUTABLE)"
    doc["items"] += [
        {
            "demoted_from": None,
            "id": "G3",
            "location": "src/order.ts:12",
            "locations": [gap_at],
            "merge_reason": None,
            "members": [member("tr.G1", "gap 1", "HIGH", "GAP", gap_title, gap_at, [["Tier", "HIGH"]])],
            "severity": "GAP",
            "sources": ["tests-reviewer"],
            "title": gap_title,
        },
        {
            "demoted_from": None,
            "id": "F3",
            "location": "\u2014",
            "locations": [],
            "merge_reason": None,
            "members": [
                member(
                    "tr.T1",
                    "test row 1",
                    "MUTABLE",
                    "FYI",
                    row_title,
                    row_at,
                    [
                        [
                            "Mutation",
                            "src/order.ts:12: `total -= discount` \u2192 `total -= 0` \u2192 no assertion of the suite fails",
                        ],
                        ["Assertion", 'expect(total(items, "USD")).toBe(20) fails'],
                    ],
                )
            ],
            "severity": "FYI",
            "sources": ["tests-reviewer"],
            "title": row_title,
        },
    ]
    doc["counts"]["GAP"] += 1
    doc["counts"]["FYI"] += 1
    path.write_text(json.dumps(doc, indent=2, sort_keys=True), encoding="utf-8")
    return code_review(run, "findings", work), directory / f"{ROUND}-findings.md"


def test_a_tests_reviewer_test_row_is_an_fyi_item_titled_with_its_name_and_its_verdict(run, rounds, tmp_path):
    """pablo-code-review findings: a tests-reviewer test row is an FYI item titled with its name and its verdict"""
    result, found = with_test_rows(run, rounds, tmp_path)

    assert result.code == 0, str(result)
    assert "| F3 | \u2014 | tests-reviewer | the total of a two-currency cart (MUTABLE) |" in lines_of(found), (
        f"matches: {[line for line in lines_of(found) if 'F3' in line][:3]}"
    )


def test_a_tests_reviewer_gap_is_a_gap_item_that_prints_its_severity_and_its_tier(run, rounds, tmp_path):
    """pablo-code-review findings: a tests-reviewer gap is a GAP item that prints its severity and its tier"""
    result, found = with_test_rows(run, rounds, tmp_path)
    lines = lines_of(found)

    assert result.code == 0, str(result)
    assert "### G3 GAP order.ts:12: a discount above the subtotal \u2192 a total of zero (boundary)" in lines, (
        f"matches: {[line for line in lines if 'G3' in line or '- Tier' in line][:5]}"
    )
    assert "- Tier: HIGH" in lines, f"matches: {[line for line in lines if 'G3' in line or '- Tier' in line][:5]}"


# The published report and the page, row by row.

def test_a_pipe_in_a_table_cell_is_escaped(rounds):
    """pablo-code-review render: a pipe in a table cell is escaped"""
    want = f"| L1 | LOW | [order.ts:15]({BLOB}/src/order.ts#L15) | code-reviewer | Branch a \\| b can be one lookup |"

    assert want in lines_of(rounds.report_all), f"line missing: {[line for line in lines_of(rounds.report_all) if 'L1' in line][:3]}"


def test_a_demoted_item_prints_the_outside_the_diff_line(rounds):
    """pablo-code-review render: a demoted item prints the outside-the-diff line"""
    assert "Outside the diff: reported as HIGH" in lines_of(rounds.report_all), "line missing"


def test_a_draft_with_a_code_block_renders_as_a_quoted_fenced_block(rounds):
    """pablo-code-review render: a draft with a code block renders as a quoted fenced block"""
    lines = lines_of(rounds.report_all)

    assert lines.count("> ```ts") == 1, f"quoted fence count {lines.count('> ```ts')}"
    for want in (
        "> function retry(count: number): number {",
        "> ```",
        "> Draft comment: Maybe pass the retry count in as a parameter instead of reading the module variable?",
    ):
        assert want in lines, f"block missing: {want}"


def test_the_fragment_of_the_diff_sits_under_the_item_title(rounds):
    """pablo-code-review render: the fragment of the diff sits under the item title"""
    lines = lines_of(rounds.report)

    for want in ("```ts", "+    if (receipt.ok) return receipt;", "   return failed(order);"):
        assert want in lines, f"fragment missing: {want}"


def test_the_suggested_fix_sits_under_the_example(rounds):
    """pablo-code-review render: the suggested fix sits under the example"""
    lines = lines_of(rounds.report)

    assert lines.count("Suggested fix:") == 5, f"fix blocks {lines.count('Suggested fix:')}"
    assert "const requestId = idempotencyKey(order.id);" in lines, "fix block missing"


def section_between(path, first, second):
    """The lines of the file at `path` from the line starting with `first` through the line starting with `second`."""
    lines = lines_of(path)
    start = next(number for number, line in enumerate(lines) if line.startswith(first))
    end = next(number for number, line in enumerate(lines) if number > start and line.startswith(second))
    return lines[start : end + 1]


def test_an_item_whose_location_is_outside_the_diff_carries_no_fragment(rounds):
    """pablo-code-review render: an item whose location is outside the diff carries no fragment"""
    section = section_between(rounds.report_all, "### Q3 QUESTION", "### Q4 QUESTION")

    assert section.count("```") == 0, f"fragment present: {section}"


def test_the_default_tiers_leave_the_lower_ones_out_and_name_them_at_the_end(rounds):
    """pablo-code-review render: the default tiers leave the lower ones out and name them at the end"""
    lines = lines_of(rounds.report)

    assert lines.count("### B1 BLOCK pay.ts:30-32: a retry after a gateway timeout charges the card twice") == 1, (
        "the BLOCK row is missing or repeated"
    )
    assert "### L1 LOW order.ts:15: Branch a | b can be one lookup" not in lines, "the LOW row is shown"
    for want in (
        "## Not shown",
        '- LOW: 2 items (L1, L2); ask "show the LOW items"',
        '- NIT: 1 item (N1); ask "show the NIT items"',
        '- QUESTION: 4 items (Q1, Q2, Q3, Q4); ask "show the QUESTION items"',
    ):
        assert want in lines, f"tier filter did not hold: {want}"


def test_the_machine_half_of_the_round_is_written_beside_the_report(rounds):
    """pablo-code-review render: the machine half of the round is written beside the report"""
    items = rounds.report.with_name(f"{ROUND}.items.json")
    lines = lines_of(rounds.report)

    assert items.is_file(), f"machinery file missing, out dir holds {sorted(entry.name for entry in rounds.gold.iterdir())}"
    assert len(document(items)["items"]) == 12, f"items {len(document(items)['items'])}"
    assert not any(line.startswith("items: ") for line in lines), "the header still carries the items"


def test_the_published_report_carries_the_synthesis_not_the_fields_of_each_agent(rounds):
    """pablo-code-review render: the published report carries the synthesis, not the fields of each agent"""
    lines = lines_of(rounds.report)

    assert "**code-qa F1**" not in lines, "member fields present"
    assert not any(line.startswith("- Failure scenario: ") for line in lines), "member fields present"


def test_the_mechanical_report_still_carries_the_fields_of_each_agent():
    """pablo-code-review findings: the mechanical report still carries the fields of each agent"""
    assert "**code-qa F1**" in lines_of(GOLDEN_FINDINGS), "member fields missing"


def test_a_node_shows_the_file_name_when_no_other_file_shares_it():
    """pablo-code-review render: a node shows the file name when no other file shares it"""
    got = render_expr('review_render.short_paths(["a/b/c.ts", "a/d.ts"])')

    assert got == "{'a/b/c.ts': 'c.ts', 'a/d.ts': 'd.ts'}", f"got {got!r}"


def test_a_node_shows_its_directory_when_two_files_share_the_file_name():
    """pablo-code-review render: a node shows its directory when two files share the file name"""
    got = render_expr('review_render.short_paths(["x/i.md", "y/i.md"])')

    assert got == "{'x/i.md': 'x/i.md', 'y/i.md': 'y/i.md'}", f"got {got!r}"


def test_a_node_text_longer_than_the_budget_drops_the_ids():
    """pablo-code-review render: a node text longer than the budget drops the ids"""
    got = render_expr('review_render.node_text("f.py", "x" * 70, ["H1"])')

    assert got == "f.py: " + "x" * 70, f"got {got!r}"


def test_a_node_text_longer_than_the_budget_is_cut_with_an_ellipsis():
    """pablo-code-review render: a node text longer than the budget is cut with an ellipsis"""
    got = render_expr('review_render.node_text("f.py", "y" * 90, [])')

    assert got == "f.py: " + "y" * 71 + "...", f"got {got!r}"


def test_no_node_line_of_the_golden_exceeds_the_budget(rounds):
    """pablo-code-review render: no node line of the golden exceeds the budget"""
    lines = lines_of(rounds.report)
    start = lines.index("```mermaid")
    block = lines[start:]
    for number, line in enumerate(block):
        if line == "```" and number:
            block = block[: number + 1]
            break
    wide = [line for line in block if len(line) > 84]

    assert wide == [], f"node lines too wide: {wide}"


# --add brings one tier into a report already delivered and writes only what it brings.

def test_add_writes_only_the_tier_it_brings_and_the_updated_not_shown_list(rounds):
    """pablo-code-review render: --add writes only the tier it brings and the updated Not shown list"""
    lines = lines_of(rounds.report_add)
    text = "\n".join(lines)

    assert rounds.added.code == 0, str(rounds.added)
    assert "## Added: QUESTION" in lines, f"no Added section, output {output(rounds.added)!r}"
    assert f"| Q1 | QUESTION | [new-util.ts:5]({BLOB}/src/new-util.ts#L5) | " in text, "the QUESTION row is missing"
    assert not any(line.startswith("| B1 |") for line in lines), "a row of another tier is carried"
    assert "## Not shown" in lines, "the Not shown section is missing"
    assert '- NIT: 1 item (N1); ask "show the NIT items"' in lines, "the Not shown list is not updated"


def test_add_leaves_the_report_itself_carrying_the_tier_it_brought(rounds):
    """pablo-code-review render: --add leaves the report itself carrying the tier it brought"""
    want = (
        "### Q1 QUESTION new-util.ts:5: Does roundCents run for a 25.005 input? Impact: a one cent difference in totals "
        "- read the ticket section on rounding"
    )

    assert rounds.added.code == 0, str(rounds.added)
    assert want in lines_of(rounds.add_dir / f"{ROUND}.md"), "the widened report is missing the tier"


def test_show_and_add_together_are_refused(run, rounds, tmp_path):
    """pablo-code-review render: --show and --add together are refused"""
    work = tmp_path / "both" / "work"
    shutil.copytree(rounds.add_dir / "work", work)
    result = code_review(run, "render", work, "--show", "low", "--add", "question", env=SEED)

    assert result.code == 2, str(result)
    assert output(result).startswith("code-review: --show and --add"), f"output {output(result)!r}"


def test_a_report_that_shows_every_tier_carries_no_not_shown_section(rounds):
    """pablo-code-review render: a report that shows every tier carries no Not shown section"""
    assert "## Not shown" not in lines_of(rounds.report_all), "section present"


def test_the_already_raised_line_carries_author_link_and_status(rounds):
    """pablo-code-review render: the already-raised line carries author, link and status"""
    want = "Already raised by jdoe (https://git.example.test/acme/widget/pull/12#discussion_r9001, resolved)"

    assert want in lines_of(rounds.report), "line missing"


def test_no_working_tree_line_when_the_worktree_is_at_the_reviewed_head(rounds):
    """pablo-code-review render: no working tree line when the worktree is at the reviewed head"""
    assert rounds.report.is_file(), "no report"
    assert not any(line.startswith("- Working tree") for line in lines_of(rounds.report)), "line present"


# The published report groups its rows: a section per source, Convergent for the items more than one agent marked.

def test_a_finding_lands_in_the_section_of_its_single_source(rounds):
    """pablo-code-review render: a finding lands in the section of its single source, Convergent with two or three sources, and keeps its raw source otherwise"""
    got = render_expr(
        '",".join(review_render.report_section({"sources": sources}) for sources in '
        '(["code-reviewer"], ["code-qa"], ["tests-reviewer"], ["code-qa", "code-reviewer"], '
        '["code-qa", "code-reviewer", "tests-reviewer"], ["security-scanner"]))'
    )

    assert got == "Code-review,Code-QA,Test-review,Convergent,Convergent,security-scanner", f"got {got!r}"


# A section lists its rows by severity and then by the number of the id: B2 comes before B10.

def test_inside_a_section_the_rows_follow_severity_and_then_the_number_of_the_id():
    """pablo-code-review render: inside a section the rows follow severity and then the number of the id, so B2 comes before B10"""
    got = check(ORDER_CHECK, SCRIPTS)

    assert got == "1", "rows out of order"


# A section with no row is left out, and a round with no finding keeps its heading and its line.

def test_a_section_with_no_row_of_a_shown_tier_is_left_out(rounds):
    """pablo-code-review render: a section with no row of a shown tier is left out, and a round with no finding keeps the heading and No findings."""
    got = check(GROUPS_CHECK, SCRIPTS, rounds.report, rounds.report_all)

    assert got == "1", "sections differ from the tiers the report shows"


def test_add_writes_only_the_sections_of_the_tiers_it_brings_and_no_findings_heading(rounds):
    """pablo-code-review render: --add writes only the sections of the tiers it brings and no Findings heading"""
    lines = lines_of(rounds.report_add)

    assert rounds.report_add.is_file(), f"no added report in {sorted(entry.name for entry in rounds.add_dir.iterdir())}"
    assert not any(line.startswith("## Findings") for line in lines), "the added report carries a Findings heading"
    assert "### Convergent" not in lines, "the added report carries a Convergent section"
    for heading in ("### Code-review", "### Code-QA", "### Test-review"):
        assert lines.count(heading) == 1, f"sections: {[line for line in lines if line.startswith(('## ', '### '))][:6]}"


def det_evidence(tmp_path):
    """An evidence document whose single class B finding cites the changed line src/pay.ts:44."""
    doc = document(FIXTURES / "checks" / "evidence-style-rules.json")
    doc["findings"] = [
        {
            "id": "det.F1",
            "rule": "style.cognitive",
            "class": "B",
            "path": "src/pay.ts",
            "line": 44,
            "value": 9,
            "threshold": None,
            "detail": "refund nests eight branches",
        }
    ]
    path = tmp_path / "evidence-class-b.json"
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


DET_ENTRY = {
    "explanation": "refund nests eight branches in one function, so a change to the fee path is checked against all of them.",
    "example": "A fee branch added at the top of refund changes the outcome of every branch below it.",
    "fix": None,
    "draft": "Could we split refund into one function per fee path, so each branch reads on its own?",
    "existing_comment": None,
    "no_match_reason": None,
}


def test_a_det_finding_lands_in_the_deterministic_section_and_add_brings_only_that_section(run, tmp_path):
    """pablo-code-review render: a det finding lists under Deterministic, and --add writes that section only when it brings items of it"""
    directory = tmp_path / "render-det"
    work = work_at(directory)
    tree = tmp_path / "render-det-tree"
    tree.mkdir()
    manifest = document(work / "manifest.json")
    manifest["repo"] = str(tree)
    (work / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert code_review(run, "collect", work).code == 0
    add_history(work)
    shutil.copyfile(MERGE, work / "merge.json")
    checked = code_review(run, "checks", work, "--evidence", det_evidence(tmp_path))
    finalized = code_review(run, "finalize", work)
    assert (checked.code, finalized.code) == (0, 0), f"{checked} {finalized}"
    shutil.copyfile(PIPE / "interpretation.json", work / "interpretation.json")
    shutil.copyfile(PIPE / "comments.json", work / "comments.json")
    interpretation = document(work / "interpretation.json")
    interpretation["items"]["M1"] = DET_ENTRY
    (work / "interpretation.json").write_text(
        json.dumps(interpretation, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    rendered = code_review(run, "render", work, env=SEED)
    assert rendered.code == 0, str(rendered)
    default = lines_of(directory / f"{ROUND}.md")
    widened_result = code_review(run, "render", work, "--show", SHOW_ALL, env=SEED)
    assert widened_result.code == 0, str(widened_result)
    widened = lines_of(directory / f"{ROUND}.md")
    added_result = code_review(run, "render", work, "--add", "medium", env=SEED)
    assert added_result.code == 0, str(added_result)
    added = lines_of(directory / f"{ROUND}-added.md")

    assert "### Deterministic" not in default, "the default report carries a Deterministic section"
    assert [line for line in widened if line in SECTION_HEADINGS] == list(SECTION_HEADINGS), (
        f"sections: {[line for line in widened if line.startswith('### ')]}"
    )
    assert any(line.startswith("| M1 | MEDIUM |") and "| det |" in line for line in widened), (
        f"rows: {[line for line in widened if line.startswith('| M')]}"
    )
    assert [line for line in added if line in SECTION_HEADINGS] == ["### Deterministic"], (
        f"added sections: {[line for line in added if line.startswith('### ')]}"
    )


# The id of every non-FYI item is listed once, and only once, among the sections.

def test_every_non_fyi_id_sits_in_exactly_one_section_of_the_report(rounds):
    """pablo-code-review render: every non-FYI id sits in exactly one section of the report"""
    got = check(ONCE_CHECK, rounds.report_all)

    assert got == "1", f"ids: {[line for line in lines_of(rounds.report_all) if line.startswith(('| B', '| H', '| L', '| N', '| G', '| Q'))][:20]}"


# The mechanical report keeps its single table: its reader parses one list of ids, severities and locations.

def test_the_mechanical_report_keeps_one_single_table_and_no_section_heading(run, rounds, tmp_path):
    """pablo-code-review findings: the mechanical report keeps one single table and no section heading"""
    directory = tmp_path / "mechanical"
    work = directory / "work"
    shutil.copytree(rounds.work, work)
    result = code_review(run, "findings", work)
    found = directory / f"{ROUND}-findings.md"
    lines = lines_of(found)

    assert result.code == 0, str(result)
    assert found.is_file() and found.stat().st_size > 0, f"no findings report, output {output(result)!r}"
    assert lines.count("| ID | Severity | Location | Sources | Title |") == 1, "the table head is missing or repeated"
    rows = [
        line
        for line in lines
        if re.match(r"^\| [A-Z][0-9]+ \| (BLOCK|HIGH|MEDIUM|LOW|NIT|GAP|QUESTION) \|", line)
    ]
    assert len(rows) == 12, f"table rows {len(rows)}"
    for heading in ("### Convergent", "### Code-review", "### Test-review"):
        assert heading not in lines, f"the mechanical report carries {heading}"


def test_the_html_keeps_the_findings_heading_and_gives_each_group_its_own_collapsible_block(rounds):
    """pablo-code-review render: the html keeps the Findings heading and gives each group its own collapsible block"""
    page = rounds.html.read_text(encoding="utf-8")
    lines = page.splitlines()

    assert 'if (title === "Findings") return grouped(heading, nodes);' in page, "grouping missing from the page script"
    assert "if (group) parts.push(details(group, body, true));" in page, "grouping missing from the page script"
    assert len([line for line in lines if 'createElement("details")' in line]) == 1, "details created more than once"
