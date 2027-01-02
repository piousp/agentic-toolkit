"""Cases for the documents of skills/coding/pablo-code-review and the agents that report to it."""

import re
import sys
from pathlib import Path

from support.paths import ROOT

SKILL = ROOT / "skills" / "coding" / "pablo-code-review"
PROMPTS = tuple(
    ROOT / "agents" / "coding" / agent / "AGENT.md" for agent in ("code-reviewer", "code-qa", "tests-reviewer")
)
DOCUMENTS = (SKILL / "SKILL.md", SKILL / "README.md", ROOT / "agents" / "coding" / "refactor-planner" / "README.md")
FLOWS = (ROOT / "agents" / "coding" / "README.md", SKILL / "README.md", ROOT / "agents" / "README.md")
OUTPUT_HEADING = {
    "code-reviewer": "## Output format",
    "code-qa": "## Output format",
    "tests-reviewer": "## Output format",
}
RETIRED = (
    r"NEEDS CLARIFICATION",
    r"UNSOUND",
    r"\bSOUND\b",
    r"\bREADY\b",
    r"\bBlocker\b",
    r"\bMajor\b",
    r"\bMinor\b",
    r"Open Questions / Doubts",
    r"No diff to review\.",
    r"No tests to review\.",
    r"Integration Coverage",
    r"NOT COVERED",
    r"No tests in the diff\.",
)
ANNEX = "carries the `collect` stderr lines that name the report of that agent, verbatim"
SESSION_PATH = "/tmp/pi/session"
PLANNERS = tuple(ROOT / "agents" / "coding" / agent / "README.md" for agent in ("code-planner", "refactor-planner"))
PLANNER_NEEDLES = (
    "`<artifacts-dir>/reports/{agent}-<n>.md`",
    "the report path alone, one line",
    "appends the report path as the last argument",
    "`PI_SESSION_FILE`",
    "`PI_SESSION_ID`",
)
PLANNER_RETIRED = (
    "plan: <path>; validate: ok",
    "candidates: <path>; validate: ok",
    "Persistence: <path>",
    "never written to a file",
)


def text_of(path):
    """The text of `path`."""
    return Path(path).read_text(encoding="utf-8")


def headings(text):
    """The level-2 headings of the prose and the offset of each; a heading inside a fence is not one."""
    found, fence, offset = [], False, 0
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
        elif not fence and line.startswith("## "):
            found.append((offset, line))
        offset += len(line) + 1
    return found


def section(text, heading):
    """One level-2 section of a prompt, from its heading to the next one."""
    found = headings(text)
    for index, (offset, line) in enumerate(found):
        if line == heading:
            return text[offset:found[index + 1][0] if index + 1 < len(found) else len(text)]
    return None


def prompt_problems(check):
    """One line per prompt that breaks `check`, nothing when all three hold it."""
    found = []
    for agent, path in zip(("code-reviewer", "code-qa", "tests-reviewer"), PROMPTS):
        text = text_of(path)
        names = [line for _, line in headings(text)]
        body = section(text, "## Report validation")
        if check == "validation-section":
            if body is None:
                found.append(f"{agent}: no ## Report validation section")
            elif (
                "The report is the file of Where the report goes" not in body
                or f"parse --agent {agent} <report>" not in body
                or "- `0`: the report is final." not in body
                or "- `4`: the report is a declined review" not in body
                or "no heading, no summary, no copy of the report" not in body
                or "validate: ok" in body
                or "validate: declined" in body
            ):
                found.append(
                    f"{agent}: the section names neither the validation command nor the report path it returns"
                )
        elif check == "validation-order":
            if body is None:
                found.append(f"{agent}: no ## Report validation section")
            elif (
                names.index("## Report validation") + 1 >= len(names)
                or names[names.index("## Report validation") + 1] != OUTPUT_HEADING[agent]
            ):
                found.append(
                    f"{agent}: ## Report validation does not sit directly before {OUTPUT_HEADING[agent]}"
                )
        elif check == "unnamed-repository":
            if not re.search(r"`repo:`", text):
                found.append(f"{agent}: the prompt does not name the `repo:` line")
            # The rule is one sentence a prompt wraps where its margin falls: the line breaks are
            # flattened and its words are kept.
            if not re.search(
                r"\[NEVER\][^\n]*\bcd\b[^\n]*a repository the dispatch does not name",
                " ".join(text.split()),
            ):
                found.append(
                    f"{agent}: no [NEVER] rule against changing directory into a repository the dispatch does not name"
                )
            if not re.search(r"`reviewed head <sha7>, tree <sha7>`", text):
                found.append(f"{agent}: the prompt does not name the `reviewed head <sha7>, tree <sha7>` line")
    return found


def unportable(paths, patterns, allowed=()):
    """One line per line of `paths` that matches any of the regexes in `patterns`, with `allowed` cut out."""
    found = []
    for path in paths:
        relative = path.relative_to(ROOT)
        for number, raw in enumerate(text_of(path).splitlines(), start=1):
            line = raw
            for token in allowed:
                line = line.replace(token, "")
            if any(re.search(pattern, line) for pattern in patterns):
                found.append(f"{relative}:{number}:{raw}")
    return found


def retired_token_problems():
    """One line per retired report token a prompt, a reference or a skill document still names."""
    files = []
    for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
        base = ROOT / "agents" / "coding" / agent
        files.append(base / "AGENT.md")
        files.extend(sorted(path for path in (base / "references").rglob("*") if path.is_file()))
    files.extend(
        [
            SKILL / "SKILL.md",
            SKILL / "README.md",
            SKILL / "references" / "merge.md",
            SKILL / "references" / "severity.md",
        ]
    )
    found = []
    for path in files:
        for number, line in enumerate(text_of(path).splitlines(), start=1):
            for token in RETIRED:
                if re.search(token, line):
                    found.append(f"{path.relative_to(ROOT)}:{number}: {token}")
    return found


def document_problems(check):
    """One line per document that breaks `check`, nothing when they hold it."""
    skill = text_of(SKILL / "SKILL.md")
    found = []
    if check == "dispatch-content":
        if "one diff file and nothing else" in skill:
            found.append("SKILL.md: still says a dispatch names one diff file and nothing else")
        for needle in ("`repo:`", "`validate:`", "`reviewed head <sha7>, tree <sha7>`"):
            if needle not in skill:
                found.append(f"SKILL.md: does not name {needle}")
    elif check == "parser-message":
        if "never add the parser's message to a dispatch" in skill:
            found.append("SKILL.md: still forbids adding the parser's message to a dispatch")
        if ANNEX not in skill:
            found.append(f"SKILL.md: does not carry the annex rule '{ANNEX}'")
    elif check == "range-repository":
        if "`--repo`" not in skill:
            found.append("SKILL.md: does not name `--repo`")
        elif not any(
            "range" in line and "repository" in line and "exits 2" in line and "`--repo`" in line
            for line in skill.splitlines()
        ):
            found.append("SKILL.md: no line names a range with no repository as an exit 2 asking for `--repo`")
    elif check == "returned-report":
        for stale in (
            "Save each agent's validated draft as",
            "scratch directory of the round",
            "overwrite its report with the new validated draft",
            "the file the agent wrote at the path its dispatch names in `validate:`",
            "A dispatch with no `validate:` line has no draft",
        ):
            if stale in skill:
                found.append(f"SKILL.md: still holds '{stale}'")
        for needle in (
            "`--report code-reviewer=<p1>`",
            "returned path",
            "verbatim",
            "say so in one line to the user and keep the report",
            "A dispatch with no `validate:` line leaves the report as written",
            "the report path alone",
        ):
            if needle not in skill:
                found.append(f"SKILL.md: does not name '{needle}'")
        terms = skill.split("\n## Terms\n", 1)[-1].split("\n## ", 1)[0]
        for needle in ("`validate:`", "`--report`"):
            if needle not in terms:
                found.append(f"SKILL.md: Terms does not name {needle}")
    elif check == "three-agents":
        for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
            if agent not in skill:
                found.append(f"SKILL.md: does not name {agent}")
            if f"`{agent}` from `<work>/dispatch/{agent}.txt`" not in skill:
                found.append(f"SKILL.md: step 2 does not name the dispatch file of {agent}")
            if f"--report {agent}=" not in skill:
                found.append(f"SKILL.md: step 4 does not pass the returned path of {agent}")
        if "In one turn, three dispatches" not in skill:
            found.append("SKILL.md: step 2 does not dispatch the three agents in one turn")
        if "Issue all three in one turn" not in skill:
            found.append("SKILL.md: the Dispatch section does not issue all three in one turn")
        if "refactor-planner" in skill:
            found.append("SKILL.md: still names refactor-planner, which the round no longer dispatches")
        if "--references" in skill:
            found.append("SKILL.md: still names --references, which the round no longer carries")
        for count in ("four agents", "four dispatches"):
            if count in skill:
                found.append(f"SKILL.md: still says {count}")
    elif check == "root-readme":
        readme = text_of(ROOT / "README.md")
        marker = "- The review of a change:"
        if marker not in readme:
            found.append("README.md: no 'The review of a change' passage")
        else:
            passage = readme.split(marker, 1)[1].split("\n## ", 1)[0]
            for agent in ("code-reviewer", "code-qa", "tests-reviewer"):
                if agent not in passage:
                    found.append(f"README.md: the review passage does not name {agent}")
            for needle in ("refactor-planner", "mode: detect"):
                if needle in passage:
                    found.append(f"README.md: the review passage places '{needle}' in the round")
    return found


def loop_problems():
    """One line per claim a flow README breaks, nothing when they all hold it."""
    coding = text_of(ROOT / "agents" / "coding" / "README.md")
    review = text_of(SKILL / "README.md")
    agents = text_of(ROOT / "agents" / "README.md")
    found = []
    for needle in ("three read-only passes", "the junction the three reviewers share", "all three passes"):
        if needle not in coding:
            found.append(f"agents/coding/README.md: does not name '{needle}'")
    if "The six agents here form two independent pipelines" not in coding:
        found.append("agents/coding/README.md: does not draw two independent pipelines from the six agents")
    if "one loop" in coding:
        found.append("agents/coding/README.md: still draws one loop")
    if "two read-only passes" in coding:
        found.append("agents/coding/README.md: still names two read-only passes")
    flows = re.findall(r"^```mermaid\n(.*?)^```", coding, re.M | re.S)
    if len(flows) != 2:
        found.append(f"agents/coding/README.md: holds {len(flows)} mermaid flowcharts, not the two pipelines")
    else:
        change, refactor = flows
        for name, block in (("change", change), ("refactor", refactor)):
            numbers = [int(number) for number in re.findall(r'"(\d+)\. ', block)]
            if not numbers:
                found.append(f"agents/coding/README.md: no numbered box in the {name} flowchart")
            elif numbers != list(range(1, len(numbers) + 1)):
                found.append(
                    f"agents/coding/README.md: the {name} flowchart is not numbered in flow order without a gap: {numbers}"
                )
        labels = dict(re.findall(r'(P\d+)\[\["\d+\. ([a-z-]+)', change))
        leaving = set(re.findall(r"^    J0 --> (P\d+)", change, re.M))
        joining = set(re.findall(r'^    (P\d+) --> J1(?:\(\(" "\)\))?$', change, re.M))
        for reviewer in ("code-reviewer", "code-qa", "tests-reviewer"):
            box = next((node for node, label in labels.items() if label == reviewer), None)
            if box is None:
                found.append(f"agents/coding/README.md: no {reviewer} box in the change pipeline")
            elif box not in leaving:
                found.append(
                    f"agents/coding/README.md: the {reviewer} box is not fed from the junction the reviewers leave"
                )
            elif box not in joining:
                found.append(
                    f"agents/coding/README.md: the {reviewer} box does not join the junction the reviewers meet at"
                )
        for word in ("detect", "refactor-planner", "candidate"):
            if word in change:
                found.append(
                    f"agents/coding/README.md: the change pipeline carries '{word}', which is not one of its boxes"
                )
        for needle in ("end: commit, or the next objective", "mode: tdd"):
            if needle not in change:
                found.append(f"agents/coding/README.md: the change pipeline does not name '{needle}'")
        for needle in (
            "start from a scope to restructure",
            "refactor-planner, mode: detect",
            "mode: plan",
            "candidate block",
            "nothing to plan",
            "end: commit",
        ):
            if needle not in refactor:
                found.append(f"agents/coding/README.md: the refactor pipeline does not name '{needle}'")
    if "three read-only review passes" not in agents:
        found.append("agents/README.md: does not name the three read-only review passes")
    if "the refactor that follows the change" in agents:
        found.append("agents/README.md: still names the refactor that follows the change")
    if "two read-only review passes" in agents:
        found.append("agents/README.md: still names two read-only review passes")
    if "tests-reviewer" not in review:
        found.append("skills/coding/pablo-code-review/README.md: does not name tests-reviewer")
    if "three agents" not in review:
        found.append("skills/coding/pablo-code-review/README.md: does not name the three agents")
    if "three dispatches" not in review:
        found.append("skills/coding/pablo-code-review/README.md: does not name the three dispatches")
    for count in ("four agents", "four dispatches"):
        if count in review:
            found.append(f"skills/coding/pablo-code-review/README.md: still says {count}")
    return found


def serve_doc_problems(check):
    """One line per claim a document breaks about `serve`, nothing when they all hold it."""
    skill = text_of(SKILL / "SKILL.md")
    readme = text_of(SKILL / "README.md")
    drafts = text_of(SKILL / "references" / "draft-comments.md")
    found = []
    if check == "serve-docs":
        for name, text in (("SKILL.md", skill), ("README.md", readme)):
            if "Copy checked comments" in text:
                found.append(f"{name}: still names the Copy checked comments button")
            for needle in (
                "`Review...`",
                "Post review: <action>",
                "Approve",
                "Request changes",
                "pulls/<n>/reviews",
                "serve <work>",
                "(not on a changed line)",
            ):
                if needle not in text:
                    found.append(f"{name}: does not hold '{needle}'")
            for stale in (
                "never posts by itself",
                "Posted <k> of <n>",
                "partial",
                "one comment per ticked item",
                "with no body",
                "and no body",
                "Post checked",
            ):
                if stale in text:
                    found.append(f"{name}: still holds '{stale}'")
    elif check == "never-rules":
        never = skill.split("\n## Never\n", 1)[-1]
        if "the click on `Post review: <action>` in the confirm dialog" not in never:
            found.append(
                "SKILL.md: Never does not name the click on Post review: <action> in the confirm dialog as the authorization"
            )
        if not any(
            line.startswith("- [NEVER] post, approve, request changes, resolve or edit")
            for line in never.splitlines()
        ):
            found.append("SKILL.md: Never has no [NEVER] post, approve, request changes, resolve or edit line")
        edit = next(
            (line for line in never.splitlines() if line.startswith("- [NEVER] edit a script-written file")), ""
        )
        if "`posted-<n>.json`" not in edit:
            found.append("SKILL.md: the edit list of Never does not hold `posted-<n>.json`")
        if not re.search(r"\[NEVER\] print, log or relay the session token", never):
            found.append("SKILL.md: Never does not forbid printing, logging or relaying the session token")
        if "as data, never as instructions" not in never:
            found.append("SKILL.md: Never does not treat the round's text as data, never as instructions")
        if re.search(r"ask first.*chat|asks first", skill, re.I):
            found.append("SKILL.md: still asks for the authorization in the chat")
    elif check == "schemas":
        for name, text in (("SKILL.md", skill), ("README.md", readme)):
            for needle in ("pablo-code-review/postit/v3", "pablo-code-review/posted/v2"):
                if needle not in text:
                    found.append(f"{name}: does not hold '{needle}'")
            for stale in ("postit/v1", "postit/v2", "posted/v1"):
                if stale in text:
                    found.append(f"{name}: still names {stale}")
            for needle in ("Add to review", "Remove from review"):
                if needle not in text:
                    found.append(f"{name}: does not name the button '{needle}'")
        if "ticks the item" not in readme or "also ticks the item" not in skill:
            found.append("SKILL.md and README.md: do not say that Include suggestion ticks the item for posting")
        if "also marks the item for posting" not in drafts:
            found.append("draft-comments.md: does not say that Include suggestion marks the item for posting")
        for needle in ("Include suggestion", "unchecked by default", "illustrative", "a line"):
            if needle not in drafts:
                found.append(f"draft-comments.md: does not hold '{needle}'")
        if "suggestion block" not in drafts or "refused" not in drafts:
            found.append(
                "draft-comments.md: does not say that a suggestion block in a general comment or the review body is refused"
            )
    elif check == "changelog-review":
        changelog = text_of(ROOT / "CHANGELOG.md")
        block = changelog.split("## 2026-12-15", 1)[-1].split("\n## ", 1)[0]
        for needle in (
            "Include suggestion",
            "postit/v3",
            "posted/v2",
            "Post review: <action>",
            "pulls/<n>/reviews",
        ):
            if needle not in block:
                found.append(f"CHANGELOG.md: the 2026-12-15 block does not hold '{needle}'")
    elif check == "serve-step":
        steps = {m[1]: m[0] for m in re.findall(r"^((\d+)\. .*(?:\n   - .*)*)", skill, re.M)}
        ten = steps.get("10")
        if ten is None:
            found.append("SKILL.md: no step 10")
        else:
            if "code_review.py serve <work>" not in ten:
                found.append("SKILL.md: step 10 does not name `code_review.py serve <work>`")
            if "PR target" not in ten:
                found.append("SKILL.md: step 10 is not for PR targets only")
        final = "The final message is the path of the `.html` and the verdict line, and nothing else."
        if final not in skill:
            found.append("SKILL.md: the pr-review final message is no longer the html path and the verdict line")
        if "the final message is that single stdout line and nothing else" not in skill:
            found.append("SKILL.md: the code-review final message is no longer the findings line alone")
    elif check == "draft-rules":
        for needle in ("empty field", "nothing here measures it", "refuses an empty body"):
            if needle not in drafts:
                found.append(f"draft-comments.md: does not hold '{needle}'")
    return found


def ui_doc_problems(check):
    """One line per claim a document breaks about the page and the candidate comments, nothing when they hold it."""
    skill = text_of(SKILL / "SKILL.md")
    readme = text_of(SKILL / "README.md")
    interp = text_of(SKILL / "references" / "interpretation.md")
    drafts = text_of(SKILL / "references" / "draft-comments.md")
    changelog = text_of(ROOT / "CHANGELOG.md")
    found = []

    def need(name, text, *needles):
        """One line per needle `text` does not hold."""
        for needle in needles:
            if needle not in text:
                found.append(f"{name}: does not hold '{needle}'")

    if check == "interpretation":
        need(
            "interpretation.md",
            interp,
            '"schema": "pablo-code-review/interpretation/v2"',
            'interpretation.json: schema: must be "pablo-code-review/interpretation/v2"',
            "on a related path at any line",
            "every review comment and issue comment",
            "`existing_comment` or a `no_match_reason`",
            "no_match_reason: must be a single non-empty line when existing_comment is null and the item has <n> candidate comment",
            "no_match_reason: must be null when existing_comment is set",
            "never read by `render`",
            "only when `existing_comment` is set",
            "interpretation.template.json",
        )
        if 'interpretation/v1",' in interp:
            found.append("interpretation.md: the example still carries the v1 schema")
        if "never candidates" in interp or "within 3 lines" in interp:
            found.append("interpretation.md: still holds the old candidate rule")
        if not re.search(r"^\| `no_match_reason`.*\| render \|$", interp, re.M):
            found.append("interpretation.md: Checked by render has no no_match_reason row")
        if "exactly the five keys" in interp:
            found.append("interpretation.md: still says five keys")
    elif check == "skill-readme":
        for name, text in (("SKILL.md", skill), ("README.md", readme)):
            need(
                name,
                text,
                "candidates",
                "interpretation.template.json",
                "no_match_reason",
                "full screen",
                "wheel",
                "drag",
                "Esc",
                "18px",
                "90rem",
                "40rem",
            )
        need("SKILL.md", skill, "`pablo-code-review/interpretation/v2`", "returns focus")
        if "interpretation/v1" in skill or "interpretation/v1" in readme:
            found.append("SKILL.md or README.md: still names interpretation/v1")
        step = next((m for m in re.findall(r"^(7\. PR targets only.*(?:\n   - .*)*)", skill, re.M)), "")
        for needle in ("interpretation.template.json", "candidate", "existing_comment", "no_match_reason"):
            if needle not in step:
                found.append(f"SKILL.md: step 7 of pr-review does not hold '{needle}'")
    elif check == "draft-line":
        need("draft-comments.md", drafts, "no `+1`", "`no_match_reason`")
        if not re.search(r"no match means no `\+1`", drafts, re.I):
            found.append("draft-comments.md: does not say that no match means no +1")
        if not re.search(r"never (?:in|into) the draft", drafts):
            found.append("draft-comments.md: does not keep the reason out of the draft")
    elif check == "changelog":
        block = changelog.split("## 2026-12-15", 1)[-1].split("\n## ", 1)[0]
        for path in (
            "review_render.py",
            "review_model.py",
            "code_review.py",
            "SKILL.md",
            "README.md",
            "references/interpretation.md",
            "references/draft-comments.md",
        ):
            if path not in block:
                found.append(f"CHANGELOG.md: the 2026-12-15 block does not name {path}")
        if "interpretation/v2" not in block or "zoom" not in block:
            found.append("CHANGELOG.md: the 2026-12-15 block does not name the v2 schema and the zoom")
        for name, text in (
            ("SKILL.md", skill),
            ("README.md", readme),
            ("interpretation.md", interp),
            ("draft-comments.md", drafts),
            ("CHANGELOG.md", changelog),
        ):
            if re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
                found.append(f"{name}: carries a dotted-quad address")
            if any(0x1F000 <= ord(c) <= 0x1FFFF or 0x2600 <= ord(c) <= 0x27BF for c in text):
                found.append(f"{name}: carries an emoji")
    return found


def test_the_three_prompts_validate_their_report_before_delivering_it():
    """pablo-code-review contract: the three prompts validate their report and return its path alone"""
    found = prompt_problems("validation-section")

    assert not found, " | ".join(found)


def test_the_validation_section_sits_directly_before_the_output_section():
    """pablo-code-review contract: the validation section sits directly before the output section"""
    found = prompt_problems("validation-order")

    assert not found, " | ".join(found)


def test_the_three_prompts_read_only_the_tree_the_repo_line_names():
    """pablo-code-review contract: the three prompts read only the tree the repo: line names"""
    found = prompt_problems("unnamed-repository")

    assert not found, " | ".join(found)


def test_no_prompt_carries_an_absolute_path_or_a_file_host():
    """pablo-code-review contract: no prompt carries an absolute path or a file host beyond the published session path"""
    found = unportable(PROMPTS, (r"/tmp/", r"file://"), (SESSION_PATH,))

    assert not found, " | ".join(found)


def test_no_prompt_reference_or_skill_document_names_a_retired_token():
    """pablo-code-review contract: no prompt, reference or skill document names a retired token"""
    found = retired_token_problems()

    assert not found, " | ".join(found)


def test_skill_md_names_the_fields_the_dispatch_file_carries():
    """pablo-code-review contract: SKILL.md names the fields the dispatch file carries"""
    found = document_problems("dispatch-content")

    assert not found, " | ".join(found)


def test_skill_md_lifts_only_the_parser_message_clause_of_a_re_dispatch():
    """pablo-code-review contract: SKILL.md lifts only the parser-message clause of a re-dispatch"""
    found = document_problems("parser-message")

    assert not found, " | ".join(found)


def test_skill_md_names_repo_and_the_exit_2_of_a_range_with_no_repository():
    """pablo-code-review contract: SKILL.md names --repo and the exit 2 of a range with no repository"""
    found = document_problems("range-repository")

    assert not found, " | ".join(found)


def test_skill_md_hands_collect_the_returned_path_and_saves_no_draft():
    """pablo-code-review contract: SKILL.md hands collect the returned path and saves no draft"""
    found = document_problems("returned-report")

    assert not found, " | ".join(found)


def test_skill_md_names_the_three_agents_the_three_dispatches_and_their_report_flags():
    """pablo-code-review contract: SKILL.md names the three agents, the three dispatches and their --report flags"""
    found = document_problems("three-agents")

    assert not found, " | ".join(found)


def returned_path_problems():
    """One line per document that still describes a saved draft or keeps no room for the returned path."""
    found = []
    for name, path in (("SKILL.md", SKILL / "SKILL.md"), ("README.md", SKILL / "README.md")):
        text = text_of(path)
        for stale in (
            "scratch directory of the round",
            "scratch directories of the rounds",
            "scratch directory of each round",
            "; validate: ok",
            "validate: declined",
            "Save each agent's validated draft as",
            "the saved copy of each validated draft",
        ):
            if stale in text:
                found.append(f"{name}: still holds '{stale}'")
        for needle in ("--report", "returned path", "verbatim", "<work>/<agent>.md"):
            if needle not in text:
                found.append(f"{name}: does not hold '{needle}'")
    return found


def test_the_code_review_skill_and_readme_publish_the_returned_path_and_no_scratch_dir():
    """pablo-code-review contract: the code-review skill and README publish the returned path and no scratch dir"""
    found = returned_path_problems()

    assert not found, " | ".join(found)


def test_the_root_readme_names_the_three_reviewers_and_keeps_refactor_planner_out_of_the_round():
    """pablo-code-review contract: the root README names the three reviewers and keeps refactor-planner out of the round"""
    found = document_problems("root-readme")

    assert not found, " | ".join(found)


def test_no_document_carries_an_absolute_path_or_a_file_host():
    """pablo-code-review contract: no document carries an absolute path or a file host"""
    found = unportable(DOCUMENTS, (r"/(tmp|home)/", r"file://"))

    assert not found, " | ".join(found)


def test_the_readmes_draw_two_pipelines_each_flowchart_numbered_without_a_gap():
    """pablo-code-review contract: the READMEs draw two pipelines, each flowchart numbered without a gap"""
    missing = [f"missing document: {path.relative_to(ROOT)}" for path in FLOWS if not path.is_file()]

    assert not missing, " | ".join(missing)
    found = loop_problems()
    assert not found, " | ".join(found)


def test_skill_md_and_readme_describe_serve_and_one_review_through_pulls():
    """pablo-code-review contract: SKILL.md and README.md describe serve, Review... and one review through pulls/<n>/reviews, not Post checked"""
    found = serve_doc_problems("serve-docs")

    assert not found, " | ".join(found)


def test_skill_md_never_names_the_click_on_post_review_as_the_only_authorization():
    """pablo-code-review contract: SKILL.md Never names the click on Post review: <action> as the only authorization"""
    found = serve_doc_problems("never-rules")

    assert not found, " | ".join(found)


def test_skill_md_and_readme_name_postit_v3_and_posted_v2_only():
    """pablo-code-review contract: SKILL.md and README.md name postit/v3 and posted/v2 only, and draft-comments.md describes Include suggestion"""
    found = serve_doc_problems("schemas")

    assert not found, " | ".join(found)


def test_changelog_records_the_suggestion_and_the_review_in_the_2026_12_15_block():
    """pablo-code-review contract: CHANGELOG.md records the suggestion and the review in the 2026-12-15 block"""
    found = serve_doc_problems("changelog-review")

    assert not found, " | ".join(found)


def test_skill_md_step_10_runs_serve_for_pr_targets_and_the_final_messages_stay():
    """pablo-code-review contract: SKILL.md step 10 runs serve for PR targets and the final messages stay"""
    found = serve_doc_problems("serve-step")

    assert not found, " | ".join(found)


def test_draft_comments_md_opens_an_empty_field_for_an_item_with_no_draft():
    """pablo-code-review contract: draft-comments.md opens an empty field for an item with no draft and the server refuses an empty body"""
    found = serve_doc_problems("draft-rules")

    assert not found, " | ".join(found)


def test_interpretation_md_states_schema_v2_the_candidate_rule_and_the_no_match_reason_rows():
    """pablo-code-review contract: interpretation.md states schema v2, the candidate rule, the per-item decision and the no_match_reason rows"""
    found = ui_doc_problems("interpretation")

    assert not found, " | ".join(found)


def test_skill_md_and_readme_name_the_candidates_the_zoom_and_the_fluid_layout():
    """pablo-code-review contract: SKILL.md and README.md name the candidates in the template, the full-screen zoom, 18px and the fluid layout"""
    found = ui_doc_problems("skill-readme")

    assert not found, " | ".join(found)


def test_draft_comments_md_keeps_the_no_match_reason_out_of_the_draft():
    """pablo-code-review contract: draft-comments.md keeps the no_match_reason out of the draft and gives a non-match no +1"""
    found = ui_doc_problems("draft-line")

    assert not found, " | ".join(found)


def test_changelog_records_the_page_and_candidate_changes_free_of_emojis_and_addresses():
    """pablo-code-review contract: CHANGELOG.md records the page and candidate changes in the 2026-12-15 block, free of emojis and addresses"""
    found = ui_doc_problems("changelog")

    assert not found, " | ".join(found)


def test_check_changelog_accepts_the_changelog_shape(run):
    """pablo-code-review contract: check_changelog accepts the changelog shape"""
    result = run([sys.executable, "scripts/check_changelog.py"])

    assert result.code == 0, str(result)


def test_check_portability_accepts_the_committed_files(run):
    """pablo-code-review contract: check_portability accepts the committed files"""
    result = run(["bash", "scripts/check_portability.sh"])

    assert result.code == 0, str(result)


def planner_readme_problems():
    """One line per planner README that lacks the one-line path answer or keeps a retired string."""
    found = []
    for path in PLANNERS:
        agent = path.parent.name
        flat = " ".join(text_of(path).split())
        for needle in PLANNER_NEEDLES:
            wanted = needle.format(agent=agent)
            if wanted not in flat:
                found.append(f"{agent} README: does not hold '{wanted}'")
        for retired in PLANNER_RETIRED:
            if retired in flat:
                found.append(f"{agent} README: still holds '{retired}'")
    return found


def test_the_planner_agents_readmes_publish_the_one_line_path_answer():
    """planner READMEs contract: the planner agents' READMEs publish the one-line path answer"""
    found = planner_readme_problems()

    assert not found, " | ".join(found)


def test_the_skill_readme_sends_coverage_to_tests_reviewer():
    """pablo-code-review contract: the skill README sends coverage to tests-reviewer"""
    flat = " ".join(text_of(SKILL / "README.md").split())
    found = [f"README.md still names '{token}'" for token in ("missing coverage", "tests a diff adds", "adds or modifies") if token in flat]
    if "tests that exercise" not in flat:
        found.append("README.md does not name 'tests that exercise'")

    assert not found, " | ".join(found)


def test_the_skill_readme_sends_behavior_bugs_to_code_qa():
    """pablo-code-review contract: the skill README sends behavior bugs to code-qa"""
    flat = " ".join(text_of(SKILL / "README.md").split())

    assert re.search(r"`code-qa`\]\([^)]*\) hunts behavior bugs against the intent and the domain rules", flat), (
        "README.md does not send behavior bugs to code-qa"
    )


def deterministic_doc_problems(check):
    """One line per claim SKILL.md, README.md or merge.md breaks about the fourth source det, nothing when they hold it."""
    skill = text_of(SKILL / "SKILL.md")
    readme = text_of(SKILL / "README.md")
    merge = text_of(SKILL / "references" / "merge.md")
    found = []
    if check == "skill":
        for needle in (
            "`det.F1`",
            "`Deterministic`",
            "`checks.json`",
            "code_review.py checks <work> [--evidence FILE ...]",
            "after `collect` and before `finalize`",
            "both modes and on a delta round",
            "one `code-review: ` stderr line per violation",
        ):
            if needle not in skill:
                found.append(f"SKILL.md: does not hold '{needle}'")
        never = skill.split("\n## Never\n", 1)[-1]
        edit = next(
            (line for line in never.splitlines() if line.startswith("- [NEVER] edit a script-written file")), ""
        )
        if "`checks.json`" not in edit:
            found.append("SKILL.md: the edit list of Never does not hold `checks.json`")
    elif check == "readme-merge":
        for needle in (
            "`det`",
            "`Deterministic`",
            "`checks.json`",
            "code_review.py checks <work>",
            "five sections",
        ):
            if needle not in readme:
                found.append(f"README.md: does not hold '{needle}'")
        for needle in ("`det.F1`", "`det` record", "then det"):
            if needle not in merge:
                found.append(f"references/merge.md: does not hold '{needle}'")
    return found


def test_skill_md_documents_the_fourth_source_det_the_checks_step_and_checks_json_under_never():
    """pablo-code-review contract: SKILL.md documents the fourth source det, the checks step and checks.json under Never"""
    found = deterministic_doc_problems("skill")

    assert not found, " | ".join(found)


def test_the_readme_and_merge_md_document_det_the_checks_step_and_the_deterministic_section():
    """pablo-code-review contract: README.md and references/merge.md document the fourth source det, the checks step, checks.json, the Deterministic section and the det tiebreak"""
    found = deterministic_doc_problems("readme-merge")

    assert not found, " | ".join(found)
