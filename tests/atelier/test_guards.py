"""Cases for the objective guards of pablo-atelier."""

import hashlib
import json
import os
import time

from atelier.helpers import git, script, stage_certificates
from atelier.test_operation import operation_environment
from atelier.test_run import dispatched, guard_attempt, open_run, walked_run, write_step
from atelier.test_workflow import (
    baseline_of,
    change,
    document_of,
    intent_step,
    open_plan,
    open_repository_plan,
    printed_code,
    read_json,
    repair_manifest,
    repair_reports,
    review_ready,
    review_work,
    staged_repair_plan,
    refactor_pair_committed,
    refactor_pair_manifest,
    refactor_pair_selected,
    staged_refactor_plan,
    staged_report,
    write_json,
)

kernel = script("atelier_kernel")


def write(root, name, data):
    """Write `data` to `name` under `root`, bytes as bytes and text as UTF-8."""
    mode = "wb" if isinstance(data, bytes) else "w"
    arguments = {} if isinstance(data, bytes) else {"encoding": "utf-8"}
    with open(os.path.join(root, name), mode, **arguments) as handle:
        handle.write(data)


def binary_repository(tmp_path):
    """Return the root and the sealed identity of a repository with one committed text file."""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    git(root, "init", "-q")
    write(root, "notes.txt", "first line\n")
    git(root, "add", "notes.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )
    return root, sealed


def workspace_of(root, sealed):
    """Return the workspace evidence of a tree against its sealed identity."""
    return kernel.evaluate_workspace(
        kernel.WorkspaceInput(
            recorded=sealed,
            baseRef=sealed.head,
            baseline=kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0)),
        ),
        kernel.SubprocessGitRunner(root),
    )


def test_a_failed_baseline_or_an_unclassifiable_outcome_fails_closed():
    """atelier guards T7: a failed baseline or an unclassifiable outcome fails closed"""

    class UnusedGit:
        root = "."

        def run(self, args):
            assert False, "T7: git ran before the baseline gate: " + " ".join(args)

    # A baseline that did not pass, by exit code, by timeout or by a check that never
    # started, stops the run before git is asked anything.
    recorded = kernel.WorkspaceRecord(branch="main", head="0" * 40)
    for outcome in (kernel.Exit(1), kernel.Timeout(), kernel.SpawnError("no such executable")):
        baseline = kernel.BaselineEvidence(argv=("python3", "-m", "check"), outcome=outcome)
        result = kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=recorded, baseRef="0" * 40, baseline=baseline),
            UnusedGit(),
        )
        assert result.ok is False, "T7: a failed baseline gave " + repr(result)
        assert tuple(error.code for error in result.error) == ("BASELINE_FAILED",), (
            "T7: a failed baseline gave " + repr([error.code for error in result.error])
        )

    # A zero exit is the one baseline that continues, and a receipt that classifies
    # without an error is the one check that passes.
    receipt = kernel.CheckReceipt(
        argv=("python3", "-m", "check"), cwd=".", outcome=kernel.Exit(0), stdout="", stderr=""
    )
    classified = kernel.classify_check(receipt)
    assert classified.error is None, "T7: a zero exit gave " + repr(classified.error)
    assert classified.entry.status == "passed", (
        "T7: a zero exit is " + repr(classified.entry.status)
    )

    # An outcome kind this build cannot classify never passes a check.
    for unknown in ("exit0", 3, {"kind": "exit", "code": 0}, None):
        receipt = kernel.CheckReceipt(
            argv=("python3", "-m", "check"), cwd=".", outcome=unknown, stdout="", stderr=""
        )
        classified = kernel.classify_check(receipt)
        assert classified.entry.status == "failed", (
            "T7: the unknown outcome " + repr(unknown) + " is " + repr(classified.entry.status)
        )
        assert classified.error is not None and classified.error.code == "CHECK_FAILED", (
            "T7: the unknown outcome " + repr(unknown) + " gave " + repr(classified.error)
        )


def test_the_workspace_identity_is_the_sealed_branch_and_head(tmp_path):
    """atelier guards T8: the workspace identity is the sealed branch and HEAD"""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    git(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    git(root, "add", "notes.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    head = git(root, "rev-parse", "HEAD")
    with open(os.path.join(root, "notes.txt"), "a", encoding="utf-8") as handle:
        handle.write("second line\n")
    git_runner = kernel.SubprocessGitRunner(root)
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))

    # A branch or a HEAD that moved away from the sealed identity stops the run.
    for recorded in (
        kernel.WorkspaceRecord(branch="another-branch", head=head),
        kernel.WorkspaceRecord(branch=branch, head="1" * 40),
        kernel.WorkspaceRecord(branch="another-branch", head="1" * 40),
    ):
        result = kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=recorded, baseRef=head, baseline=baseline), git_runner
        )
        assert result.ok is False, "T8: " + repr(recorded) + " gave " + repr(result)
        codes = tuple(error.code for error in result.error)
        moved = int(recorded.branch != branch) + int(recorded.head != head)
        assert codes == ("WORKSPACE_MISMATCH",) * moved, (
            "T8: " + repr(recorded) + " gave " + repr(codes)
        )

    # The sealed identity continues: the same branch at the same HEAD is the
    # workspace the ticket was approved on, and no rejection names it.
    accepted = kernel.evaluate_workspace(
        kernel.WorkspaceInput(
            recorded=kernel.WorkspaceRecord(branch=branch, head=head),
            baseRef=head,
            baseline=baseline,
        ),
        git_runner,
    )
    assert accepted.ok is True, "T8: the sealed identity gave " + repr(accepted)
    assert all(error.code != "WORKSPACE_MISMATCH" for error in accepted.error), (
        "T8: the sealed identity was refused as a mismatch: " + repr(accepted.error)
    )


def test_an_empty_attempt_is_no_implementation_evidence(tmp_path):
    """atelier guards T9: an empty attempt is no implementation evidence"""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    git(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    git(root, "add", "notes.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    git_runner = kernel.SubprocessGitRunner(root)

    def evaluate():
        return kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
            git_runner,
        )

    # A tree with neither a changed nor an untracked file against its base is no
    # evidence that anything was implemented.
    empty = evaluate()
    assert empty.ok is False, "T9: the empty attempt gave " + repr(empty)
    assert tuple(error.code for error in empty.error) == ("EMPTY_DIFF",), (
        "T9: the empty attempt gave " + repr([error.code for error in empty.error])
    )

    # One new file git does not track is already an attempt.
    with open(os.path.join(root, "draft.txt"), "w", encoding="utf-8") as handle:
        handle.write("draft line\n")
    attempted = evaluate()
    assert attempted.ok is True, "T9: the new file gave " + repr(attempted)
    assert attempted.value.untrackedFiles == ("draft.txt",), (
        "T9: the new files are " + repr(attempted.value.untrackedFiles)
    )


def test_whitespace_damage_is_refused_by_name(tmp_path):
    """atelier guards T10: whitespace damage is refused by name"""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    git(root, "init", "-q")
    write(root, "ws.txt", "first line\nsecond line\n")
    write(root, "plain.txt", "plain line\n")
    git(root, "add", "ws.txt", "plain.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    git_runner = kernel.SubprocessGitRunner(root)

    def evaluate():
        return kernel.evaluate_workspace(
            kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
            git_runner,
        )

    def refused(blamed):
        result = evaluate()
        assert result.ok is False, "T10: " + repr(blamed) + " gave " + repr(result)
        assert tuple(error.code for error in result.error) == ("DIFF_INVALID",), (
            "T10: " + repr(blamed) + " gave " + repr([error.code for error in result.error])
        )
        assert result.error[0].paths == (blamed,), (
            "T10: " + repr(blamed) + " blamed " + repr(result.error[0].paths)
        )

    # Trailing whitespace in a tracked file.
    write(root, "ws.txt", "first line\nsecond line  \n")
    refused("ws.txt")
    git(root, "checkout", "--", "ws.txt")

    # Trailing whitespace in a file git does not track yet.
    write(root, "ws-new.txt", "new line  \n")
    refused("ws-new.txt")
    os.remove(os.path.join(root, "ws-new.txt"))

    # The same tree without damage is accepted, so the guard reads the damage
    # and not the attempt itself.
    write(root, "plain.txt", "plain line\nsecond line\n")
    accepted = evaluate()
    assert accepted.ok is True, "T10: the clean attempt gave " + repr(accepted)
    assert accepted.value.diffCheck.output == "", (
        "T10: the clean attempt reports " + repr(accepted.value.diffCheck.output)
    )


def test_a_binary_file_inside_the_tree_under_both_ceilings_is_accepted_by_its_marker(tmp_path):
    """atelier guards T386: a binary file under both ceilings is accepted by its marker"""
    root, sealed = binary_repository(tmp_path)
    write(root, "blob.bin", b"binary\x00bytes")
    accepted = workspace_of(root, sealed)
    assert accepted.ok is True, "T386: the binary under both ceilings gave " + repr(
        accepted.error
    )
    assert "Binary files /dev/null and b/blob.bin differ" in accepted.value.patch, (
        "T386: the patch carries " + repr(accepted.value.patch)
    )
    assert kernel.BINARY_BYTE not in accepted.value.patch, (
        "T386: the patch carries the content of the binary: " + repr(accepted.value.patch)
    )


def test_a_binary_file_over_the_per_file_ceiling_is_refused_with_evidence_too_large(tmp_path):
    """atelier guards T387: a binary file over the per-file ceiling is refused by name"""
    root, sealed = binary_repository(tmp_path)
    write(root, "huge.bin", b"\x00" * (kernel.BINARY_FILE_MAX_BYTES + 1))
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T387: the oversize binary gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
        "T387: the oversize binary gave " + repr([error.code for error in refused.error])
    )
    assert refused.error[0].paths == ("huge.bin",), (
        "T387: the oversize binary blamed " + repr(refused.error[0].paths)
    )


def test_binaries_each_under_the_per_file_ceiling_whose_sum_passes_the_aggregate_are_refused(
    tmp_path,
):
    """atelier guards T388: binaries under the per-file ceiling pass the aggregate"""
    root, sealed = binary_repository(tmp_path)
    names = ("five.bin", "four.bin", "one.bin", "three.bin", "two.bin")
    for name in names:
        write(root, name, b"\x00" * kernel.BINARY_FILE_MAX_BYTES)
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T388: the aggregate of five binaries gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
        "T388: the aggregate of five binaries gave "
        + repr([error.code for error in refused.error])
    )
    assert len(refused.error) == 1, (
        "T388: the aggregate of five binaries gave " + repr(refused.error)
    )
    error = refused.error[0]
    assert tuple(sorted(error.paths)) == names, (
        "T388: the aggregate of five binaries blamed " + repr(error.paths)
    )
    assert str(len(names) * kernel.BINARY_FILE_MAX_BYTES) in error.detail, (
        "T388: the aggregate reason is " + repr(error.detail)
    )
    assert str(kernel.BINARY_TOTAL_MAX_BYTES) in error.detail, (
        "T388: the aggregate reason names no limit: " + repr(error.detail)
    )


def test_a_binary_file_exactly_at_the_per_file_ceiling_is_accepted(tmp_path):
    """atelier guards T389: a binary file exactly at the per-file ceiling is accepted"""
    root, sealed = binary_repository(tmp_path)
    write(root, "limit.bin", b"\x00" * kernel.BINARY_FILE_MAX_BYTES)
    accepted = workspace_of(root, sealed)
    assert accepted.ok is True, "T389: the binary on the ceiling gave " + repr(accepted.error)
    assert "Binary files /dev/null and b/limit.bin differ" in accepted.value.patch, (
        "T389: the patch carries " + repr(accepted.value.patch)
    )


def test_a_binary_path_outside_allowed_paths_is_refused_with_diff_outside_paths(tmp_path):
    """atelier guards T390: a binary path outside the allowed paths is refused by name"""
    root, sealed = binary_repository(tmp_path)
    write(root, "blob.bin", b"binary\x00bytes")
    outcome = kernel.evaluate_implementation(
        kernel.ImplementationInput(
            ticket=kernel.Ticket(
                allowedPaths=("notes.txt",),
                contextPaths=(),
                check=kernel.TicketCheck(argv=("true",), cwd=".", timeoutMs=60000),
            ),
            git=kernel.SubprocessGitRunner(root),
            runner=kernel.SubprocessCommandRunner(root),
            recorded=sealed,
            baseRef=sealed.head,
            baseline=kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0)),
        )
    )
    assert outcome.ok is False, "T390: the binary outside the paths gave " + repr(outcome.ok)
    assert tuple(error.code for error in outcome.error) == ("DIFF_OUTSIDE_PATHS",), (
        "T390: the binary outside the paths gave "
        + repr([error.code for error in outcome.error])
    )
    blamed = tuple(path for error in outcome.error for path in error.paths)
    assert blamed == ("blob.bin",), (
        "T390: the binary outside the paths blamed " + repr(blamed)
    )


def test_whitespace_damage_beside_an_accepted_binary_is_refused_by_name(tmp_path):
    """atelier guards T391: whitespace damage beside an accepted binary is refused by name"""
    root, sealed = binary_repository(tmp_path)
    write(root, "blob.bin", b"binary\x00bytes")
    write(root, "notes.txt", "first line\nsecond line  \n")
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T391: the damaged tree gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("DIFF_INVALID",), (
        "T391: the damaged tree gave " + repr([error.code for error in refused.error])
    )
    assert refused.error[0].paths == ("notes.txt",), (
        "T391: the damaged tree blamed " + repr(refused.error[0].paths)
    )


def test_the_per_file_ceiling_refuses_one_byte_over_one_mebibyte_and_accepts_one_mebibyte(
    tmp_path,
):
    """atelier guards T402: the per-file ceiling refuses one byte over one mebibyte and accepts one"""
    root, sealed = binary_repository(tmp_path)
    write(root, "over.bin", b"\x00" * 1048577)
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T402: the oversize binary gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
        "T402: the oversize binary gave " + repr([error.code for error in refused.error])
    )
    assert refused.error[0].paths == ("over.bin",), (
        "T402: the oversize binary blamed " + repr(refused.error[0].paths)
    )

    os.remove(os.path.join(root, "over.bin"))
    write(root, "exact.bin", b"\x00" * 1048576)
    accepted = workspace_of(root, sealed)
    assert accepted.ok is True, "T402: the binary on the ceiling gave " + repr(accepted.error)
    assert "Binary files /dev/null and b/exact.bin differ" in accepted.value.patch, (
        "T402: the patch carries " + repr(accepted.value.patch)
    )


def test_a_committed_binary_modified_in_the_tree_is_measured_by_its_new_size(tmp_path):
    """atelier guards T403: a committed binary modified in the tree is measured by its new size"""
    root, _ = binary_repository(tmp_path)
    write(root, "blob.bin", b"small\x00binary")
    git(root, "add", "blob.bin")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "binary",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )

    write(root, "blob.bin", b"\x00" * 1048577)
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T403: the grown binary gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
        "T403: the grown binary gave " + repr([error.code for error in refused.error])
    )
    assert refused.error[0].paths == ("blob.bin",), (
        "T403: the grown binary blamed " + repr(refused.error[0].paths)
    )

    write(root, "blob.bin", b"\x00" * 1048575)
    accepted = workspace_of(root, sealed)
    assert accepted.ok is True, "T403: the shrunken binary gave " + repr(accepted.error)
    assert "Binary files a/blob.bin and b/blob.bin differ" in accepted.value.patch, (
        "T403: the patch carries " + repr(accepted.value.patch)
    )


def test_the_aggregate_ceiling_refuses_one_byte_over_four_mebibytes_and_accepts_four(tmp_path):
    """atelier guards T404: the aggregate ceiling refuses one byte over four mebibytes and accepts four"""
    root, sealed = binary_repository(tmp_path)
    for name in ("four.bin", "one.bin", "three.bin", "two.bin"):
        write(root, name, b"\x00" * 1048576)
    accepted = workspace_of(root, sealed)
    assert accepted.ok is True, "T404: the aggregate on the ceiling gave " + repr(
        accepted.error
    )

    write(root, "fifth.bin", b"\x00")
    refused = workspace_of(root, sealed)
    assert refused.ok is False, "T404: the aggregate one byte over gave " + repr(refused.ok)
    assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
        "T404: the aggregate one byte over gave "
        + repr([error.code for error in refused.error])
    )
    assert len(refused.error) == 1, (
        "T404: the aggregate one byte over gave " + repr(refused.error)
    )
    assert tuple(sorted(refused.error[0].paths)) == (
        "fifth.bin",
        "four.bin",
        "one.bin",
        "three.bin",
        "two.bin",
    ), "T404: the aggregate one byte over blamed " + repr(refused.error[0].paths)


def test_evidence_over_its_ceiling_is_refused_and_never_truncated(tmp_path):
    """atelier guards T11: evidence over its ceiling is refused and never truncated"""

    class FixtureCommandRunner:
        """A check runner whose two streams are the size the case needs to measure."""

        def __init__(self, root, stdout="", stderr=""):
            self.root = root
            self.stdout = stdout
            self.stderr = stderr

        def run(self, request):
            return kernel.CommandResult(
                outcome=kernel.Exit(0), stdout=self.stdout, stderr=self.stderr
            )

    root = str(tmp_path / "repo")
    os.mkdir(root)

    # A diff one byte over the diff ceiling is refused, not cut down to size.
    git(root, "init", "-q")
    with open(os.path.join(root, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("first line\n")
    git(root, "add", "notes.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )
    baseline = kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0))
    with open(os.path.join(root, "overflow.txt"), "w", encoding="utf-8") as handle:
        handle.write("a" * 262145 + "\n")
    result = kernel.evaluate_workspace(
        kernel.WorkspaceInput(recorded=sealed, baseRef=sealed.head, baseline=baseline),
        kernel.SubprocessGitRunner(root),
    )
    assert result.ok is False, (
        "T11: the oversize diff was accepted: "
        + repr([error.code for error in result.error])
        + " with "
        + repr(kernel.byte_size(result.value.patch) if result.value else 0)
        + " bytes of patch"
    )
    assert tuple(error.code for error in result.error) == ("EVIDENCE_TOO_LARGE",), (
        "T11: the oversize diff gave " + repr([error.code for error in result.error])
    )
    assert result.value is None, "T11: the oversize diff kept evidence instead of refusing"

    # Each stream of a check is measured against its own limit, and a stream that
    # sits exactly on the limit is kept whole.
    check_of_ticket = kernel.TicketCheck(argv=("python3", "-V"), cwd=".", timeoutMs=1000)
    for stream in ("stdout", "stderr"):
        runner = FixtureCommandRunner(root, **{stream: "a" * 1048577})
        refused = kernel.run_check(check_of_ticket, runner)
        assert refused.ok is False, "T11: the oversize " + stream + " gave " + repr(refused)
        assert tuple(error.code for error in refused.error) == ("EVIDENCE_TOO_LARGE",), (
            "T11: the oversize " + stream + " gave " + repr([error.code for error in refused.error])
        )
    exact = FixtureCommandRunner(root, stdout="a" * 1048576)
    kept = kernel.run_check(check_of_ticket, exact)
    assert kept.ok is True, "T11: the stream on the limit gave " + repr(kept)
    assert kernel.byte_size(kept.value.stdout) == 1048576, (
        "T11: the stream on the limit became " + repr(kernel.byte_size(kept.value.stdout))
    )


def test_the_path_policy_names_every_offender_and_context_paths_wins():
    """atelier guards T12: the path policy names every offender and contextPaths wins"""
    allowed = ("skills/coding/pablo-atelier/scripts", "docs/guide.md")
    context = ("docs/guide.md", "docs/guide-notes.md")
    inside = "skills/coding/pablo-atelier/scripts/atelier_kernel.py"
    # A sibling directory that only shares the text of the allowed path: a prefix
    # comparison accepts it, containment does not.
    lookalike = "skills/coding/pablo-atelier/scripts-old/atelier_kernel.py"
    both_lists = "docs/guide.md"
    result = kernel.evaluate_path_policy(
        kernel.PathPolicyInput(
            allowedPaths=allowed,
            contextPaths=context,
            changedFiles=(inside, lookalike, both_lists),
        )
    )
    assert result.ok is False, "T12: the offending attempt gave " + repr(result)
    assert tuple(error.code for error in result.error) == ("DIFF_OUTSIDE_PATHS",) * 2, (
        "T12: the offending attempt gave " + repr([error.code for error in result.error])
    )
    assert tuple(path for error in result.error for path in error.paths) == (
        lookalike,
        both_lists,
    ), (
        "T12: the policy blamed "
        + repr(tuple(path for error in result.error for path in error.paths))
    )
    assert "contextPaths" in result.error[1].detail, (
        "T12: a path in both lists was blamed as " + repr(result.error[1].detail)
    )

    # A change that stays inside the scope is accepted, and the value is empty.
    clean = kernel.evaluate_path_policy(
        kernel.PathPolicyInput(
            allowedPaths=allowed,
            contextPaths=context,
            changedFiles=(inside, "docs/nested.md"),
        )
    )
    assert clean.ok is False, "T12: docs/nested.md is outside the two lists: " + repr(clean)
    accepted = kernel.evaluate_path_policy(
        kernel.PathPolicyInput(allowedPaths=allowed, contextPaths=context, changedFiles=(inside,))
    )
    assert accepted.ok is True, "T12: the contained attempt gave " + repr(accepted)
    assert accepted.value == (), "T12: the contained attempt returned " + repr(accepted.value)


def test_a_valid_attempt_leaves_complete_evidence_and_an_exact_receipt(tmp_path):
    """atelier guards T13: a valid attempt leaves complete evidence and an exact receipt"""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    git(root, "init", "-q")
    write(root, "notes.txt", "first line\n")
    write(root, "draft.txt", "draft line\n")
    git(root, "add", "notes.txt")
    git(
        root,
        "-c",
        "user.name=atelier",
        "-c",
        "user.email=atelier",
        "commit",
        "-q",
        "-m",
        "base",
    )
    sealed = kernel.WorkspaceRecord(
        branch=git(root, "rev-parse", "--abbrev-ref", "HEAD"),
        head=git(root, "rev-parse", "HEAD"),
    )
    write(root, "notes.txt", "first line\nsecond line\n")
    runner = kernel.SubprocessCommandRunner(root)

    def ticket_with(check):
        return kernel.Ticket(
            allowedPaths=("notes.txt", "draft.txt"),
            contextPaths=(),
            check=check,
        )

    def evaluate(check):
        return kernel.evaluate_implementation(
            kernel.ImplementationInput(
                ticket=ticket_with(check),
                git=kernel.SubprocessGitRunner(root),
                runner=runner,
                recorded=sealed,
                baseRef=sealed.head,
                baseline=kernel.BaselineEvidence(argv=("true",), outcome=kernel.Exit(0)),
            )
        )

    # A green, bounded check over a tracked and a new file is complete evidence.
    green = kernel.TicketCheck(
        argv=(
            "python3",
            "-c",
            "import sys; print(\"checked\"); print(\"warn\", file=sys.stderr)",
        ),
        cwd=".",
        timeoutMs=60000,
    )
    outcome = evaluate(green)
    assert outcome.ok is True, "T13: the green attempt gave " + repr(outcome.error)
    assert outcome.error == (), "T13: the green attempt gave " + repr(outcome.error)
    evidence = outcome.evidence
    assert evidence.diff is not None, "T13: the evidence carries no diff"
    assert evidence.diff.files == ("draft.txt", "notes.txt"), (
        "T13: the evidence names " + repr(evidence.diff.files)
    )
    for fragment in ("+++ b/notes.txt", "+++ b/draft.txt", "+second line", "+draft line"):
        assert fragment in evidence.diff.patch, (
            "T13: the patch does not carry " + repr(fragment)
        )
    assert (
        evidence.diff.sha256
        == hashlib.sha256(evidence.diff.patch.encode("utf-8")).hexdigest()
    ), "T13: the patch hash is " + repr(evidence.diff.sha256)
    receipt = evidence.ticketCheck
    assert receipt is not None, "T13: the evidence carries no check receipt"
    assert receipt.argv == green.argv, "T13: the receipt argv is " + repr(receipt.argv)
    assert receipt.cwd == root, "T13: the receipt cwd is " + repr(receipt.cwd)
    assert receipt.stdout == "checked\n", "T13: the receipt stdout is " + repr(receipt.stdout)
    assert receipt.stderr == "warn\n", "T13: the receipt stderr is " + repr(receipt.stderr)
    assert isinstance(receipt.outcome, kernel.Exit) and receipt.outcome.code == 0, (
        "T13: the receipt outcome is " + repr(receipt.outcome)
    )
    assert evidence.guard.status == "passed", (
        "T13: the guard status is " + repr(evidence.guard.status)
    )
    assert tuple(entry.name for entry in evidence.guard.checks) == (
        "workspace",
        "path-policy",
        "ticket-check",
    ), "T13: the guard checks are " + repr([entry.name for entry in evidence.guard.checks])

    # A check that exits non-zero refuses the attempt.
    failed = evaluate(
        kernel.TicketCheck(
            argv=("python3", "-c", "import sys; sys.exit(3)"), cwd=".", timeoutMs=60000
        )
    )
    assert failed.ok is False, "T13: the exit 3 attempt gave " + repr(failed.ok)
    assert tuple(error.code for error in failed.error) == ("CHECK_FAILED",), (
        "T13: the exit 3 attempt gave " + repr([error.code for error in failed.error])
    )

    # A check that passes its limit is stopped, and the child never survives it.
    sleeper = (
        "python3",
        "-c",
        "import os, sys, time; print(os.getpid(), flush=True); time.sleep(10)",
    )
    started = time.monotonic()
    timed_out = evaluate(kernel.TicketCheck(argv=sleeper, cwd=".", timeoutMs=200))
    elapsed = time.monotonic() - started
    assert timed_out.ok is False, "T13: the timeout attempt gave " + repr(timed_out.ok)
    assert tuple(error.code for error in timed_out.error) == ("CHECK_TIMEOUT",), (
        "T13: the timeout attempt gave " + repr([error.code for error in timed_out.error])
    )
    assert elapsed < 10.0, "T13: the timeout waited " + repr(round(elapsed, 1)) + " seconds"
    child = int(timed_out.evidence.ticketCheck.stdout.split()[0])
    try:
        os.kill(child, 0)
    except ProcessLookupError:
        dead = True
    else:
        dead = False
    assert dead, "T13: the child " + repr(child) + " survived the timeout"

    # A check whose executable does not exist never started, and never passes.
    missing = evaluate(
        kernel.TicketCheck(argv=("atelier-no-such-executable",), cwd=".", timeoutMs=1000)
    )
    assert missing.ok is False, "T13: the missing executable gave " + repr(missing.ok)
    assert tuple(error.code for error in missing.error) == ("CHECK_FAILED",), (
        "T13: the missing executable gave " + repr([error.code for error in missing.error])
    )


def test_the_objective_recheck_reports_the_current_red_and_the_current_green(tmp_path):
    """atelier guards T14: the objective recheck reports the current red and the current green"""
    root = str(tmp_path / "repo")
    os.mkdir(root)
    check_of_ticket = kernel.TicketCheck(
        argv=(
            "python3",
            "-c",
            "import sys; data = open(\"state.txt\").read().strip();"
            " print(\"observed:\" + data); sys.exit(0 if data == \"ok\" else 1)",
        ),
        cwd=".",
        timeoutMs=60000,
    )
    ticket = kernel.Ticket(
        allowedPaths=("state.txt",),
        contextPaths=(),
        check=check_of_ticket,
    )
    runner = kernel.SubprocessCommandRunner(root)

    # The workspace is broken now: the receipt says so and carries what it saw.
    write(root, "state.txt", "broken\n")
    red = kernel.recheck_objective(ticket, runner)
    assert red.ok is True, "T14: the red recheck gave " + repr(red)
    assert red.value is not None, "T14: the red recheck carries no receipt"
    assert red.value.status == "failed", "T14: the red recheck is " + repr(red.value.status)
    assert red.value.check.stdout == "observed:broken\n", (
        "T14: the red receipt stdout is " + repr(red.value.check.stdout)
    )
    assert isinstance(red.value.check.outcome, kernel.Exit) and red.value.check.outcome.code == 1, (
        "T14: the red receipt outcome is " + repr(red.value.check.outcome)
    )

    # The workspace was corrected: a second recheck runs the check again instead
    # of reporting the receipt it kept.
    write(root, "state.txt", "ok\n")
    green = kernel.recheck_objective(ticket, runner)
    assert green.ok is True, "T14: the green recheck gave " + repr(green)
    assert green.value is not None, "T14: the green recheck carries no receipt"
    assert green.value.status == "passed", (
        "T14: the green recheck is " + repr(green.value.status)
    )
    assert green.value.check.stdout == "observed:ok\n", (
        "T14: the green receipt stdout is " + repr(green.value.check.stdout)
    )
    assert green.value.check.stdout != red.value.check.stdout, (
        "T14: the green receipt reused the stale output " + repr(green.value.check.stdout)
    )
    assert (
        isinstance(green.value.check.outcome, kernel.Exit)
        and green.value.check.outcome.code == 0
    ), "T14: the green receipt outcome is " + repr(green.value.check.outcome)


def marker_runs(path):
    """Return how many times the check of one case appended its marker."""
    if not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as handle:
        return len(handle.read().splitlines())


def test_the_attempt_check_runs_once_and_the_receipt_names_its_tree(run, tmp_path, monkeypatch):
    """atelier guards T18: the attempt check runs once and the receipt names its tree"""
    operation_environment(monkeypatch)
    size = 64
    marker = os.path.join(str(tmp_path), "check-runs.txt")
    check_argv = (
        "python3",
        "-c",
        "open(" + repr(marker) + ", 'a', encoding='utf-8').write('run\\n')",
    )
    ctx = open_run(run, str(tmp_path), check_argv=check_argv)
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T18: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    dispatched(run, ctx)
    write_step(ctx)

    # The guard of the attempt runs the approved check once, so the marker of the
    # check counts one more run and no more than one.
    before = marker_runs(marker)
    status, output, error = guard_attempt(run, ctx)
    assert status == 0, (
        "T18: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    after = marker_runs(marker)
    assert after == before + 1, (
        "T18: the guard ran the check " + str(after - before) + " times instead of once"
    )

    # The receipt of the attempt names the tree the check measured, so a later
    # step reuses the receipt of an unchanged tree without running it again.
    attempt = document_of(ctx["run"])["attempt"]
    tree = attempt.get("tree")
    assert isinstance(tree, dict), "T18: the attempt sealed " + repr(tree)
    assert tuple(tree) == (
        "base",
        "head",
        "diffSha256",
        "paths",
        "checkSha256",
        "clean",
    ), "T18: the sealed tree carries " + repr(tuple(tree))
    assert tree["base"] == attempt["baseHead"] == ctx["head"], (
        "T18: the sealed base is " + repr(tree["base"]) + " over " + repr(attempt["baseHead"])
    )
    assert tree["head"] == git(ctx["repo"], "rev-parse", "HEAD"), (
        "T18: the sealed head is " + repr(tree["head"])
    )
    assert tree["paths"] == ["src/example.py"], (
        "T18: the sealed paths are " + repr(tree["paths"])
    )
    assert isinstance(tree["diffSha256"], str) and len(tree["diffSha256"]) == size, (
        "T18: the sealed diff hash is " + repr(tree["diffSha256"])
    )
    assert isinstance(tree["checkSha256"], str) and len(tree["checkSha256"]) == size, (
        "T18: the sealed check hash is " + repr(tree["checkSha256"])
    )
    assert tree["clean"] is True, (
        "T18: the tree the closed attempt was measured on is " + repr(tree["clean"])
    )


def test_the_batch_attempt_is_measured_against_the_union_of_its_steps(run, tmp_path):
    """atelier guards T43: the batch attempt is measured against the union of its steps"""
    base = str(tmp_path)
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src/one.py",), ("src/two.py",)],
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T43: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T43: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)

    # A change on a path the union covers never leaves the batch.
    with open(os.path.join(ctx["repo"], "src", "one.py"), "w", encoding="utf-8") as handle:
        handle.write("def one():\n    return 1\n")
    outside = os.path.join(ctx["repo"], "src", "three.py")
    with open(outside, "w", encoding="utf-8") as handle:
        handle.write("def three():\n    return 3\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, "T43: the guard over the offender exited " + str(status) + ": " + repr(output)
    assert printed_code(output) == "DIFF_OUTSIDE_PATHS", (
        "T43: the offender carries " + repr(printed_code(output))
    )
    assert json.loads(output)["receipts"][-1]["paths"] == ["src/three.py"], (
        "T43: the offender blames " + repr(json.loads(output)["receipts"][-1]["paths"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T43: the refused guard left " + repr(document["state"])
    )
    assert [row["number"] for row in document["attempt"]["steps"]] == [1, 2], (
        "T43: the refused guard left the attempt sealing " + repr(document["attempt"]["steps"])
    )

    # Without the offender the same batch passes once each step changed its own path.
    os.remove(outside)
    with open(os.path.join(ctx["repo"], "src", "two.py"), "w", encoding="utf-8") as handle:
        handle.write("def two():\n    return 2\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-2")
    assert status == 0, "T43: the union guard exited " + str(status) + ": " + repr(output)
    document = document_of(ctx["run"])
    assert document["attempt"]["paths"] == ["src/one.py", "src/two.py"], (
        "T43: the union guard measured " + repr(document["attempt"]["paths"])
    )
    assert document["attempt"]["tree"]["paths"] == ["src/one.py", "src/two.py"], (
        "T43: the union guard sealed " + repr(document["attempt"]["tree"])
    )


def test_the_guard_measures_each_repository_against_the_union_of_the_paths_its_sealed_steps_declare_there(
    run, tmp_path
):
    """atelier guards T14: each repository is measured against the union of the paths its steps declare"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T14: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T14: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)

    # Each repository changes a path its own sealed step declares.
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-a"], "src"), "x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-b"], "lib"), "y.py", "def y():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T14: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T14: the guard left " + repr(document["state"])
    trees = document["attempt"].get("trees")
    assert isinstance(trees, dict), "T14: the attempt sealed " + repr(trees)
    assert sorted(trees) == ["repo-a", "repo-b"], (
        "T14: the attempt sealed one tree per " + repr(sorted(trees))
    )
    assert trees["repo-a"]["paths"] == ["src/x.py"], (
        "T14: the tree of repo-a measured " + repr(trees["repo-a"])
    )
    assert trees["repo-b"]["paths"] == ["lib/y.py"], (
        "T14: the tree of repo-b measured " + repr(trees["repo-b"])
    )


def test_the_refactor_manifest_is_refused_naming_the_repository_that_stands_at_another_base(
    run, tmp_path
):
    """atelier guards T7: the refactor manifest is measured against every declared repository"""
    ctx = refactor_pair_committed(run, str(tmp_path))
    refactor_pair_selected(run, ctx)
    manifest = refactor_pair_manifest(ctx, [intent_step(1, ("lib",), repo="repo-b")])
    staged = read_json(manifest)
    staged["workspaces"][1]["baseCommit"] = ctx["heads"]["repo-b"]
    write_json(manifest, staged)
    status, output, error = change(
        run,
        ctx["run"],
        "refactor-plan",
        "--plan",
        staged_refactor_plan(ctx, paths=[("lib",)]),
        "--manifest",
        manifest,
        request_id="F-4",
    )
    assert status == 1, (
        "T7: the refactor plan over another base exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    assert printed_code(output) == "WORKSPACE_MISMATCH", (
        "T7: the refactor plan over another base carries " + repr(printed_code(output))
    )
    receipt = json.loads(output)
    assert receipt["reason"].startswith("repo-b: "), (
        "T7: the refused refactor plan reasons " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "refactor-open", (
        "T7: the refused refactor plan left the run in " + repr(document["state"])
    )


def test_a_change_in_a_repository_outside_its_declared_paths_is_refused_with_diff_outside_paths(
    run, tmp_path
):
    """atelier guards T15: a change outside the paths its repository declares is refused by name"""
    base = str(tmp_path)
    ctx = open_repository_plan(
        run,
        base,
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T15: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T15: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)

    # repo-a changes a path it declares and repo-b changes one no step of repo-b declares.
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-a"], "src"), "x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "other"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-b"], "other"), "z.py", "def z():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 1, (
        "T15: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "DIFF_OUTSIDE_PATHS", (
        "T15: the guard carries " + repr(receipt["code"])
    )
    assert receipt["paths"] == ["other/z.py"], (
        "T15: the guard blames " + repr(receipt["paths"])
    )
    entries = [
        entry
        for entry in receipt["guard"]["checks"]
        if entry["detail"].startswith("repo-b: ")
    ]
    assert len(entries) == 1, (
        "T15: the guard records " + repr(receipt["guard"]["checks"])
    )
    assert "other/z.py" in entries[0]["detail"], (
        "T15: the entry of repo-b is " + repr(entries[0])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T15: the refused guard left " + repr(document["state"])
    )
    assert [row["number"] for row in document["attempt"]["steps"]] == [1, 2], (
        "T15: the refused guard left the attempt sealing " + repr(document["attempt"]["steps"])
    )


def test_the_approved_check_runs_once_in_each_repository_the_attempt_touches(run, tmp_path):
    """atelier guards T16: the approved check runs once in each repository of the attempt"""
    base = str(tmp_path)
    marker = os.path.join(base, "check-cwds.txt")
    check_argv = (
        "python3",
        "-c",
        "import os; open("
        + repr(marker)
        + ", 'a', encoding='utf-8').write(os.getcwd() + '\\n')",
    )
    ctx = open_repository_plan(
        run,
        base,
        check_argv,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T16: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T16: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)

    # Each repository changes a path its own sealed step declares.
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-a"], "src"), "x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-b"], "lib"), "y.py", "def y():\n    return 1\n")
    with open(marker, encoding="utf-8") as handle:
        baseline_lines = handle.read().splitlines()
    assert sorted(baseline_lines) == sorted(
        os.path.realpath(directory) for directory in ctx["repos"].values()
    ), "T16: the baseline recorded " + repr(baseline_lines)
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T16: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    with open(marker, encoding="utf-8") as handle:
        guard_lines = handle.read().splitlines()
    assert guard_lines == baseline_lines + baseline_lines, (
        "T16: the guard recorded " + repr(guard_lines) + " after " + repr(baseline_lines)
    )
    for name, directory in ctx["repos"].items():
        assert guard_lines.count(os.path.realpath(directory)) == 2, (
            "T16: the check ran "
            + str(guard_lines.count(os.path.realpath(directory)))
            + " time(s) in "
            + name
        )


def test_the_guard_of_an_attempt_runs_the_check_of_the_repository_each_step_names(run, tmp_path):
    """atelier guards T14: the guard of an attempt runs the check of the repository each step names"""
    base = str(tmp_path)

    def marker_vector(marker, tag):
        """One check that records the root it ran from and passes."""
        return (
            "python3",
            "-c",
            "import os; open("
            + repr(marker)
            + ", 'a', encoding='utf-8').write('"
            + tag
            + " ' + os.path.realpath(os.getcwd()) + '\\n')",
        )

    marker = os.path.join(base, "guard-cwds.txt")
    argv_a = marker_vector(marker, "a")
    argv_b = marker_vector(marker, "b")
    ctx = open_repository_plan(
        run,
        os.path.join(base, "green"),
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": argv_b},
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, (
        "T14: the baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, (
            "T14: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        )
        staged_report(ctx, number)
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-a"], "src"), "x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    write(os.path.join(ctx["repos"]["repo-b"], "lib"), "y.py", "def y():\n    return 1\n")
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, (
        "T14: the guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    document = document_of(ctx["run"])
    assert document["state"] == "guarded", "T14: the guard left " + repr(document["state"])
    measured = [
        receipt for receipt in document["receipts"] if receipt.get("requested") == "guard"
    ][-1]
    details = {
        "repo-a": [
            entry["detail"]
            for entry in measured["guard"]["checks"]
            if entry["detail"].startswith("repo-a: ")
        ],
        "repo-b": [
            entry["detail"]
            for entry in measured["guard"]["checks"]
            if entry["detail"].startswith("repo-b: ")
        ],
    }
    assert any(" ".join(argv_a) in detail for detail in details["repo-a"]), (
        "T14: the guard of repo-a ran " + repr(details["repo-a"])
    )
    assert any(" ".join(argv_b) in detail for detail in details["repo-b"]), (
        "T14: the guard of repo-b ran " + repr(details["repo-b"])
    )
    assert all(" ".join(argv_b) not in detail for detail in details["repo-a"]), (
        "T14: the guard of repo-a ran the check of repo-b: " + repr(details["repo-a"])
    )
    assert all(" ".join(argv_a) not in detail for detail in details["repo-b"]), (
        "T14: the guard of repo-b ran the check of repo-a: " + repr(details["repo-b"])
    )
    with open(marker, encoding="utf-8") as handle:
        ran = handle.read().splitlines()
    roots = {
        tag: tag_value
        for tag, tag_value in (
            line.split(" ", 1) for line in ran
        )
    }
    for name, tag in (("repo-a", "a"), ("repo-b", "b")):
        assert roots[tag] == os.path.realpath(ctx["repos"][name]), (
            "T14: the check of " + name + " ran in " + repr(roots[tag])
        )
    assert len(ran) == 4, "T14: the checks ran " + repr(ran)

    # A check that turns red after the change turns the guard of its repository red.
    red_base = os.path.join(base, "red")
    red_argv_b = (
        "python3",
        "-c",
        "import pathlib, sys; sys.exit(1 if pathlib.Path('lib/y.py').exists() else 0)",
    )
    red = open_repository_plan(
        run,
        red_base,
        None,
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
        checks={"repo-a": argv_a, "repo-b": red_argv_b},
    )
    status, output, error = baseline_of(run, red)
    assert status == 0, (
        "T14: the baseline of the red run exited "
        + str(status)
        + ": "
        + repr(output)
        + " "
        + repr(error)
    )
    for number in (1, 2):
        status, output, error = change(
            run, red["run"], "implement-start", "--step", str(number), request_id="I-2-" + str(number)
        )
        assert status == 0, (
            "T14: step " + str(number) + " of the red run exited " + str(status) + ": " + repr(output)
        )
        staged_report(red, number)
    os.makedirs(os.path.join(red["repos"]["repo-a"], "src"), exist_ok=True)
    write(os.path.join(red["repos"]["repo-a"], "src"), "x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(red["repos"]["repo-b"], "lib"), exist_ok=True)
    write(os.path.join(red["repos"]["repo-b"], "lib"), "y.py", "def y():\n    return 1\n")
    status, output, error = change(run, red["run"], "step-close", request_id="G-2")
    assert status == 1, (
        "T14: the red guard exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    receipt = json.loads(output)["receipts"][-1]
    assert receipt["code"] == "CHECK_FAILED", "T14: the red guard carries " + repr(receipt["code"])
    assert receipt["reason"].startswith("repo-b: "), (
        "T14: the red guard reasons " + repr(receipt["reason"])
    )
    assert " ".join(red_argv_b) in receipt["reason"], (
        "T14: the red guard reasons " + repr(receipt["reason"])
    )
    assert document_of(red["run"])["state"] == "implementation-recorded", (
        "T14: the red guard left " + repr(document_of(red["run"])["state"])
    )


def recorded_code_step(run, base, paths=("src/example.py",), agent=None):
    """A baselined run whose step 1 is open, reported and edited on the first of `paths`."""
    ctx = open_plan(
        run, base, ("python3", "-V"), ("src",), (), [paths], agent=agent
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "implement-start exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    write(ctx["repo"], paths[0], "def example():\n    return 1\n")
    return ctx


def sealed_certificate_path(ctx, step=1):
    """The certificate path the open attempt seals for one step."""
    return document_of(ctx["run"])["attempt"]["steps"][step - 1]["staging"]["certificate"]


def refused_close(run, ctx, code, request_id="G-1", certify=False):
    """Close the attempt, assert the refusal `code` and return its printed receipt."""
    status, output, error = change(
        run, ctx["run"], "step-close", request_id=request_id, certify=certify
    )
    assert status == 1, (
        code + ": the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )
    assert printed_code(output) == code, (
        code + ": the close printed " + repr(printed_code(output))
    )
    return json.loads(output)["receipts"][-1]


def test_a_code_step_without_its_certificate_is_refused_before_any_commit(run, tmp_path):
    """atelier guards T488: a code-implementer step without its certificate is refused CERTIFICATE_MISSING"""
    ctx = recorded_code_step(run, str(tmp_path))
    sealed = sealed_certificate_path(ctx)
    assert not os.path.exists(sealed), "T488: the certificate is already at " + sealed
    receipt = refused_close(run, ctx, "CERTIFICATE_MISSING")
    assert "step 1" in receipt["reason"] and sealed in receipt["reason"], (
        "T488: the refusal reads " + repr(receipt["reason"])
    )
    document = document_of(ctx["run"])
    assert document["state"] == "implementation-recorded", (
        "T488: the refused close left " + repr(document["state"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") == ctx["head"], (
        "T488: the refused close moved HEAD"
    )
    guards = [row for row in document["receipts"] if row.get("requested") == "guard"]
    assert guards and guards[-1]["code"] == "CERTIFICATE_MISSING", (
        "T488: the stored guard receipts are " + repr(guards)
    )
    assert all(row.get("requested") != "commit" for row in document["receipts"]), (
        "T488: the refused close wrote a commit receipt"
    )


def staged_certificate_of(ctx, step=1):
    """Stage the valid certificates of the open attempt and return the parsed one of one step."""
    stage_certificates(ctx["run"])
    with open(sealed_certificate_path(ctx, step), "rb") as handle:
        return json.loads(handle.read().decode("utf-8"))


def write_certificate(ctx, document, step=1):
    """Write one certificate document, or raw bytes, at the path the step seals."""
    data = document if isinstance(document, bytes) else json.dumps(document).encode("utf-8")
    with open(sealed_certificate_path(ctx, step), "wb") as handle:
        handle.write(data)


def test_an_accepted_certificate_passes_the_guard_and_the_step_commits(run, tmp_path):
    """atelier guards T487: an accepted certificate passes the guard and the step commits"""
    ctx = recorded_code_step(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-1")
    assert status == 0, "T487: the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    receipts = json.loads(output)["receipts"]
    assert receipts[-1]["requested"] == "commit" and receipts[-1]["code"] is None, (
        "T487: the close ended with " + repr(receipts[-1])
    )
    guard = next(row for row in receipts if row["requested"] == "guard")
    entries = [entry for entry in guard["guard"]["checks"] if entry["name"] == "certificate"]
    assert len(entries) == 1 and entries[0]["status"] == "passed", (
        "T487: the guard records " + repr(guard["guard"]["checks"])
    )
    assert git(ctx["repo"], "rev-parse", "HEAD") != ctx["head"], "T487: the step did not commit"


def test_a_certificate_anywhere_but_the_sealed_path_is_never_read(run, tmp_path):
    """atelier guards T489: a certificate anywhere but the sealed path is never read"""
    ctx = recorded_code_step(run, str(tmp_path))
    valid = staged_certificate_of(ctx)
    os.remove(sealed_certificate_path(ctx))
    for parts in (("certificate.json",), ("step-1", "other.json")):
        path = os.path.join(ctx["run"], "staging", *parts)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(valid, handle)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISSING")
    assert sealed_certificate_path(ctx) in receipt["reason"], (
        "T489: the refusal reads " + repr(receipt["reason"])
    )


def test_a_worker_step_closes_without_a_certificate(run, tmp_path):
    """atelier guards T490: a worker step closes without a certificate"""
    ctx = open_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        ("src", "docs"),
        (),
        [("docs/step-1.md",)],
        seam="none",
        tests="none",
        fragment="docs/step-1.md",
        agent="worker",
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T490: the baseline exited " + str(status) + ": " + repr(output)
    status, output, error = change(
        run, ctx["run"], "implement-start", "--step", "1", request_id="I-1"
    )
    assert status == 0, "T490: implement-start exited " + str(status) + ": " + repr(output)
    staged_report(ctx, 1)
    os.makedirs(os.path.join(ctx["repo"], "docs"), exist_ok=True)
    write(ctx["repo"], "docs/step-1.md", "the fragment\n")
    status, output, error = change(
        run, ctx["run"], "step-close", request_id="G-1", certify=False
    )
    assert status == 0, "T490: the close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    guard = next(row for row in json.loads(output)["receipts"] if row["requested"] == "guard")
    assert [entry["name"] for entry in guard["guard"]["checks"] if entry["name"] == "certificate"] == [], (
        "T490: the guard records " + repr(guard["guard"]["checks"])
    )


def test_an_unreadable_certificate_is_invalid_naming_the_defect(run, tmp_path):
    """atelier guards T491: an unreadable certificate is CERTIFICATE_INVALID naming the defect"""
    ctx = recorded_code_step(run, str(tmp_path))
    valid = staged_certificate_of(ctx)
    foreign = dict(valid, signature="x")
    escaping = json.loads(json.dumps(valid))
    escaping["subject"][0]["name"] = "../x.py"
    cases = (
        ("G-1", b"{", "JSON"),
        ("G-2", foreign, "signature"),
        ("G-3", escaping, "../x.py"),
    )
    for request_id, document, needle in cases:
        write_certificate(ctx, document)
        receipt = refused_close(run, ctx, "CERTIFICATE_INVALID", request_id, certify=False)
        assert needle in receipt["reason"], (
            "T491: the refusal of " + request_id + " reads " + repr(receipt["reason"])
        )


def test_a_base_commit_other_than_the_repository_base_head_is_a_mismatch(run, tmp_path):
    """atelier guards T492: a base commit other than baseHeads of the repository is a mismatch naming both commits"""
    ctx = recorded_code_step(run, str(tmp_path))
    document = staged_certificate_of(ctx)
    other = "f" * 40
    document["predicate"]["baseCommit"] = other
    write_certificate(ctx, document)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH")
    assert other in receipt["reason"] and ctx["head"] in receipt["reason"], (
        "T492: the refusal reads " + repr(receipt["reason"])
    )


def test_a_subject_row_that_changed_or_is_absent_is_a_mismatch_naming_the_path(run, tmp_path):
    """atelier guards T493: a subject row whose bytes changed or whose file is absent is a mismatch naming the path"""
    ctx = recorded_code_step(run, str(tmp_path), paths=("src/example.py", "src/ghost.py"))
    staged_certificate_of(ctx)
    write(ctx["repo"], "src/example.py", "def example():\n    return 2\n")
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH", "G-1", certify=False)
    assert receipt["paths"] == ["src/example.py"], (
        "T493: the changed row blames " + repr(receipt["paths"])
    )
    document = staged_certificate_of(ctx)
    document["subject"].append(
        {"digest": {"sha256": "0" * 64}, "name": "src/ghost.py"}
    )
    write_certificate(ctx, document)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH", "G-2", certify=False)
    assert receipt["paths"] == ["src/ghost.py"], (
        "T493: the absent row blames " + repr(receipt["paths"])
    )


def test_the_certificate_of_a_step_binds_to_the_base_head_of_its_own_repository(run, tmp_path):
    """atelier guards T494: the certificate of a step binds to the base head of its own repository"""
    ctx = open_repository_plan(
        run,
        str(tmp_path),
        ("python3", "-V"),
        [("repo-a", ("src",)), ("repo-b", ("lib",))],
        area=("src", "lib"),
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "T494: the baseline exited " + str(status) + ": " + repr(output)
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, "T494: step " + str(number) + " exited " + str(status) + ": " + repr(output)
        staged_report(ctx, number)
    os.makedirs(os.path.join(ctx["repos"]["repo-a"], "src"), exist_ok=True)
    write(ctx["repos"]["repo-a"], "src/x.py", "def x():\n    return 1\n")
    os.makedirs(os.path.join(ctx["repos"]["repo-b"], "lib"), exist_ok=True)
    write(ctx["repos"]["repo-b"], "lib/y.py", "def y():\n    return 1\n")
    document = staged_certificate_of(ctx, 2)
    foreign = "c" * 40
    document["predicate"]["baseCommit"] = foreign
    write_certificate(ctx, document, 2)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH")
    assert receipt["reason"].startswith("repo-b: "), (
        "T494: the refusal reads " + repr(receipt["reason"])
    )
    assert ctx["heads"]["repo-b"] in receipt["reason"] and foreign in receipt["reason"], (
        "T494: the refusal reads " + repr(receipt["reason"])
    )


def recorded_batch(run, base):
    """A baselined run whose steps 1 and 2 are open, reported and edited on src/one.py and src/two.py."""
    ctx = open_plan(
        run,
        base,
        ("python3", "-V"),
        ("src",),
        (),
        [("src/one.py",), ("src/two.py",)],
        depends=["none", "none"],
    )
    status, output, error = baseline_of(run, ctx)
    assert status == 0, "baseline exited " + str(status) + ": " + repr(output) + " " + repr(error)
    for number in (1, 2):
        status, output, error = change(
            run, ctx["run"], "implement-start", "--step", str(number), request_id="I-1-" + str(number)
        )
        assert status == 0, "step " + str(number) + " exited " + str(status) + ": " + repr(output)
        staged_report(ctx, number)
    os.makedirs(os.path.join(ctx["repo"], "src"), exist_ok=True)
    write(ctx["repo"], "src/one.py", "def one():\n    return 1\n")
    write(ctx["repo"], "src/two.py", "def two():\n    return 1\n")
    return ctx


def test_in_a_batch_of_two_steps_each_certificate_binds_only_its_own_paths(run, tmp_path):
    """atelier guards T501: in a batch of two steps in one repository each certificate binds only its own paths"""
    ctx = recorded_batch(run, str(tmp_path))
    staged_certificate_of(ctx)
    write(ctx["repo"], "src/two.py", "def two():\n    return 2\n")
    second = sealed_certificate_path(ctx, 2)
    os.remove(second)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISSING")
    assert "step 2" in receipt["reason"] and second in receipt["reason"], (
        "T501: the refusal reads " + repr(receipt["reason"])
    )


def test_a_certificate_with_no_subject_row_inside_its_step_paths_is_a_mismatch_naming_the_step(run, tmp_path):
    """atelier guards T502: a certificate with no subject row inside the allowedPaths of its step is a mismatch naming the step and the paths"""
    ctx = recorded_batch(run, str(tmp_path))
    document = staged_certificate_of(ctx)
    document["subject"] = [row for row in document["subject"] if row["name"] == "src/two.py"]
    write_certificate(ctx, document)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH")
    for needle in ("step 1", "allowedPaths", "src/one.py"):
        assert needle in receipt["reason"], "T502: " + needle + " in " + repr(receipt["reason"])


def test_a_sealed_certificate_path_that_cannot_be_read_is_invalid_with_the_read_error(run, tmp_path):
    """atelier guards T503: a sealed certificate path that holds something unreadable is CERTIFICATE_INVALID with the read error"""
    ctx = recorded_code_step(run, str(tmp_path))
    sealed = sealed_certificate_path(ctx)
    os.makedirs(sealed)
    receipt = refused_close(run, ctx, "CERTIFICATE_INVALID")
    for needle in ("step 1", "cannot read", sealed):
        assert needle in receipt["reason"], "T503: " + needle + " in " + repr(receipt["reason"])


def recorded_repair_step(run, base):
    """A run whose blocking review opened a repair attempt, started and edited on src/example.py."""
    ctx = review_ready(run, base, items="workflow-items-medium.json")
    work = review_work(ctx, 1, ctx["items"])
    status, output, error = change(run, ctx["run"], "review-record", "--work", work, request_id="W-1")
    assert status == 0, "the blocking review exited " + str(status) + ": " + repr(output)
    status, output, error = change(run, ctx["run"], "repair-open", request_id="P-1")
    assert status == 0, "repair-open exited " + str(status) + ": " + repr(output)
    status, output, error = change(
        run,
        ctx["run"],
        "repair-start",
        "--plan",
        staged_repair_plan(ctx, paths=[("src",)]),
        "--manifest",
        repair_manifest(run, ctx),
        request_id="Q-1",
    )
    assert status == 0, "repair-start exited " + str(status) + ": " + repr(output)
    repair_reports(ctx)
    write(ctx["repo"], "src/example.py", "def example():\n    return 11\n")
    return ctx


def test_a_repair_step_without_its_certificate_is_refused_naming_its_sealed_repair_path(run, tmp_path):
    """atelier guards T495: a repair step without its certificate is refused CERTIFICATE_MISSING naming the sealed repair path"""
    ctx = recorded_repair_step(run, str(tmp_path))
    expected = os.path.join(ctx["run"], "staging", "repair", "certificates", "step-1.json")
    receipt = refused_close(run, ctx, "CERTIFICATE_MISSING")
    assert expected in receipt["reason"], "T495: the refusal reads " + repr(receipt["reason"])


def test_a_certified_repair_step_closes(run, tmp_path):
    """atelier guards T504: a certified repair step closes"""
    ctx = recorded_repair_step(run, str(tmp_path))
    status, output, error = change(run, ctx["run"], "step-close", request_id="G-2")
    assert status == 0, (
        "T504: the certified close exited " + str(status) + ": " + repr(output) + " " + repr(error)
    )


def test_a_subject_that_resolves_outside_the_repository_is_never_read(run, tmp_path):
    """atelier guards T496: a subject that resolves outside the repository is never read"""
    ctx = recorded_code_step(run, str(tmp_path), paths=("src/example.py", "src/link.py"))
    outside = os.path.join(str(tmp_path), "outside.txt")
    write(str(tmp_path), "outside.txt", "bytes outside the repository\n")
    with open(os.path.join(ctx["repo"], ".git", "info", "exclude"), "a", encoding="utf-8") as handle:
        handle.write("src/link.py\n")
    os.symlink(outside, os.path.join(ctx["repo"], "src", "link.py"))
    document = staged_certificate_of(ctx)
    document["subject"].append(
        {
            "digest": {"sha256": hashlib.sha256(b"bytes outside the repository\n").hexdigest()},
            "name": "src/link.py",
        }
    )
    write_certificate(ctx, document)
    receipt = refused_close(run, ctx, "CERTIFICATE_MISMATCH")
    assert "src/link.py" in receipt["reason"] and receipt["paths"] == ["src/link.py"], (
        "T496: the refusal reads " + repr(receipt)
    )


def test_verify_reuses_the_green_receipt_and_reads_no_certificate(run, tmp_path, monkeypatch):
    """atelier guards T497: verify reuses the green receipt and reads no certificate"""
    operation_environment(monkeypatch)
    ctx = walked_run(run, str(tmp_path), "reuse")
    removed = 0
    for directory, _, names in os.walk(os.path.join(ctx["run"], "staging")):
        for name in names:
            if name.startswith("certificate") or directory.endswith("certificates"):
                os.remove(os.path.join(directory, name))
                removed += 1
    assert removed >= 1, "T497: the walked run left no certificate to delete"
    status, output, error = change(run, ctx["run"], "verify", request_id="W-1")
    assert status == 0, "T497: verify exited " + str(status) + ": " + repr(output) + " " + repr(error)
    entries = {entry["name"]: entry for entry in json.loads(output)["guard"]["checks"]}
    assert "the green receipt of " in entries["ticket-check"]["detail"], (
        "T497: the verification guard names " + repr(entries["ticket-check"])
    )
