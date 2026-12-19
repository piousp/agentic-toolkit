"""Cases for the severity documents of skills/coding/pablo-code-review."""

import re
import subprocess
import sys
from pathlib import Path

from code_review.helpers import SCRIPTS
from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-code-review"
DOCUMENTS = (
    SKILL / "SKILL.md",
    SKILL / "README.md",
    SKILL / "references" / "severity.md",
    SKILL / "references" / "merge.md",
)
FENCE = "`" * 3


def text(path):
    """The text of `path`, or None when it is missing."""
    try:
        path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return path.read_text(encoding="utf-8")


def problems(check):
    """One line per way the severity documents break `check`, nothing when they hold it."""
    found = []
    if check == "script":
        body = text(SKILL / "references" / "severity.md")
        if body is None:
            return [f"skills/coding/pablo-code-review/references/severity.md: missing"]
        blocks = re.findall(rf"^{FENCE}js\n(.*?)^{FENCE}$", body, re.S | re.M)
        if len(blocks) != 1:
            return [f"severity.md: holds {len(blocks)} js blocks, expected 1"]
        script = blocks[0]
        for needle in (
            'getAvailableOfType("classifier")',
            "models.classify",
            "stopReason",
            "errorMessage",
            "<request path>",
            "<answers path>",
        ):
            if needle not in script:
                found.append(f"severity.md: the js block does not name {needle}")
        if "getModelOfType(" in script:
            found.append("severity.md: the js block names getModelOfType(")
        sys.path.insert(0, str(SCRIPTS))
        import review_severity

        hit = re.search(r'schema: "([^"]*)"', script)
        if hit is None or hit.group(1) != review_severity.ANSWERS_SCHEMA:
            found.append(
                f"severity.md: the js block schema is {hit.group(1) if hit else None}, "
                f"expected {review_severity.ANSWERS_SCHEMA}"
            )
    elif check == "skill":
        body = text(SKILL / "SKILL.md")
        if body is None:
            return ["skills/coding/pablo-code-review/SKILL.md: missing"]
        step = re.search(r"^4\. .*?(?=^5\. )", body, re.S | re.M)
        if step is None:
            found.append("SKILL.md: no step 4")
        else:
            for needle in (
                "code_review.py severity <work>",
                "references/severity.md",
                "findings: 0",
                "codemode",
                "Only when the user asks for severity by a decision model",
            ):
                if needle not in step.group(0):
                    found.append(f"SKILL.md: step 4 does not name {needle}")
        if not re.search(r"^\| `severity.json`", body, re.M):
            found.append("SKILL.md: the Judgment files table has no severity.json row")
        forbidden = re.search(r"^- \[NEVER\] edit a script-written file:.*$", body, re.M)
        if forbidden is None or "severity.request.json" not in forbidden.group(0):
            found.append("SKILL.md: the edit-forbidden list does not hold severity.request.json")
        if "[NEVER] name a provider or a model in the codemode script, nor run it through a subagent." not in body:
            found.append("SKILL.md: no Never line on naming a provider or a model in the codemode script")
    elif check == "optin":
        body = text(SKILL / "SKILL.md")
        sev = text(SKILL / "references" / "severity.md")
        readme = text(SKILL / "README.md")
        if body is None or sev is None or readme is None:
            return ["SKILL.md: missing"]
        step = re.search(r"^4\. .*?(?=^5\. )", body, re.S | re.M)
        step_text = step.group(0) if step else ""
        for needle in ("Otherwise skip both bullets", "without a notice"):
            if needle not in step_text:
                found.append(f"SKILL.md: step 4 does not hold {needle!r}")
        if "No reference is read before this step." in body:
            found.append("SKILL.md: still holds 'No reference is read before this step.'")
        if "opt-in" not in sev:
            found.append("severity.md: does not hold 'opt-in'")
        for needle in ("Opt-in: it runs only when you ask for it.", "writes no request"):
            if needle not in readme:
                found.append(f"README.md: does not hold {needle!r}")
    elif check == "merge":
        body = text(SKILL / "references" / "merge.md")
        if body is not None and "rated severity" not in body:
            found.append("merge.md: does not hold 'rated severity'")
    elif check == "ids":
        allowed = "harness/pi-mini-extensions/"
        for path in (SKILL / "SKILL.md", SKILL / "README.md", SKILL / "references" / "severity.md"):
            body = text(path)
            if body is None:
                continue
            for number, line in enumerate(body.splitlines(), start=1):
                if "getModelOfType(" in line:
                    found.append(f"{path.name}:{number}: getModelOfType(")
                if allowed in line:
                    continue
                for token in ("elephant", "jev", "typesafe", "systemone"):
                    if token in line.lower():
                        found.append(f"{path.name}:{number}: {token}")
    return found


def portable():
    """The exit code of the portability check over the four severity documents."""
    return subprocess.run(
        ["scripts/check_portability.sh", *[str(path.relative_to(ROOT)) for path in DOCUMENTS]],
        cwd=ROOT,
        capture_output=True,
        text=True,
    ).returncode


def test_the_codemode_script_sits_once_in_severity_md_with_the_classifier_call_and_the_answers_schema():
    """pablo-code-review severity: docs: the codemode script sits once in references/severity.md with the classifier call and the answers schema"""
    found = problems("script")

    assert not found, " | ".join(found)


def test_skill_md_wires_step_4_the_severity_row_and_the_edit_forbidden_list():
    """pablo-code-review severity: docs: SKILL.md wires step 4, the severity.json row and the edit-forbidden list"""
    found = problems("skill")

    assert not found, " | ".join(found)


def test_the_model_step_is_opt_in():
    """pablo-code-review severity: docs: the model step is opt-in"""
    found = problems("optin")

    assert not found, " | ".join(found)


def test_no_id_provider_or_account_path():
    """pablo-code-review severity: docs: no id, provider or account path"""
    found = problems("ids")
    status = portable()

    assert not found, " | ".join(found)
    assert status == 0, f"portability={status}; {' | '.join(found)}"


def test_merge_md_names_the_rated_severity():
    """pablo-code-review severity: docs: merge.md names the rated severity"""
    found = problems("merge")

    assert not found, " | ".join(found)
