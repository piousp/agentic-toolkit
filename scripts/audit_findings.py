#!/usr/bin/env python3
"""Ask a judge model whether the findings of an audit report hold.

Usage:
  scripts/audit_findings.py [--root PATH] [--response-file PATH] [--timeout SECONDS] <report.json>...

A report carries what one analyst audited and what it found:

  {
    "artifact": "agents/<category>/<name>/AGENT.md",
    "kind": "agent",
    "audited_with": "writing-agents",
    "verdict": "one or two sentences",
    "findings": [
      {"id": "F1", "title": "...", "severity": "block", "criterion": "...",
       "location": "AGENT.md:42", "evidence": "...", "proposed_fix": "..."}
    ]
  }

Every finding becomes a question with three options: valid, invalid or
uncertain. The verdict is the highest probability among them, never the option
label the model returns, and an exact tie at the top reads as uncertain. The
`confidence` field is never read, and the probabilities are never assumed to
sum to 1.

The artifact, the finding id and its title travel in every question, because a
decision model may ignore the question id and answer a generic question
otherwise. The state carries the report's own metadata and the text of the
artifact it audited, read from <root>/<artifact>; an artifact that is not there
or cannot be read stops the check.

A report with no findings is skipped without touching the endpoint.

`--response-file` reads a saved response instead of calling the model, so a run
with it needs no configuration and opens no connection. The file is read before
the environment is touched, and one saved response covers one request, so a run
with several reports is refused.

judge() and sanitize() come from scripts/check_overlap.py. probabilities(),
read_answers() and report_metadata() are repeated here: the first two are bound
to the three options of the overlap check, and the third prints under its
prefix.

Configuration, read only when no response file is given:
  TOOLKIT_JUDGE_BASE_URL    base URL of the judge endpoint
  TOOLKIT_JUDGE_MODEL       model id the endpoint expects
  TOOLKIT_JUDGE_API_KEY     bearer token for the endpoint

Exit codes:
  0  every finding was judged and none is invalid or uncertain
  1  at least one finding is invalid or uncertain
  2  usage, environment, transport or response error
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_overlap import EvaluationError, judge, sanitize  # noqa: E402

CHOICES = ("valid", "invalid", "uncertain")
ENV_VARS = ("TOOLKIT_JUDGE_BASE_URL", "TOOLKIT_JUDGE_MODEL", "TOOLKIT_JUDGE_API_KEY")
STATE_FIELDS = ("artifact", "kind", "audited_with", "verdict")
FINDING_FIELDS = ("title", "severity", "criterion", "location", "evidence", "proposed_fix")
INSTRUCTIONS = (
    "Does this finding of an audit report hold? Answer valid when the evidence it cites "
    "exists and the rule it invokes is broken."
)
CRITERIA = {
    "valid": "The finding holds: the evidence it cites exists and the rule it invokes is broken.",
    "invalid": (
        "The finding does not hold: the citation is missing, out of context, "
        "or the rule does not apply to what it cites."
    ),
    "uncertain": "The material is not enough to decide it one way or the other.",
}


def fail(message):
    print(f"audit_findings: {message}", file=sys.stderr)
    return 2


def load_report(path, root):
    """Read one audit report and the artifact it audited, and check the shape."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise EvaluationError(f"cannot read the report {path}: {error}")
    except ValueError as error:
        raise EvaluationError(f"the report {path} is not valid JSON: {error}")
    if not isinstance(data, dict):
        raise EvaluationError(f"the report {path} is not an object")
    if not isinstance(data.get("artifact"), str) or not data["artifact"]:
        raise EvaluationError(f"the report {path} names no artifact")
    findings = data.get("findings")
    if not isinstance(findings, list):
        raise EvaluationError(f"the report {path} has no findings list")
    for finding in findings:
        if not isinstance(finding, dict) or not isinstance(finding.get("id"), str):
            raise EvaluationError(f"the report {path} has a finding without an id")
    try:
        data["artifact_text"] = (root / data["artifact"]).read_text(encoding="utf-8")
    except OSError as error:
        raise EvaluationError(f"cannot read the artifact {data['artifact']}: {error}")
    return data


def question_ids(findings):
    """One unique question id per finding: finding_<id>, sanitized."""
    taken = set()
    ids = []
    for finding in findings:
        base = sanitize(f"finding_{finding['id']}")
        question_id = base
        suffix = 2
        while question_id in taken:
            question_id = f"{base}_{suffix}"
            suffix += 1
        taken.add(question_id)
        ids.append(question_id)
    return ids


def question(artifact, finding):
    """One question, naming the artifact, the finding and the material it cites."""
    text = (
        f"{INSTRUCTIONS} The audit covers the artifact {artifact}. "
        f"The finding is {finding['id']}."
    )
    for field in FINDING_FIELDS:
        value = finding.get(field)
        if value:
            text += f" Its {field}: {value}."
    return {"type": "choice", "instructions": text, "criteria": dict(CRITERIA)}


def state(report):
    """The report's own metadata and the text it audited, which travel whole with every request."""
    metadata = {field: report.get(field, "") for field in STATE_FIELDS}
    return {**metadata, "artifact_text": report["artifact_text"]}


def request_body(model, report, findings, ids):
    """The request body for one report."""
    return {
        "model": model,
        "state": state(report),
        "questions": {
            question_id: question(report["artifact"], finding)
            for question_id, finding in zip(ids, findings)
        },
    }


def probabilities(answer, question_id):
    """The three probabilities of one answer, with missing keys read as zero."""
    if not isinstance(answer, dict):
        raise EvaluationError(f"the answer for {question_id} is not an object")
    raw = answer.get("probabilities")
    if not isinstance(raw, dict):
        raise EvaluationError(f"the answer for {question_id} has no probabilities object")
    if not any(choice in raw for choice in CHOICES):
        raise EvaluationError(
            f"the answer for {question_id} has none of {', '.join(CHOICES)}"
        )
    values = {}
    for choice in CHOICES:
        value = raw.get(choice, 0)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EvaluationError(
                f"the probability for {choice} in {question_id} is not a number"
            )
        values[choice] = float(value)
    return values


def verdict(values):
    """The most probable option; an exact tie at the top reads as uncertain."""
    ranked = sorted(CHOICES, key=lambda choice: values[choice], reverse=True)
    if values[ranked[0]] == values[ranked[1]]:
        return "uncertain"
    return ranked[0]


def read_answers(payload_text, ids):
    """Parse the response and return one probability dict per question id."""
    try:
        data = json.loads(payload_text)
    except ValueError as error:
        raise EvaluationError(f"the response is not valid JSON: {error}")
    answers = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(answers, dict):
        raise EvaluationError("the response has no answers object")
    values = []
    for question_id in ids:
        if question_id not in answers:
            raise EvaluationError(f"the response has no answer for {question_id}")
        values.append(probabilities(answers[question_id], question_id))
    return values, data


def report_metadata(data):
    """Print the extra blocks the endpoint returns, as it returns them.

    The usage, cost and energy blocks carry fields this check does not read, so
    they are printed whole instead of being picked apart by name.
    """
    for key in ("usage", "cost", "energy"):
        block = data.get(key)
        if isinstance(block, dict) and block:
            print(f"audit_findings: {key} {json.dumps(block, sort_keys=True)}")


def judged(report, findings, args):
    """Ask the judge about the findings of one report and return their verdicts."""
    ids = question_ids(findings)
    if args.response_file:
        try:
            payload_text = Path(args.response_file).read_text(encoding="utf-8")
        except OSError as error:
            raise EvaluationError(f"cannot read the response file: {error}")
    else:
        missing = [name for name in ENV_VARS if not os.environ.get(name)]
        if missing:
            raise EvaluationError(f"missing environment variable(s): {', '.join(missing)}")
        payload_text = judge(
            request_body(os.environ["TOOLKIT_JUDGE_MODEL"], report, findings, ids),
            os.environ["TOOLKIT_JUDGE_BASE_URL"],
            os.environ["TOOLKIT_JUDGE_API_KEY"],
            args.timeout,
        )
    answers, data = read_answers(payload_text, ids)
    report_metadata(data)
    return [
        (finding, values, verdict(values)) for finding, values in zip(findings, answers)
    ]


def report(results, skipped):
    """Print one line per finding, then the summary and the exit code."""
    for artifact, finding, values, choice in results:
        print(
            f"audit_findings: {artifact} {finding['id']} {choice}"
            f" valid {values['valid']:.4f}"
            f" invalid {values['invalid']:.4f}"
            f" uncertain {values['uncertain']:.4f}"
        )

    counts = {
        choice: sum(1 for item in results if item[3] == choice) for choice in CHOICES
    }
    print(
        f"audit_findings: {counts['valid']} valid,"
        f" {counts['invalid']} invalid,"
        f" {counts['uncertain']} uncertain"
    )
    if skipped:
        print(f"audit_findings: {skipped} report(s) skipped, no findings")

    to_fix = counts["invalid"] + counts["uncertain"]
    if to_fix:
        print(f"audit_findings: {to_fix} finding(s) to fix")
        return 1
    print(
        f"audit_findings: ok ({counts['valid']} findings judged,"
        " none invalid or uncertain)"
    )
    return 0


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("reports", nargs="*", help="audit report to judge")
    parser.add_argument(
        "--root", default=None, help="base for the report paths (default: parent of this script)"
    )
    parser.add_argument(
        "--response-file", default=None, help="read a saved response instead of calling the judge"
    )
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="request timeout in seconds (default: 120)"
    )
    args = parser.parse_args()

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        return fail(f"not a directory: {args.root}")
    if not args.reports:
        return fail("pass at least one report")
    if args.response_file and len(args.reports) > 1:
        return fail("a saved response covers one request: pass one report at a time")

    results = []
    skipped = 0
    for name in args.reports:
        path = Path(name)
        if not path.is_absolute():
            path = root / path
        try:
            data = load_report(path, root)
            findings = data["findings"]
            if not findings:
                print(f"audit_findings: {data['artifact']}: skipped, no findings")
                skipped += 1
                continue
            verdicts = judged(data, findings, args)
        except EvaluationError as error:
            return fail(str(error))
        results += [
            (data["artifact"], finding, values, choice)
            for finding, values, choice in verdicts
        ]
    return report(results, skipped)


if __name__ == "__main__":
    sys.exit(main())
