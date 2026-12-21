"""Cases for the edited mark of a selection comment and the draft rule it chooses in skills/coding/pablo-code-review/scripts/code_review.py."""

import json
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from code_review.helpers import AGENTS, FIXTURES, SCRIPTS, add_history, code_review, document
from support.cli import run_script
from support.paths import ROOT

PIPELINE = FIXTURES / "pipeline"
PIPE = PIPELINE / "acme-widget-pr12-r1.work"
MERGE = PIPELINE / "merge.json"
S = "selection.json: "
BOOLEAN = f"{S}comments[0].edited: must be a boolean"
NO_BODY = f"{S}comments[1].draft: must be a non-empty string when edited is true"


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


def renderer():
    """The render module of the skill, on sys.path for the cases that call its functions."""
    sys.path.insert(0, str(SCRIPTS))
    import review_render

    return review_render


@dataclass(frozen=True)
class Postit:
    """The judged pipeline round the cases read."""

    base: Path


@pytest.fixture(scope="session")
def postit(tmp_path_factory):
    """The pipeline round collected, finalized and carrying its interpretation and comments."""
    root = tmp_path_factory.mktemp("postit-validation")
    run = runner_for(root)
    return Postit(base=judged(run, collected(run, work_at(root / "postit-base"))))


def edited_violations(base, code):
    """The violations each edit `code` defines draws on a fresh payload of `base`, `-` for an edit that draws none."""
    review_render = renderer()
    manifest = document(base / "manifest.json")
    items_doc = document(base / "items.json")
    interpretation = document(base / "interpretation.json")
    scope = {"edits": [], "json": json}
    exec(code, scope)
    printed = []
    for edit in scope["edits"]:
        doc = review_render.postit_payload(manifest, items_doc, interpretation)
        edit(doc)
        printed.append("\n".join(review_render.validate_selection(doc, manifest, items_doc, interpretation)) or "-")
    return "\n".join(printed)


# The validation of the selection through its validation: the edits `edits` holds are tried one per boundary, in order.

EDITED_REQUIRED = '''
def without(doc):
    del doc["comments"][0]["edited"]
def zero(doc):
    doc["comments"][0]["edited"] = 0
def one(doc):
    doc["comments"][0]["edited"] = 1
def written(doc):
    doc["comments"][0]["edited"] = "false"
def null(doc):
    doc["comments"][0]["edited"] = None
edits += [without, zero, one, written, null]
'''


def test_the_edited_mark_is_required_and_must_be_a_json_boolean(postit):
    """pablo-code-review postit validation: the edited mark is required and must be a JSON boolean: a comment without it is rejected, and so is 0, 1, "false" and null"""
    want = "\n".join([f'{S}comments[0]: missing key "edited"', BOOLEAN, BOOLEAN, BOOLEAN, BOOLEAN])

    got = edited_violations(postit.base, EDITED_REQUIRED)

    assert got == want, f"got {got!r}"


EDITED_CHOOSES = '''
def kept(doc):
    doc["comments"][1]["edited"] = True
def rewritten(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = "Could we rethrow after logging the ids?"
def altered(doc):
    doc["comments"][1]["draft"] += "."
def ineligible(doc):
    doc["comments"][0]["edited"] = True
    doc["comments"][0]["id"] = "F1"
def reseverity(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["severity"] = "LOW"
def misplaced(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["path"] = "src/order.ts"
edits += [kept, rewritten, altered, ineligible, reseverity, misplaced]
'''


def test_the_edited_mark_chooses_the_draft_rule_and_nothing_else(postit):
    """pablo-code-review postit validation: the edited mark chooses the draft rule and nothing else: a body kept as the report writes it and a body the user rewrote are both accepted, an altered body under edited false keeps its message, and the id, the severity and the location are compared either way"""
    want = "\n".join(
        [
            "-",
            "-",
            f"{S}comments[1].draft: must be the draft interpretation.json holds",
            f"{S}comments[0].id: F1 is not eligible for postit",
            f'{S}comments[1].severity: must be "HIGH"',
            f'{S}comments[1].path: must be "src/new-util.ts"',
        ]
    )

    got = edited_violations(postit.base, EDITED_CHOOSES)

    assert got == want, f"got {got!r}"


EDITED_BODY = '''
def noBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = None
def numberBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = 5
def emptyBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = ""
def blankBody(doc):
    doc["comments"][1]["edited"] = True
    doc["comments"][1]["draft"] = " \\n\\t"
edits += [noBody, numberBody, emptyBody, blankBody]
'''


def test_a_body_the_user_wrote_has_to_be_a_body(postit):
    """pablo-code-review postit validation: a body the user wrote has to be a body: edited true with a null, a number, an empty string or white space is rejected, since the comment it stands for would reach the pull request empty"""
    want = "\n".join([NO_BODY, NO_BODY, NO_BODY, NO_BODY])

    got = edited_violations(postit.base, EDITED_BODY)

    assert got == want, f"got {got!r}"
