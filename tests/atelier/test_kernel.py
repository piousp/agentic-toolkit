"""Cases for the closed kernel of pablo-atelier."""

import hashlib
import inspect
import json
import typing

from atelier.helpers import fixture, script

kernel = script("atelier_kernel")
machine = script("atelier_machine")


def test_rejection_vocabulary_is_closed_and_literal():
    """atelier kernel T1: realigned literal of the domain vocabulary and its 32 codes"""
    # The two families as they are specified apart from the module: the 32 domain
    # codes the machine can emit, and the 4 protocol codes.
    domain = (
        "ATTEMPT_BUDGET_EXHAUSTED",
        "BASELINE_FAILED",
        "CERTIFICATE_INVALID",
        "CERTIFICATE_MISMATCH",
        "CERTIFICATE_MISSING",
        "CHECK_DISAGREEMENT",
        "CHECK_FAILED",
        "CHECK_TIMEOUT",
        "CONFIRMATION_DENIED",
        "DECISION_INVALID",
        "DECISION_PENDING",
        "DIFF_INVALID",
        "DIFF_OUTSIDE_PATHS",
        "EMPTY_DIFF",
        "EVIDENCE_INVALID",
        "EVIDENCE_TOO_LARGE",
        "FRAGMENT_REMAINS",
        "GOAL_INVALID",
        "HUMAN_APPROVAL_REQUIRED",
        "INVALID_TRANSITION",
        "MODEL_OUTPUT_INVALID",
        "MODEL_UNAVAILABLE",
        "OBJECTIVE_RECHECK_FAILED",
        "REVIEW_BLOCKED",
        "RUN_COMPLETED",
        "SCHEMA_UNSUPPORTED",
        "STEP_OVERLAP",
        "TICKET_INVALID",
        "TICKET_OUTSIDE_GOAL",
        "TOOL_ENV_MISSING",
        "TOOL_REFUSED",
        "WORKSPACE_MISMATCH",
    )
    protocol = (
        "RUN_BUSY",
        "REQUEST_ID_CONFLICT",
        "REVISION_CONFLICT",
        "STAGING_PATH_MISMATCH",
        "STORE_INCONSISTENT",
    )
    assert tuple(kernel.DOMAIN_REJECTION_CODES) == domain, (
        "T1: the domain vocabulary is " + repr(tuple(kernel.DOMAIN_REJECTION_CODES))
    )
    assert tuple(kernel.PROTOCOL_ERROR_CODES) == protocol, (
        "T1: the protocol vocabulary is " + repr(tuple(kernel.PROTOCOL_ERROR_CODES))
    )


def test_the_domain_vocabulary_carries_the_fragment_residue_code():
    """atelier kernel T335: the closed domain vocabulary carries the fragment residue code"""
    # The 32 domain codes as they are specified apart from the module, with the
    # fragment residue code between EVIDENCE_TOO_LARGE and GOAL_INVALID.
    domain = (
        "ATTEMPT_BUDGET_EXHAUSTED",
        "BASELINE_FAILED",
        "CERTIFICATE_INVALID",
        "CERTIFICATE_MISMATCH",
        "CERTIFICATE_MISSING",
        "CHECK_DISAGREEMENT",
        "CHECK_FAILED",
        "CHECK_TIMEOUT",
        "CONFIRMATION_DENIED",
        "DECISION_INVALID",
        "DECISION_PENDING",
        "DIFF_INVALID",
        "DIFF_OUTSIDE_PATHS",
        "EMPTY_DIFF",
        "EVIDENCE_INVALID",
        "EVIDENCE_TOO_LARGE",
        "FRAGMENT_REMAINS",
        "GOAL_INVALID",
        "HUMAN_APPROVAL_REQUIRED",
        "INVALID_TRANSITION",
        "MODEL_OUTPUT_INVALID",
        "MODEL_UNAVAILABLE",
        "OBJECTIVE_RECHECK_FAILED",
        "REVIEW_BLOCKED",
        "RUN_COMPLETED",
        "SCHEMA_UNSUPPORTED",
        "STEP_OVERLAP",
        "TICKET_INVALID",
        "TICKET_OUTSIDE_GOAL",
        "TOOL_ENV_MISSING",
        "TOOL_REFUSED",
        "WORKSPACE_MISMATCH",
    )
    codes = tuple(kernel.DOMAIN_REJECTION_CODES)
    assert codes == domain, "T335: the domain vocabulary is " + repr(codes)
    position = codes.index("FRAGMENT_REMAINS")
    neighbours = codes[position - 1 : position + 2]
    assert neighbours == ("EVIDENCE_TOO_LARGE", "FRAGMENT_REMAINS", "GOAL_INVALID"), (
        "T335: the fragment residue code sits at " + repr(neighbours)
    )


def test_the_kernel_carries_the_thirty_two_domain_codes_the_machine_can_emit():
    """atelier kernel T336: the kernel carries the thirty two domain codes the machine can emit"""
    codes = tuple(kernel.DOMAIN_REJECTION_CODES)
    retired = (
        "ATTEMPT_IN_FLIGHT",
        "DERIVATION_PENDING",
        "ESCALATION_EXHAUSTED",
        "RESTART_LIMIT_REACHED",
    )
    assert len(codes) == 32, "T336: the domain vocabulary has " + str(len(codes)) + " codes"
    still = [code for code in retired if code in codes]
    assert not still, "T336: the domain vocabulary still carries " + repr(still)
    assert "TOOL_ENV_MISSING" in codes, "T336: the domain vocabulary lost TOOL_ENV_MISSING"


def test_a_repository_path_stays_inside_the_repository():
    """atelier kernel T2: a repository path stays inside the repository"""
    # Each of the six ways a path leaves the repository, and the nested path that stays in it.
    rejected = (
        "/etc/passwd",
        "C:/temp/file.py",
        "src\\nested\\file.py",
        "src/../file.py",
        "src/.git/config",
        "",
    )
    for path in rejected:
        assert (
            kernel.is_safe_repository_path(path) is False
        ), "T2: accepted the path " + repr(path)
    assert (
        kernel.is_safe_repository_path("src/nested/file.py") is True
    ), "T2: refused src/nested/file.py"


def test_the_check_names_argv_the_root_and_a_positive_integer_timeout():
    """atelier kernel T3: the check names argv, the root and a positive integer timeout"""
    rejected = (
        "check-argv-empty.json",
        "check-cwd.json",
        "check-timeout-zero.json",
        "check-timeout-negative.json",
        "check-timeout-fraction.json",
        "check-timeout-boolean.json",
    )
    for name in rejected:
        result = kernel.parse_ticket_check(fixture(name))
        assert isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID", (
            "T3: " + name + " gave " + repr(result)
        )
    accepted = kernel.parse_ticket_check(fixture("check-valid.json"))
    assert isinstance(accepted, kernel.Pass), "T3: the valid check gave " + repr(accepted)
    assert accepted.value.argv == ("python3", "-V"), "T3: argv is " + repr(accepted.value.argv)
    assert accepted.value.cwd == ".", "T3: cwd is " + repr(accepted.value.cwd)
    assert accepted.value.timeoutMs == 1000, "T3: timeoutMs is " + repr(accepted.value.timeoutMs)


def test_the_run_request_refuses_an_unsupported_or_unknown_shape():
    """atelier kernel T4: the run request refuses an unsupported or unknown shape"""
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    refused = (
        ("request-unknown-key.json", "TICKET_INVALID"),
        ("request-schema-1.json", "SCHEMA_UNSUPPORTED"),
        ("request-duplicate-paths.json", "TICKET_INVALID"),
        ("request-empty-paths.json", "TICKET_INVALID"),
        ("request-hash-mismatch.json", "GOAL_INVALID"),
    )
    for name, code in refused:
        result = kernel.parse_run_request(fixture(name), plan, goal, (identity,))
        assert isinstance(result, kernel.Failure) and result.code == code, (
            "T4: " + name + " gave " + repr(result)
        )
    accepted = kernel.parse_run_request(fixture("request-valid.json"), plan, goal, (identity,))
    assert isinstance(accepted, kernel.Pass), "T4: the valid request gave " + repr(accepted)
    assert accepted.value.runId == "run-fixture", "T4: runId is " + repr(accepted.value.runId)
    assert accepted.value.steps[0].ticket.allowedPaths == (
        "skills/coding/pablo-atelier/scripts/atelier_kernel.py",
    ), "T4: allowedPaths is " + repr(accepted.value.steps[0].ticket.allowedPaths)


def test_a_step_stays_inside_the_approved_area_and_uses_its_check():
    """atelier kernel T5: a step stays inside the approved area and uses its check"""

    def check_of(argv, timeout):
        return kernel.TicketCheck(argv=argv, cwd=".", timeoutMs=timeout)

    area = ("skills/coding/pablo-atelier",)
    approved = check_of(("python3", "-V"), 1000)
    inside = kernel.contain_step(
        area,
        (),
        ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
        approved,
        approved,
    )
    assert inside.ok is True, "T5: a contained step is " + repr(inside)
    assert inside.code is None, "T5: a contained step carries " + repr(inside.code)
    at_area = kernel.contain_step(area, (), ("skills/coding/pablo-atelier",), approved, approved)
    assert at_area.ok is True, "T5: the area path itself is " + repr(at_area)
    outside = kernel.contain_step(
        area,
        (),
        (
            "skills/coding/pablo-atelier/scripts/atelier_kernel.py",
            "skills/coding/pablo-atelier-evil/step.py",
        ),
        approved,
        approved,
    )
    assert outside.ok is False, "T5: a path outside the area is " + repr(outside)
    assert outside.code == "TICKET_OUTSIDE_GOAL", "T5: the path rejection is " + repr(outside.code)
    assert outside.paths == ("skills/coding/pablo-atelier-evil/step.py",), (
        "T5: the rejected paths are " + repr(outside.paths)
    )
    for argv, timeout in ((("python3", "-W"), 1000), (("python3", "-V"), 2000)):
        changed = kernel.contain_step(
            area,
            (),
            ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
            check_of(argv, timeout),
            approved,
        )
        assert changed.ok is False and changed.code == "TICKET_OUTSIDE_GOAL", (
            "T5: a changed check gave " + repr(changed)
        )


def test_the_hashes_and_the_limits_count_utf8_bytes():
    """atelier kernel T6: the hashes and the limits count UTF-8 bytes"""
    # The hash and the size of the literal are measured apart from the module, and
    # the ceiling is the diff limit the plan states in bytes.
    text = "kernel: ñandú"
    assert kernel.sha256_hex(text) == hashlib.sha256(text.encode("utf-8")).hexdigest(), (
        "T6: the sha256 of the UTF-8 bytes is " + kernel.sha256_hex(text)
    )
    assert kernel.byte_size(text) == len(text.encode("utf-8")), (
        "T6: the size is " + repr(kernel.byte_size(text))
    )
    assert kernel.byte_size(text) != len(text), (
        "T6: the size counted characters, not bytes: " + repr(kernel.byte_size(text))
    )
    limits = {
        "TICKET_MAX_BYTES": 65536,
        "GOAL_MAX_BYTES": 131072,
        "DIFF_MAX_BYTES": 262144,
        "CHECK_STREAM_MAX_BYTES": 1048576,
        "JUDGE_OUTPUT_MAX_BYTES": 65536,
    }
    for name, value in limits.items():
        assert getattr(kernel, name) == value, (
            "T6: " + name + " is " + repr(getattr(kernel, name)) + ", want " + repr(value)
        )
    accepted = kernel.enforce_evidence_ceiling("a" * 262144, 262144)
    assert isinstance(accepted, kernel.Pass) and accepted.value == 262144, (
        "T6: the diff exactly at the limit gave " + repr(accepted)
    )
    refused = kernel.enforce_evidence_ceiling("a" * 262145, 262144)
    assert isinstance(refused, kernel.Failure) and refused.code == "EVIDENCE_TOO_LARGE", (
        "T6: the diff one byte over the limit gave " + repr(refused)
    )


def test_a_run_request_names_the_findings_a_repair_resolves():
    """atelier kernel T128: a run request names the findings a repair resolves"""

    def request(resolved):
        manifest = json.loads(fixture("request-valid.json"))
        manifest["resolvedFindings"] = resolved
        return json.dumps(manifest)

    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    accepted = kernel.parse_run_request(
        request([{"round": 1, "repo": "agentic-toolkit", "id": "H1"}]), plan, goal, (identity,)
    )
    assert isinstance(accepted, kernel.Pass), "T128: the declared findings gave " + repr(accepted)
    assert accepted.value.resolvedFindings == (
        kernel.FindingIdentity(1, "agentic-toolkit", "H1"),
    ), "T128: the declared findings are " + repr(accepted.value.resolvedFindings)
    absent = kernel.parse_run_request(fixture("request-valid.json"), plan, goal, (identity,))
    assert isinstance(absent, kernel.Pass), "T128: the absent declaration gave " + repr(absent)
    assert absent.value.resolvedFindings == (), (
        "T128: the absent declaration is " + repr(absent.value.resolvedFindings)
    )
    refused = (
        (
            "a repeated identity",
            [
                {"round": 1, "repo": "agentic-toolkit", "id": "H1"},
                {"round": 1, "repo": "agentic-toolkit", "id": "H1"},
            ],
        ),
        ("a round of zero", [{"round": 0, "repo": "agentic-toolkit", "id": "H1"}]),
        ("a round that is no integer", [{"round": "1", "repo": "agentic-toolkit", "id": "H1"}]),
        ("an empty id", [{"round": 1, "repo": "agentic-toolkit", "id": ""}]),
        (
            "an unknown row key",
            [{"round": 1, "repo": "agentic-toolkit", "id": "H1", "severity": "HIGH"}],
        ),
        ("a declaration that is no array", {"round": 1, "repo": "agentic-toolkit", "id": "H1"}),
        ("a row that is no object", ["H1"]),
        ("a boolean round", [{"round": True, "repo": "agentic-toolkit", "id": "H1"}]),
        ("an id that is no string", [{"round": 1, "repo": "agentic-toolkit", "id": 1}]),
        ("a round without an id", [{"round": 1, "repo": "agentic-toolkit"}]),
        ("an id without a round", [{"repo": "agentic-toolkit", "id": "H1"}]),
    )
    for name, rows in refused:
        result = kernel.parse_run_request(request(rows), plan, goal, (identity,))
        assert isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID", (
            "T128: " + name + " gave " + repr(result)
        )


def test_the_finding_identity_is_spelled_r_round_repo_id():
    """atelier kernel T37: the finding identity is spelled r<round>:<repo>:<id>"""
    helper = getattr(kernel, "finding_identity", None)
    assert callable(helper), "T37: the kernel exposes no finding_identity helper: " + repr(helper)
    parameters = list(inspect.signature(helper).parameters)
    assert parameters == ["round_number", "repository", "identifier"], (
        "T37: the identity helper takes " + repr(parameters)
    )
    assert helper(1, "repo-a", "H1") == "r1:repo-a:H1", (
        "T37: the identity of round 1 repo-a H1 is " + repr(helper(1, "repo-a", "H1"))
    )
    assert helper(12, "repo-b", "M9") == "r12:repo-b:M9", (
        "T37: the identity of round 12 repo-b M9 is " + repr(helper(12, "repo-b", "M9"))
    )
    sealed_rows = ({"round": 2, "repo": "repo-a", "id": "M9"},)
    assert machine.finding_identities(sealed_rows) == ("r2:repo-a:M9",), (
        "T37: the sealed identities are " + repr(machine.finding_identities(sealed_rows))
    )
    declared = (kernel.FindingIdentity(1, "repo-a", "H1"),)
    assert machine.declared_identities(declared) == ("r1:repo-a:H1",), (
        "T37: the declared identities are " + repr(machine.declared_identities(declared))
    )


def test_resolved_findings_names_round_repo_and_id_and_a_row_without_repo_is_ticket_invalid():
    """atelier kernel T38: resolvedFindings names round, repo and id, and a row without repo is refused"""

    def request(resolved):
        manifest = json.loads(fixture("request-valid.json"))
        manifest["resolvedFindings"] = resolved
        return json.dumps(manifest)

    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    assert kernel.RESOLUTION_KEYS == ("round", "repo", "id"), (
        "T38: the resolution keys are " + repr(kernel.RESOLUTION_KEYS)
    )
    accepted = kernel.parse_run_request(
        request([{"round": 1, "repo": "repo-a", "id": "H1"}]), plan, goal, (identity,)
    )
    assert isinstance(accepted, kernel.Pass), "T38: the declared finding gave " + repr(accepted)
    assert accepted.value.resolvedFindings == (
        kernel.FindingIdentity(1, "repo-a", "H1"),
    ), "T38: the declared finding is " + repr(accepted.value.resolvedFindings)
    for name, row in (
        ("a row without a repo", {"round": 1, "id": "H1"}),
        ("a row whose repo is empty", {"round": 1, "repo": "", "id": "H1"}),
        ("a row whose repo is no string", {"round": 1, "repo": 7, "id": "H1"}),
    ):
        refused = kernel.parse_run_request(request([row]), plan, goal, (identity,))
        assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
            "T38: " + name + " gave " + repr(refused)
        )
        assert "repo" in refused.detail, (
            "T38: " + name + " reasons " + repr(refused.detail)
        )


def test_two_findings_of_one_round_with_the_same_id_in_different_repositories_are_two_findings():
    """atelier kernel T39: two findings of one round with the same id in different repositories are two findings"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["resolvedFindings"] = [
        {"round": 1, "repo": "repo-a", "id": "B1"},
        {"round": 1, "repo": "repo-b", "id": "B1"},
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    accepted = kernel.parse_run_request(json.dumps(manifest), plan, goal, (identity,))
    assert isinstance(accepted, kernel.Pass), "T39: the two findings gave " + repr(accepted)
    assert accepted.value.resolvedFindings == (
        kernel.FindingIdentity(1, "repo-a", "B1"),
        kernel.FindingIdentity(1, "repo-b", "B1"),
    ), "T39: the two findings are " + repr(accepted.value.resolvedFindings)
    sealed_rows = (
        {"round": 1, "repo": "repo-a", "id": "B1"},
        {"round": 1, "repo": "repo-b", "id": "B1"},
    )
    assert machine.finding_identities(sealed_rows) == ("r1:repo-a:B1", "r1:repo-b:B1"), (
        "T39: the sealed identities are " + repr(machine.finding_identities(sealed_rows))
    )
    assert machine.declared_identities(accepted.value.resolvedFindings) == (
        "r1:repo-a:B1",
        "r1:repo-b:B1",
    ), "T39: the declared identities are " + repr(
        machine.declared_identities(accepted.value.resolvedFindings)
    )


def test_the_goal_projection_reads_the_declared_authority_exactly():
    """atelier kernel T166: the goal projection reads the declared authority exactly"""
    parse_goal = getattr(kernel, "parse_goal", None)
    assert callable(parse_goal), "T166: the kernel exposes no parse_goal parser: " + repr(parse_goal)
    assert kernel.GOAL_BLOCK_INFO == "atelier-goal", (
        "T166: the goal block info string is " + repr(kernel.GOAL_BLOCK_INFO)
    )
    accepted = parse_goal(fixture("goal-valid.md"))
    assert isinstance(accepted, kernel.Pass), "T166: the valid goal gave " + repr(accepted)
    goal = accepted.value
    assert goal.areaScope == ("skills/coding/pablo-atelier", "tests/atelier"), (
        "T166: areaScope is " + repr(goal.areaScope)
    )
    assert goal.forbiddenPaths == ("CHANGELOG.md", "skills/coding/pablo-atelier/SKILL.md"), (
        "T166: forbiddenPaths is " + repr(goal.forbiddenPaths)
    )
    assert goal.checks.universal == kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/atelier", "-q"), cwd=".", timeoutMs=300000
    ), "T166: the universal check is " + repr(goal.checks.universal)
    assert goal.checks.rows == (), "T166: the checks rows are " + repr(goal.checks.rows)
    assert goal.successCriteria == (
        kernel.GoalSuccessCriterion(
            "SC-1", "a goal document projects into the closed types of the kernel"
        ),
        kernel.GoalSuccessCriterion(
            "SC-2", "a goal document with any defect is refused with GOAL_INVALID"
        ),
        kernel.GoalSuccessCriterion("SC-3", "every path of every step stays inside the goal area"),
    ), "T166: successCriteria is " + repr(goal.successCriteria)


def test_a_goal_without_a_closed_complete_projection_is_goal_invalid():
    """atelier kernel T167: a goal without a closed complete projection is GOAL_INVALID"""
    refused = (
        ("goal-missing-block.md", "atelier-goal"),
        ("goal-two-blocks.md", "more than one"),
        ("goal-no-prose.md", "prose"),
        ("goal-bad-sc.md", "SC-2"),
        ("goal-unsafe-path.md", "escapes the repository"),
        ("goal-unknown-key.md", "unknown field"),
        ("goal-over-size.md", "131072"),
    )
    for name, defect in refused:
        result = kernel.parse_goal(fixture(name))
        assert isinstance(result, kernel.Failure) and result.code == "GOAL_INVALID", (
            "T167: " + name + " gave " + repr(result)
        )
        assert defect in result.detail, "T167: " + name + " reported " + repr(result.detail)


def test_a_step_stays_out_of_the_goal_forbidden_paths_and_off_its_check():
    """atelier kernel T168: a step stays out of the goal forbidden paths and off its check"""

    def check_of(argv, cwd, timeout):
        return kernel.TicketCheck(argv=argv, cwd=cwd, timeoutMs=timeout)

    area = ("skills/coding/pablo-atelier", "tests/atelier")
    forbidden = ("CHANGELOG.md", "skills/coding/pablo-atelier/references")
    goal_check = check_of(("python3", "-V"), ".", 1000)
    contained = (
        "skills/coding/pablo-atelier/scripts",
        "skills/coding/pablo-atelier/scripts/atelier_kernel.py",
        "tests/atelier/test_kernel.py",
    )
    for path in contained:
        accepted = kernel.contain_step(area, forbidden, (path,), goal_check, goal_check)
        assert accepted.ok is True, "T168: the contained path " + path + " gave " + repr(accepted)
        assert accepted.reason is None, (
            "T168: the contained path " + path + " carries " + repr(accepted.reason)
        )
    refused = (
        ("the sibling prefix", "skills/coding/pablo-atelier-evil/step.py", "pathOutsideGoal"),
        ("a path outside the area", "scripts/check_repo.py", "pathOutsideGoal"),
        ("the ancestor of a forbidden path", "skills/coding/pablo-atelier", "pathForbidden"),
        ("the forbidden path", "skills/coding/pablo-atelier/references", "pathForbidden"),
        (
            "the descendant of a forbidden path",
            "skills/coding/pablo-atelier/references/tests.md",
            "pathForbidden",
        ),
    )
    for name, path, reason in refused:
        rejected = kernel.contain_step(area, forbidden, (path,), goal_check, goal_check)
        assert rejected.ok is False, "T168: " + name + " gave " + repr(rejected)
        assert rejected.code == "TICKET_OUTSIDE_GOAL", (
            "T168: " + name + " carries " + repr(rejected.code)
        )
        assert rejected.reason == reason, "T168: " + name + " carries " + repr(rejected.reason)
        assert rejected.paths == (path,), "T168: " + name + " blames " + repr(rejected.paths)
    for name, step_check in (
        ("argv", check_of(("python3", "-W"), ".", 1000)),
        ("cwd", check_of(("python3", "-V"), "scripts", 1000)),
        ("timeoutMs", check_of(("python3", "-V"), ".", 2000)),
    ):
        changed = kernel.contain_step(
            area,
            forbidden,
            ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
            step_check,
            goal_check,
        )
        assert changed.ok is False, "T168: the " + name + " change gave " + repr(changed)
        assert changed.code == "TICKET_OUTSIDE_GOAL", (
            "T168: the " + name + " change carries " + repr(changed.code)
        )
        assert changed.reason == "checkMismatch", (
            "T168: the " + name + " change carries " + repr(changed.reason)
        )
        assert changed.paths == (), "T168: the " + name + " change blames " + repr(changed.paths)


def test_the_containment_reason_names_the_boundary_the_step_crossed():
    """atelier kernel T169: the containment reason names the boundary the step crossed"""

    def check_of(argv, timeout):
        return kernel.TicketCheck(argv=argv, cwd=".", timeoutMs=timeout)

    area = ("skills/coding/pablo-atelier",)
    forbidden = ("CHANGELOG.md", "skills/coding/pablo-atelier/references")
    check = check_of(("python3", "-V"), 1000)
    crossed = kernel.contain_step(
        area,
        forbidden,
        ("CHANGELOG.md", "skills/coding/pablo-atelier/references/tests.md"),
        check,
        check,
    )
    assert crossed.ok is False, "T169: the crossed step gave " + repr(crossed)
    assert crossed.code == "TICKET_OUTSIDE_GOAL", (
        "T169: the crossed step carries " + repr(crossed.code)
    )
    assert crossed.reason == "pathOutsideGoal", (
        "T169: the crossed step carries " + repr(crossed.reason)
    )
    assert crossed.paths == ("CHANGELOG.md",), (
        "T169: the crossed step blames " + repr(crossed.paths)
    )
    reordered = kernel.contain_step(
        area,
        forbidden,
        ("skills/coding/pablo-atelier/references/tests.md", "CHANGELOG.md"),
        check,
        check,
    )
    assert reordered.ok is False and reordered.reason == "pathOutsideGoal", (
        "T169: the reordered step gave " + repr(reordered)
    )
    assert reordered.paths == ("CHANGELOG.md",), (
        "T169: the reordered step blames " + repr(reordered.paths)
    )


def test_a_step_whose_path_contains_a_forbidden_path_is_outside_the_goal():
    """atelier kernel T199: a step whose path contains a forbidden path is outside the goal"""

    def check_of(argv, timeout):
        return kernel.TicketCheck(argv=argv, cwd=".", timeoutMs=timeout)

    area = ("skills/coding/pablo-atelier", "tests/atelier")
    forbidden = ("CHANGELOG.md", "skills/coding/pablo-atelier/references")
    goal_check = check_of(("python3", "-V"), 1000)
    ancestor = kernel.contain_step(
        area, forbidden, ("skills/coding/pablo-atelier",), goal_check, goal_check
    )
    assert ancestor.ok is False, "T199: the ancestor path gave " + repr(ancestor)
    assert ancestor.code == "TICKET_OUTSIDE_GOAL", (
        "T199: the ancestor path carries " + repr(ancestor.code)
    )
    assert ancestor.reason == "pathForbidden", (
        "T199: the ancestor path carries " + repr(ancestor.reason)
    )
    assert ancestor.paths == ("skills/coding/pablo-atelier",), (
        "T199: the ancestor path blames " + repr(ancestor.paths)
    )


def test_the_run_request_at_schema_four_binds_the_plan_to_the_goal():
    """atelier kernel T170: the run request at schema four binds the plan to the goal"""
    assert tuple(kernel.APPROVED_PLAN_KEYS) == ("sha256", "goalSha256"), (
        "T170: the approved plan keys are " + repr(tuple(kernel.APPROVED_PLAN_KEYS))
    )
    assert "steps" in kernel.RUN_REQUEST_KEYS, (
        "T170: the request keys are " + repr(tuple(kernel.RUN_REQUEST_KEYS))
    )
    assert kernel.SCHEMA_VERSION == 4, "T170: the schema version is " + repr(kernel.SCHEMA_VERSION)
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    accepted = kernel.parse_run_request(fixture("request-valid.json"), plan, goal, (identity,))
    assert isinstance(accepted, kernel.Pass), "T170: the valid request gave " + repr(accepted)
    request = accepted.value
    assert request.schemaVersion == 4, "T170: schemaVersion is " + repr(request.schemaVersion)
    assert request.approvedPlan == kernel.ApprovedPlan(
        sha256=hashlib.sha256(plan).hexdigest(),
        goalSha256=hashlib.sha256(goal).hexdigest(),
    ), "T170: approvedPlan is " + repr(request.approvedPlan)
    numbers = tuple(step.number for step in request.steps)
    assert numbers == (1,), "T170: the sealed steps are " + repr(numbers)
    assert request.steps[0].seam == "S1 goal-projection", (
        "T170: the first step seam is " + repr(request.steps[0].seam)
    )
    assert request.steps[0].dispatch in plan.decode("utf-8"), (
        "T170: the dispatch is " + repr(request.steps[0].dispatch)
    )
    # The goal hash is the half of the seal the plan bytes cannot prove on their own.
    wrong = json.loads(fixture("request-valid.json"))
    wrong["approvedPlan"]["goalSha256"] = "0" * 64
    refused = kernel.parse_run_request(json.dumps(wrong), plan, goal, (identity,))
    assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
        "T170: a wrong goalSha256 gave " + repr(refused)
    )


def test_a_request_carrying_an_older_schema_or_an_approval_is_refused():
    """atelier kernel T171: a request carrying an older schema or an approval is refused"""
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    schema_one = kernel.parse_run_request(fixture("request-schema-1.json"), plan, goal, (identity,))
    assert isinstance(schema_one, kernel.Failure) and schema_one.code == "SCHEMA_UNSUPPORTED", (
        "T171: a schema-1 request gave " + repr(schema_one)
    )
    approval = kernel.parse_run_request(fixture("request-schema-2.json"), plan, goal, (identity,))
    assert isinstance(approval, kernel.Failure) and approval.code == "SCHEMA_UNSUPPORTED", (
        "T171: a request carrying an approval gave " + repr(approval)
    )
    assert "schemaVersion must be exactly 4" in approval.detail, (
        "T171: the approval refusal is " + repr(approval.detail)
    )
    # Every step is measured against the goal area, its forbidden paths and its check.
    for name, index, field, value, reason in (
        (
            "a step outside the goal area",
            0,
            "allowedPaths",
            ["scripts/check_repo.py"],
            "pathOutsideGoal",
        ),
        (
            "a step inside a forbidden path",
            0,
            "allowedPaths",
            ["skills/coding/pablo-atelier/SKILL.md"],
            "pathForbidden",
        ),
    ):
        manifest = json.loads(fixture("request-valid.json"))
        manifest["steps"][index][field] = value
        case_plan = plan_with_steps(plan_step_line(1, where=", ".join(value))).encode("utf-8")
        manifest["approvedPlan"]["sha256"] = hashlib.sha256(case_plan).hexdigest()
        refused = kernel.parse_run_request(json.dumps(manifest), case_plan, goal, (identity,))
        assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_OUTSIDE_GOAL", (
            "T171: " + name + " gave " + repr(refused)
        )
        assert reason in refused.detail, "T171: " + name + " reported " + repr(refused.detail)
    # A step that declares a check of its own is refused: the check is the goal's.
    declared = json.loads(fixture("request-valid.json"))
    declared["steps"][0]["check"] = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    refused = kernel.parse_run_request(json.dumps(declared), plan, goal, (identity,))
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T171: a step declaring its own check gave " + repr(refused)
    )
    assert "step 1 carries the unknown field: check" in refused.detail, (
        "T171: the declared check reported " + repr(refused.detail)
    )


def test_the_steps_of_a_request_are_numbered_by_the_plan_and_never_by_the_request():
    """atelier kernel T198: the steps of a request are numbered by the plan and never by the request"""
    plan = plan_with_steps(
        *[
            str(number)
            + ". Close the step "
            + str(number)
            + " \u2014 where: skills/coding/pablo-atelier/scripts/atelier_kernel.py"
            + " \u2014 covers: R1 \u2014 depends on: none \u2014 seam: S1 goal-projection"
            + " \u2014 tests: T1 \u2192 verify: python3 -V"
            for number in (1, 2)
        ]
    ).encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    base = json.loads(fixture("request-valid.json"))
    base["approvedPlan"]["sha256"] = hashlib.sha256(plan).hexdigest()
    base["steps"] = [
        {
            "repo": "agentic-toolkit",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ] * 2
    accepted = kernel.parse_run_request(json.dumps(base), plan, goal, (identity,))
    assert isinstance(accepted, kernel.Pass), "T198: the two-step request gave " + repr(accepted)
    assert tuple(step.number for step in accepted.value.steps) == (1, 2), (
        "T198: the derived steps are " + repr(tuple(step.number for step in accepted.value.steps))
    )
    for name, index, number in (
        ("a first step that is numbered three", 0, 3),
        ("a second step that is numbered one", 1, 1),
    ):
        manifest = json.loads(json.dumps(base))
        manifest["steps"][index]["number"] = number
        refused = kernel.parse_run_request(json.dumps(manifest), plan, goal, (identity,))
        assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
            "T198: " + name + " gave " + repr(refused)
        )
        assert refused.detail == "step " + str(index + 1) + " carries the unknown field: number", (
            "T198: " + name + " reported " + repr(refused.detail)
        )


def test_every_defect_of_the_goal_block_is_goal_invalid():
    """atelier kernel T206: every defect of the goal block is GOAL_INVALID"""
    refused = (
        ("goal-unterminated-fence.md", "unterminated fenced block"),
        ("goal-not-json.md", "not valid JSON"),
        ("goal-array-block.md", "must be a JSON object"),
        ("goal-criteria-object.md", "must be an array of JSON objects"),
        ("goal-no-criteria.md", "must not be empty"),
        ("goal-criterion-not-object.md", "the goal.successCriteria[1] must be a JSON object"),
        (
            "goal-criterion-unknown-key.md",
            "the goal.successCriteria[1] carries the unknown field: evidence",
        ),
    )
    for name, defect in refused:
        result = kernel.parse_goal(fixture(name))
        assert isinstance(result, kernel.Failure) and result.code == "GOAL_INVALID", (
            "T206: " + name + " gave " + repr(result)
        )
        assert defect in result.detail, "T206: " + name + " reported " + repr(result.detail)


def test_the_steps_of_a_request_are_a_non_empty_array():
    """atelier kernel T207: the steps of a request are a non-empty array"""
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    valid = json.loads(fixture("request-valid.json"))
    for label, mutate in (
        ("an empty steps list", lambda request: request.update({"steps": []})),
        ("a steps object", lambda request: request.update({"steps": {}})),
        (
            "a renamed step key",
            lambda request: request.update({"step": request.pop("steps")}),
        ),
    ):
        request = json.loads(json.dumps(valid))
        mutate(request)
        refused = kernel.parse_run_request(json.dumps(request), plan, goal, (identity,))
        assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
            "T207: " + label + " gave " + repr(refused)
        )


def test_the_receipt_applies_only_to_the_tree_it_measured():
    """atelier kernel T17: the receipt applies only to the tree it measured"""
    identity_type = getattr(kernel, "TreeIdentity", None)
    applies = getattr(kernel, "check_receipt_applies", None)
    assert identity_type is not None, "T17: the kernel exposes no TreeIdentity: " + repr(identity_type)
    assert callable(applies), "T17: the kernel exposes no check_receipt_applies: " + repr(applies)
    assert identity_type.__dataclass_params__.frozen is True, (
        "T17: the tree identity is not frozen: " + repr(identity_type.__dataclass_params__)
    )
    # One tree and the receipt the guard sealed beside it: the same base, head,
    # paths and check are the same tree.
    identity = identity_type(
        base="a" * 40,
        head="1" * 40,
        diffSha256="d" * 64,
        paths=("src/example.py", "tests/atelier/test_kernel.py"),
        checkSha256="c" * 64,
        clean=False,
    )
    sealed = {
        "base": "a" * 40,
        "head": "1" * 40,
        "diffSha256": "d" * 64,
        "paths": ["src/example.py", "tests/atelier/test_kernel.py"],
        "checkSha256": "c" * 64,
        "clean": False,
    }
    assert applies(identity, sealed) is True, (
        "T17: the tree the receipt measured was refused: " + repr(applies(identity, sealed))
    )
    # One commit, one path, one check or the cleanliness of the tree differing is
    # another tree, and the receipt of the first one never applies to it.
    for label, changed in (
        ("another base", {"base": "b" * 40}),
        ("another head", {"head": "2" * 40}),
        ("another diff", {"diffSha256": "e" * 64}),
        ("another check", {"checkSha256": "f" * 64}),
        ("one path fewer", {"paths": ["src/example.py"]}),
        (
            "one path more",
            {"paths": ["src/example.py", "tests/atelier/test_kernel.py", "notes.txt"]},
        ),
        ("a path only renamed", {"paths": ["src/other.py", "tests/atelier/test_kernel.py"]}),
        ("a clean tree", {"clean": True}),
        ("a base that is absent", {"base": None}),
        ("paths that are absent", {"paths": None}),
    ):
        other = dict(sealed)
        other.update(changed)
        assert applies(identity, other) is False, (
            "T17: " + label + " was accepted as the tree the receipt measured: " + repr(other)
        )


def test_a_declared_area_or_forbidden_path_with_a_trailing_separator_contains_as_without_one():
    """atelier kernel T268: a declared area or forbidden path with a trailing separator contains as without one"""

    def check_of():
        return kernel.TicketCheck(argv=("python3", "-V"), cwd=".", timeoutMs=1000)

    check = check_of()
    area = ("skills/coding/pablo-atelier/",)
    forbidden = ("skills/coding/pablo-atelier/references/",)
    accepted = kernel.contain_step(
        area,
        forbidden,
        ("skills/coding/pablo-atelier/scripts/atelier_kernel.py",),
        check,
        check,
    )
    assert accepted.ok is True, "T268: the trailing separator refused a contained path: " + repr(accepted)
    crossed = kernel.contain_step(
        area,
        forbidden,
        ("skills/coding/pablo-atelier/references/tests.md",),
        check,
        check,
    )
    assert crossed.ok is False, "T268: the trailing separator let a forbidden path pass: " + repr(crossed)
    assert crossed.code == "TICKET_OUTSIDE_GOAL", "T268: the crossing carries " + repr(crossed.code)
    assert crossed.reason == "pathForbidden", "T268: the crossing reason is " + repr(crossed.reason)
    assert crossed.paths == ("skills/coding/pablo-atelier/references/tests.md",), (
        "T268: the crossing blames " + repr(crossed.paths)
    )


def plan_step_line(
    number,
    action="Do the step",
    where="skills/coding/pablo-atelier/scripts/atelier_kernel.py",
    covers="R1",
    depends="none",
    seam="atelier_kernel module",
    tests="T1",
    verify="python3 -V",
    fragment=None,
    agent=None,
):
    """Return one line of an atelier-steps block, with the grammar's separators."""
    return (
        str(number)
        + ". "
        + action
        + " \u2014 where: "
        + where
        + " \u2014 covers: "
        + covers
        + " \u2014 depends on: "
        + depends
        + " \u2014 seam: "
        + seam
        + " \u2014 tests: "
        + tests
        + ("" if fragment is None else " \u2014 fragment: " + fragment)
        + ("" if agent is None else " \u2014 agent: " + agent)
        + " \u2192 verify: "
        + verify
    )


def plan_test_rows(*lines):
    """Return the test rows of the test ids the given step lines name."""
    ids = []
    for line in lines:
        if " \u2014 tests: " not in line or " \u2192" not in line:
            continue
        tests = line.split(" \u2014 tests: ", 1)[1].split(" \u2014 ", 1)[0].split(" \u2192", 1)[0]
        if tests == "none":
            continue
        for test_id in tests.split(","):
            if test_id not in ids:
                ids.append(test_id)
    return tuple(
        "| " + test_id + " | S1 | a step names its test line | input -> expected | boundary | C |"
        for test_id in ids
    )


def plan_with_steps(*lines):
    """Return a plan document that declares the given step lines in its atelier-steps block."""
    return contracted_plan(lines, plan_test_rows(*lines))


def contracted_plan(step_lines, test_rows, headings=("## PLAN", "## TECHNICAL"), contracts=True):
    """Return a plan document carrying the required headings, the Contracts block and the given test rows."""
    parts = ["# Approved plan", "", "```atelier-steps", *step_lines, "```", ""]
    for heading in headings:
        parts.extend((heading, ""))
    if contracts:
        parts.extend(("## Contracts (signatures only, no bodies)", ""))
    parts.extend(("## Test plan (lines verbatim)", "", *test_rows, ""))
    return "\n".join(parts)


def test_a_fenced_step_line_yields_every_field_it_declares():
    """atelier kernel T31: a fenced step line yields every field it declares"""
    parse_plan_steps = getattr(kernel, "parse_plan_steps", None)
    assert callable(parse_plan_steps), (
        "T31: the kernel exposes no parse_plan_steps parser: " + repr(parse_plan_steps)
    )
    line = plan_step_line(
        number=1,
        action="Parse the plan's step lines and derive the step documents",
        where="skills/coding/pablo-atelier/scripts/atelier_kernel.py",
        covers="R8",
        depends="none",
        seam="atelier_kernel module",
        tests="T31,T32",
        verify="python3 -m pytest tests/atelier/test_kernel.py -q",
    )
    accepted = parse_plan_steps(plan_with_steps(line))
    assert isinstance(accepted, kernel.Pass), "T31: the one-line plan gave " + repr(accepted)
    steps = accepted.value
    assert len(steps) == 1, "T31: the one-line plan yielded " + repr(steps)
    step = steps[0]
    fields = (
        ("number", step.number, 1),
        ("dispatch", step.dispatch, line),
        ("action", step.action, "Parse the plan's step lines and derive the step documents"),
        ("where", step.where, "skills/coding/pablo-atelier/scripts/atelier_kernel.py"),
        ("covers", step.covers, "R8"),
        ("dependsOn", step.dependsOn, ()),
        ("seam", step.seam, "atelier_kernel module"),
        ("tests", tuple(step.tests), ("T31", "T32")),
        ("verify", step.verify, "python3 -m pytest tests/atelier/test_kernel.py -q"),
    )
    for label, observed, expected in fields:
        assert observed == expected, "T31: " + label + " is " + repr(observed)


def test_a_plan_without_the_fence_or_with_a_gap_is_refused():
    """atelier kernel T32: a plan without the fence or with a gap is refused"""
    refused = (
        (
            "a plan with no fenced block",
            "# Approved plan\n" "\n" "The plan declares its steps in prose only.\n",
            "no atelier-steps fenced block",
        ),
        (
            "a plan whose numbers run 1 and 3",
            plan_with_steps(
                plan_step_line(1, "Do the first step"),
                plan_step_line(3, "Do the third step"),
            ),
            "step 2 carries number 3",
        ),
    )
    for label, text, defect in refused:
        result = kernel.parse_plan_steps(text)
        assert isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID", (
            "T32: " + label + " gave " + repr(result)
        )
        assert defect in result.detail, "T32: " + label + " reported " + repr(result.detail)


def test_a_dependency_on_a_later_or_equal_step_is_refused():
    """atelier kernel T33: a dependency on a later or equal step is refused"""
    refused = (
        (
            "a step that depends on a later step",
            plan_with_steps(
                plan_step_line(1, "Do the first step"),
                plan_step_line(2, "Do the second step", depends="3"),
            ),
            "step 2 depends on step 3",
        ),
        (
            "a step that depends on itself",
            plan_with_steps(plan_step_line(1, "Do the first step", depends="1")),
            "step 1 depends on step 1",
        ),
    )
    for label, text, defect in refused:
        result = kernel.parse_plan_steps(text)
        assert isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID", (
            "T33: " + label + " gave " + repr(result)
        )
        assert defect in result.detail, "T33: " + label + " reported " + repr(result.detail)


def test_the_same_plan_bytes_derive_the_same_dispatch_bytes():
    """atelier kernel T34: the same plan bytes derive the same dispatch bytes"""
    derive_steps = getattr(kernel, "derive_steps", None)
    assert callable(derive_steps), (
        "T34: the kernel exposes no derive_steps derivation: " + repr(derive_steps)
    )
    goal_check = kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/atelier", "-q"), cwd=".", timeoutMs=300000
    )
    lines = (
        plan_step_line(1, "Do the first step"),
        plan_step_line(
            2,
            "Do the second step",
            depends="1",
            tests="T2,T3",
            where="tests/atelier/test_kernel.py",
        ),
    )
    declared = (
        {
            "repo": "repo",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        },
        {
            "repo": "repo",
            "allowedPaths": ["tests/atelier/test_kernel.py"],
            "contextPaths": ["skills/coding/pablo-atelier/SKILL.md"],
        },
    )
    text = plan_with_steps(*lines)
    first = derive_steps(text, declared, {"repo": goal_check})
    second = derive_steps(text, declared, {"repo": goal_check})
    assert isinstance(first, kernel.Pass), "T34: the plan gave " + repr(first)
    assert first.value == second.value, (
        "T34: two derivations of the same plan bytes differ: " + repr((first.value, second.value))
    )
    assert json.dumps(first.value, sort_keys=True) == json.dumps(second.value, sort_keys=True), (
        "T34: two derivations of the same plan bytes serialize differently: "
        + json.dumps(first.value, sort_keys=True)
    )
    assert tuple(document["dispatch"] for document in first.value) == lines, (
        "T34: the derived dispatches are "
        + repr(tuple(document["dispatch"] for document in first.value))
    )
    assert tuple(document["number"] for document in first.value) == (1, 2), (
        "T34: the derived numbers are "
        + repr(tuple(document["number"] for document in first.value))
    )
    assert tuple(tuple(document["dependsOn"]) for document in first.value) == ((), (1,)), (
        "T34: the derived dependencies are "
        + repr(tuple(document["dependsOn"] for document in first.value))
    )
    assert first.value[0]["ticket"]["allowedPaths"] == [
        "skills/coding/pablo-atelier/scripts/atelier_kernel.py"
    ], "T34: the first ticket allows " + repr(first.value[0]["ticket"]["allowedPaths"])
    for document in first.value:
        read_back = kernel.parse_ticket_check(json.dumps(document["ticket"]["check"]))
        assert isinstance(read_back, kernel.Pass) and read_back.value == goal_check, (
            "T34: the derived check of step "
            + str(document["number"])
            + " is "
            + repr(read_back)
        )


def test_a_step_without_a_seam_or_without_tests_is_refused():
    """atelier kernel T35: a step without a seam or without tests is refused"""
    goal_check = kernel.TicketCheck(argv=("python3", "-V"), cwd=".", timeoutMs=30000)
    no_seam = plan_with_steps(plan_step_line(1, "Do the first step", seam="none"))
    refused = (
        ("a step that declares no seam", no_seam, "step 1 declares seam: none"),
        (
            "a step that declares no tests",
            plan_with_steps(
                plan_step_line(1, "Do the first step"),
                plan_step_line(2, "Do the second step", depends="1", tests="none"),
            ),
            "step 2 declares tests: none",
        ),
    )
    for label, text, defect in refused:
        parsed = kernel.parse_plan_steps(text)
        assert isinstance(parsed, kernel.Failure) and parsed.code == "TICKET_INVALID", (
            "T35: " + label + " gave " + repr(parsed)
        )
        assert defect in parsed.detail, "T35: " + label + " reported " + repr(parsed.detail)
    derived = kernel.derive_steps(
        no_seam,
        (
            {
                "repo": "repo",
                "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
                "contextPaths": [],
            },
        ),
        {"repo": goal_check},
    )
    assert isinstance(derived, kernel.Failure) and derived.code == "TICKET_INVALID", (
        "T35: the derivation of the seamless plan gave " + repr(derived)
    )
    assert "step 1" in derived.detail, (
        "T35: the derivation of the seamless plan reported " + repr(derived.detail)
    )


def test_a_step_line_declares_its_path_list():
    """atelier kernel T1: a step line declares several paths in where and parses to that path list"""
    line = plan_step_line(
        1,
        action="Declare the paths the step touches",
        where="src/a.py:10, tests/test_a.py:3",
    )
    parsed = kernel.parse_plan_steps(plan_with_steps(line))
    assert isinstance(parsed, kernel.Pass), "T1: the one-line plan gave " + repr(parsed)
    step = parsed.value[0]
    paths = getattr(step, "paths", None)
    assert paths == ("src/a.py", "tests/test_a.py"), "T1: the declared paths are " + repr(paths)


def test_an_absent_agent_slot_reads_code_implementer_and_a_worker_step_parses():
    """atelier kernel T2: an absent agent slot reads code-implementer and an explicit agent worker parses"""
    absent = plan_step_line(1, action="Leave the agent slot out of the line")
    worker = plan_step_line(1, action="Write the documentation fragment", agent="worker")
    parsed = kernel.parse_plan_steps(plan_with_steps(absent))
    assert isinstance(parsed, kernel.Pass), "T2: the line without an agent slot gave " + repr(parsed)
    agent = getattr(parsed.value[0], "agent", None)
    assert agent == "code-implementer", "T2: the absent agent slot reads " + repr(agent)
    parsed = kernel.parse_plan_steps(plan_with_steps(worker))
    assert isinstance(parsed, kernel.Pass), "T2: the worker line gave " + repr(parsed)
    agent = getattr(parsed.value[0], "agent", None)
    assert agent == "worker", "T2: the declared agent is " + repr(agent)


def test_an_agent_outside_the_closed_set_is_refused():
    """atelier kernel T3: an agent outside the closed set is refused naming the step and the agent"""
    line = plan_step_line(1, action="Name an agent the closed set does not carry", agent="code-reviewer")
    refused = kernel.parse_plan_steps(plan_with_steps(line))
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T3: the unknown agent line gave " + repr(refused)
    )
    assert "step 1" in refused.detail and "code-reviewer" in refused.detail, (
        "T3: the refusal names " + repr(refused.detail)
    )


def test_a_step_without_a_seam_or_without_tests_opens_only_for_a_worker():
    """atelier kernel T4: seam none and tests none are refused for a code-implementer step and admitted for a worker step"""
    refused = plan_step_line(1, action="Dispatch an implementer with no seam", seam="none")
    worker = plan_step_line(
        1,
        action="Join the documentation fragments",
        seam="none",
        tests="none",
        agent="worker",
    )
    rejected = kernel.parse_plan_steps(plan_with_steps(refused))
    assert isinstance(rejected, kernel.Failure) and rejected.code == "TICKET_INVALID", (
        "T4: the code-implementer line with no seam gave " + repr(rejected)
    )
    parsed = kernel.parse_plan_steps(plan_with_steps(worker))
    assert isinstance(parsed, kernel.Pass), "T4: the worker line gave " + repr(parsed)
    step = parsed.value[0]
    assert step.seam is None and step.tests == (), (
        "T4: the worker step declares seam " + repr(step.seam) + " and tests " + repr(step.tests)
    )


def test_a_fragment_outside_the_declared_paths_is_refused():
    """atelier kernel T5: a fragment outside the declared paths is refused and one inside is kept"""
    outside = plan_step_line(
        1,
        action="Declare a fragment outside the step",
        where="src/a.py",
        fragment="docs/x.md",
    )
    inside = plan_step_line(
        1,
        action="Declare a fragment inside the step",
        where="src/a.py, docs/x.md",
        fragment="docs/x.md",
    )
    refused = kernel.parse_plan_steps(plan_with_steps(outside))
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T5: the fragment outside the declared paths gave " + repr(refused)
    )
    parsed = kernel.parse_plan_steps(plan_with_steps(inside))
    assert isinstance(parsed, kernel.Pass), "T5: the fragment inside the step gave " + repr(parsed)
    fragment = getattr(parsed.value[0], "fragment", None)
    assert fragment == "docs/x.md", "T5: the kept fragment is " + repr(fragment)


def test_the_previous_schema_version_is_refused_as_unsupported():
    """atelier kernel T5: the previous schema version is refused as unsupported"""
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    result = kernel.parse_run_request(fixture("request-schema-3.json"), plan, goal, (identity,))
    assert isinstance(result, kernel.Failure) and result.code == "SCHEMA_UNSUPPORTED", (
        "T5: a schema-3 request gave " + repr(result)
    )


def test_a_request_that_declares_two_workspaces_is_accepted_against_both_measured_repositories():
    """atelier kernel T1: a request naming two workspaces is read against the two measured repositories"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["steps"] = [
        {
            "repo": "repo-a",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": "2" * 40},
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identities = (
        kernel.RepoIdentity(repo="repo-a", branch="run-a"),
        kernel.RepoIdentity(repo="repo-b", branch="run-b"),
    )
    accepted = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(accepted, kernel.Pass), "T1: the two-workspace request gave " + repr(accepted)
    assert accepted.value.workspaces == (
        kernel.Workspace(repo="repo-a", branch="run-a", baseCommit="1" * 40),
        kernel.Workspace(repo="repo-b", branch="run-b", baseCommit="2" * 40),
    ), "T1: the sealed workspaces are " + repr(accepted.value.workspaces)


def test_a_workspace_on_a_branch_its_repository_does_not_carry_is_refused():
    """atelier kernel T2: the declared branch must be the measured branch"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["steps"] = [
        {
            "repo": "repo-b",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-b", "branch": "other-branch", "baseCommit": "1" * 40}
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identities = (kernel.RepoIdentity(repo="repo-b", branch="run-b"),)
    refused = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T2: a workspace on another branch gave " + repr(refused)
    )
    assert (
        "repo-b" in refused.detail
        and "other-branch" in refused.detail
        and "run-b" in refused.detail
    ), "T2: the refusal names " + repr(refused.detail)


def test_a_measured_repository_the_request_leaves_out_is_refused():
    """atelier kernel T3: every measured repository is declared"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["steps"] = [
        {
            "repo": "repo-a",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40}
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identities = (
        kernel.RepoIdentity(repo="repo-a", branch="run-a"),
        kernel.RepoIdentity(repo="repo-b", branch="run-b"),
    )
    refused = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T3: the request that leaves out a measured repository gave " + repr(refused)
    )
    assert "repo-b" in refused.detail, "T3: the refusal names " + repr(refused.detail)


def test_a_request_that_declares_the_same_repository_twice_is_refused():
    """atelier kernel T4: a repository is named once"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["steps"] = [
        {
            "repo": "repo-a",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40},
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40},
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identities = (kernel.RepoIdentity(repo="repo-a", branch="run-a"),)
    refused = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T4: the request that repeats a repository gave " + repr(refused)
    )


def test_a_step_that_names_a_repository_the_run_does_not_declare_is_refused():
    """atelier kernel T8: a step belongs to a declared repository"""
    manifest = json.loads(fixture("request-valid.json"))
    manifest["steps"] = [
        {
            "repo": "repo-c",
            "allowedPaths": ["skills/coding/pablo-atelier/scripts/atelier_kernel.py"],
            "contextPaths": [],
        }
    ]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40}
    ]
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identities = (kernel.RepoIdentity(repo="repo-a", branch="run-a"),)
    refused = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T8: a step of an undeclared repository gave " + repr(refused)
    )
    assert "step 1" in refused.detail and "repo-c" in refused.detail, (
        "T8: the refusal names " + repr(refused.detail)
    )


def test_the_goal_area_is_measured_in_the_repository_the_step_names():
    """atelier kernel T9: containment applies in the path space of the step's repository"""
    goal = (
        "# Goal: one area and one forbidden path\n"
        "\n"
        "```atelier-goal\n"
        + json.dumps(
            {
                "areaScope": ["src"],
                "forbiddenPaths": ["src/secret"],
                "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
                "successCriteria": [
                    {"id": "SC-1", "observation": "every step stays inside src"}
                ],
            },
            indent=2,
        )
        + "\n```\n"
    ).encode("utf-8")
    identities = (kernel.RepoIdentity(repo="repo-b", branch="run-b"),)

    def plan_of(paths_first):
        """The plan of one case: every step line declares the paths its manifest hands over."""
        return plan_with_steps(
            plan_step_line(1, action="Do the first step", where=paths_first),
            plan_step_line(
                2, action="Do the second step", depends="1", tests="T9", where="src/x"
            ),
        ).encode("utf-8")

    def request(paths_first):
        plan = plan_of(paths_first)
        manifest = json.loads(fixture("request-valid.json"))
        manifest["approvedPlan"] = {
            "sha256": hashlib.sha256(plan).hexdigest(),
            "goalSha256": hashlib.sha256(goal).hexdigest(),
        }
        manifest["steps"] = [
            {"repo": "repo-b", "allowedPaths": [path], "contextPaths": []}
            for path in (paths_first, "src/x")
        ]
        manifest["workspaces"] = [
            {"repo": "repo-b", "branch": "run-b", "baseCommit": "2" * 40}
        ]
        return json.dumps(manifest)

    outside = kernel.parse_run_request(request("docs/x"), plan_of("docs/x"), goal, identities)
    assert isinstance(outside, kernel.Failure) and outside.code == "TICKET_OUTSIDE_GOAL", (
        "T9: a step outside the area of its repository gave " + repr(outside)
    )
    assert (
        "step 1" in outside.detail and "repo-b" in outside.detail and "docs/x" in outside.detail
    ), "T9: the refusal names " + repr(outside.detail)
    accepted = kernel.parse_run_request(request("src/x"), plan_of("src/x"), goal, identities)
    assert isinstance(accepted, kernel.Pass), "T9: a step inside the area gave " + repr(accepted)
    assert tuple(step.repo for step in accepted.value.steps) == ("repo-b", "repo-b"), (
        "T9: the sealed steps belong to " + repr(tuple(step.repo for step in accepted.value.steps))
    )
    assert accepted.value.steps[1].ticket.allowedPaths == ("src/x",), (
        "T9: the second step allows " + repr(accepted.value.steps[1].ticket.allowedPaths)
    )


def test_a_one_repository_goal_with_a_universal_check_is_accepted_unchanged():
    """atelier kernel T361: a one repository goal with a universal check is accepted unchanged"""
    parsed = kernel.parse_goal(fixture("goal-valid.md"))
    assert isinstance(parsed, kernel.Pass), "T361: the valid goal gave " + repr(parsed)
    goal = parsed.value
    checks = getattr(goal, "checks", None)
    assert checks is not None, "T361: the goal projects no checks: " + repr(goal)
    assert tuple(checks.rows) == (), "T361: the goal declares the checks rows " + repr(checks.rows)
    declared = kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/atelier", "-q"), cwd=".", timeoutMs=300000
    )
    assert checks.universal == declared, "T361: the universal check is " + repr(checks.universal)
    plan = fixture("plan.txt").encode("utf-8")
    goal_bytes = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    accepted = kernel.parse_run_request(fixture("request-valid.json"), plan, goal_bytes, (identity,))
    assert isinstance(accepted, kernel.Pass), "T361: the valid request gave " + repr(accepted)
    assert accepted.value.steps[0].ticket.check == declared, (
        "T361: the check of the derived step is " + repr(accepted.value.steps[0].ticket.check)
    )


def goal_document(block):
    """Return a goal document whose atelier-goal block is the object the case hands over."""
    return (
        "# Goal: one closed document\n"
        "\n"
        "A kernel case reads the authority the fenced block declares.\n"
        "\n"
        "```atelier-goal\n" + json.dumps(block, indent=2) + "\n```\n"
    )


def test_a_goal_declares_one_check_per_repository_and_the_universal_check_is_the_fallback():
    """atelier kernel T362: a goal declares one check per repository and the universal check is the fallback"""
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "checks": {"repo-a": {"argv": ["python3", "-m", "pytest", "tests/a", "-q"], "cwd": ".", "timeoutMs": 2000}},
        "successCriteria": [{"id": "SC-1", "observation": "one check per repository"}],
    }
    parsed = kernel.parse_goal(goal_document(block))
    assert isinstance(parsed, kernel.Pass), "T362: the goal gave " + repr(parsed)
    checks = parsed.value.checks
    of = getattr(checks, "of", None)
    assert callable(of), "T362: the checks expose no of accessor: " + repr(checks)
    assert of("repo-a") == kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/a", "-q"), cwd=".", timeoutMs=2000
    ), "T362: the check of repo-a is " + repr(of("repo-a"))
    assert of("repo-b") == kernel.TicketCheck(
        argv=("python3", "-V"), cwd=".", timeoutMs=1000
    ), "T362: the check of repo-b is " + repr(of("repo-b"))
    assert tuple(name for name, _ in checks.rows) == ("repo-a",), (
        "T362: the rows are " + repr(checks.rows)
    )
    two = kernel.parse_goal(fixture("goal-checks-two-repos.md"))
    assert isinstance(two, kernel.Pass), "T362: the two-repository goal gave " + repr(two)
    assert two.value.checks.universal is None, (
        "T362: the two-repository goal declares the universal check "
        + repr(two.value.checks.universal)
    )
    assert two.value.checks.of("repo-a") == kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/a", "-q"), cwd=".", timeoutMs=30000
    ), "T362: the check of repo-a is " + repr(two.value.checks.of("repo-a"))
    assert two.value.checks.of("repo-b") == kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/b", "-q"), cwd=".", timeoutMs=60000
    ), "T362: the check of repo-b is " + repr(two.value.checks.of("repo-b"))
    assert two.value.checks.of("repo-c") is None, (
        "T362: the repository the map leaves out resolves to " + repr(two.value.checks.of("repo-c"))
    )


def test_a_goal_that_declares_neither_check_nor_checks_is_goal_invalid():
    """atelier kernel T363: a goal that declares neither check nor checks is GOAL_INVALID"""
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "successCriteria": [{"id": "SC-1", "observation": "one check per repository"}],
    }
    for label, document in (
        ("the block that declares no check", block),
        ("the block whose checks map is empty", dict(block, checks={})),
    ):
        refused = kernel.parse_goal(goal_document(document))
        assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
            "T363: " + label + " gave " + repr(refused)
        )
        assert "check" in refused.detail and "checks" in refused.detail, (
            "T363: " + label + " reported " + repr(refused.detail)
        )


def test_the_checks_map_refuses_a_key_that_is_not_a_repository_name_and_a_row_that_is_not_a_check():
    """atelier kernel T364: the checks map refuses a key that is not a repository name and a row that is not a check"""
    check = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    refused = (
        ("a key that escapes the repository", {"../x": check}, "../x"),
        ("a key that is a path", {"src/repo-a": check}, "src/repo-a"),
        ("a key that is empty", {"": check}, "the goal.checks key"),
        ("a row that is no object", {"repo-a": []}, "the goal.checks[repo-a]"),
        ("a row that is no check", {"repo-a": "python3 -V"}, "the goal.checks[repo-a]"),
        ("a row that misses its timeout", {"repo-a": {"argv": ["python3", "-V"], "cwd": "."}}, "timeoutMs"),
    )
    for label, checks, named in refused:
        block = {
            "areaScope": ["src"],
            "forbiddenPaths": [],
            "check": check,
            "checks": checks,
            "successCriteria": [{"id": "SC-1", "observation": "one check per repository"}],
        }
        result = kernel.parse_goal(goal_document(block))
        assert isinstance(result, kernel.Failure) and result.code == "GOAL_INVALID", (
            "T364: " + label + " gave " + repr(result)
        )
        assert named in result.detail, "T364: " + label + " reported " + repr(result.detail)
        assert "unknown field" not in result.detail, (
            "T364: " + label + " refused the map as an unknown field: " + repr(result.detail)
        )


def test_each_derived_step_ticket_carries_the_check_of_its_repository():
    """atelier kernel T365: each derived step ticket carries the check of its repository"""
    first = kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/a", "-q"), cwd=".", timeoutMs=30000
    )
    second = kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/b", "-q"), cwd=".", timeoutMs=60000
    )
    lines = (
        plan_step_line(1, "Do the first step", where="src/a.py"),
        plan_step_line(2, "Do the second step", depends="1", where="tests/b.py"),
    )
    declared = (
        {"repo": "repo-a", "allowedPaths": ["src/a.py"], "contextPaths": []},
        {"repo": "repo-b", "allowedPaths": ["tests/b.py"], "contextPaths": []},
    )
    plan = plan_with_steps(*lines).encode("utf-8")
    goal = fixture("goal-checks-two-repos.md").encode("utf-8")
    manifest = json.loads(fixture("request-valid.json"))
    manifest["approvedPlan"] = {
        "sha256": hashlib.sha256(plan).hexdigest(),
        "goalSha256": hashlib.sha256(goal).hexdigest(),
    }
    manifest["steps"] = [dict(row) for row in declared]
    manifest["workspaces"] = [
        {"repo": "repo-a", "branch": "run-a", "baseCommit": "1" * 40},
        {"repo": "repo-b", "branch": "run-b", "baseCommit": "2" * 40},
    ]
    identities = (
        kernel.RepoIdentity(repo="repo-a", branch="run-a"),
        kernel.RepoIdentity(repo="repo-b", branch="run-b"),
    )
    accepted = kernel.parse_run_request(json.dumps(manifest), plan, goal, identities)
    assert isinstance(accepted, kernel.Pass), "T365: the two-repository request gave " + repr(accepted)
    sealed = tuple(step.ticket.check for step in accepted.value.steps)
    assert sealed == (first, second), "T365: the sealed checks are " + repr(sealed)
    derived = kernel.derive_steps(
        plan.decode("utf-8"), declared, {"repo-a": first, "repo-b": second}
    )
    assert isinstance(derived, kernel.Pass), "T365: the derivation gave " + repr(derived)
    argv = tuple(document["ticket"]["check"]["argv"] for document in derived.value)
    assert argv == (
        ["python3", "-m", "pytest", "tests/a", "-q"],
        ["python3", "-m", "pytest", "tests/b", "-q"],
    ), "T365: the derived checks are " + repr(argv)
    area = ("src", "tests")
    own = kernel.contain_step(area, ("CHANGELOG.md",), ("src/a.py",), first, first)
    assert own.ok is True, "T365: the step with its own check gave " + repr(own)
    foreign = kernel.contain_step(area, ("CHANGELOG.md",), ("src/a.py",), second, first)
    assert foreign.ok is False, "T365: the step with the foreign check gave " + repr(foreign)
    assert foreign.code == "TICKET_OUTSIDE_GOAL", (
        "T365: the foreign check carries " + repr(foreign.code)
    )
    assert foreign.reason == "checkMismatch", (
        "T365: the foreign check carries " + repr(foreign.reason)
    )


def test_one_declared_repository_returns_the_repository_of_a_run_of_one_and_refuses_a_run_of_several():
    """atelier kernel T366: one declared repository returns the row of a run of one and refuses a run of none or several"""
    alone = {
        "repos": [{"name": "repo-a", "dir": "/run/repo-a", "branch": "run-a", "head": "1" * 40}]
    }
    found = kernel.one_declared_repository(alone)
    assert isinstance(found, kernel.Pass), "T366: the run of one gave " + repr(found)
    assert found.value == alone["repos"][0], "T366: the run of one gave " + repr(found.value)

    for count, repos in (
        (0, []),
        (
            2,
            [
                {"name": "repo-a", "dir": "/run/repo-a", "branch": "run-a", "head": "1" * 40},
                {"name": "repo-b", "dir": "/run/repo-b", "branch": "run-b", "head": "2" * 40},
            ],
        ),
    ):
        refused = kernel.one_declared_repository({"repos": repos})
        assert isinstance(refused, kernel.Failure), (
            "T366: the run of " + str(count) + " gave " + repr(refused)
        )
        assert refused.code == "STORE_INCONSISTENT", (
            "T366: the run of " + str(count) + " carries " + repr(refused.code)
        )
        assert str(count) + " repositories" in refused.detail, (
            "T366: the run of " + str(count) + " reasons " + repr(refused.detail)
        )


def test_the_kernel_exposes_one_declared_repository_and_no_sole_accessor():
    """atelier kernel T56: the kernel exposes one declared repository and no sole accessor"""
    assert callable(kernel.one_declared_repository), (
        "T56: one_declared_repository is " + repr(kernel.one_declared_repository)
    )
    for name in ("sole_repository", "sole_workspace"):
        assert not hasattr(kernel, name), (
            "T56: the kernel still exposes " + name + " as " + repr(getattr(kernel, name))
        )
    source = inspect.getsource(kernel)
    for name in ("sole_repository", "sole_workspace"):
        assert name not in source, "T56: the kernel source still carries " + repr(name)


def test_the_plan_output_contract_holds_and_yields_its_steps_and_test_ids():
    """atelier kernel T373: a plan that carries the output contract yields its steps and its test ids"""
    validate_plan = getattr(kernel, "validate_plan", None)
    assert callable(validate_plan), (
        "T373: the kernel exposes no validate_plan validator: " + repr(validate_plan)
    )
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
    )
    accepted = validate_plan(plan)
    assert isinstance(accepted, kernel.Pass), (
        "T373: the contracted plan gave " + repr(accepted)
    )
    assert isinstance(accepted.value, kernel.PlanDocument), (
        "T373: the contracted plan yielded " + repr(accepted.value)
    )
    steps = accepted.value.steps
    assert len(steps) == 1, "T373: the contracted plan yielded " + repr(steps)
    assert steps[0].tests == ("T1",), (
        "T373: the contracted plan yielded the step tests " + repr(steps[0].tests)
    )
    assert accepted.value.testIds == ("T1",), (
        "T373: the contracted plan yielded the test ids " + repr(accepted.value.testIds)
    )


def test_a_plan_without_a_required_heading_is_refused_naming_it():
    """atelier kernel T374: a plan without a required heading is refused naming it"""
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
        headings=("## TECHNICAL",),
    )
    refused = kernel.validate_plan(plan)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T374: the plan without the ## PLAN heading gave " + repr(refused)
    )
    assert refused.detail == "the plan carries no ## PLAN heading", (
        "T374: the plan without the ## PLAN heading reasons " + repr(refused.detail)
    )


def test_a_plan_without_a_contracts_block_is_refused():
    """atelier kernel T375: a plan without the Contracts block is refused naming it"""
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
        contracts=False,
    )
    refused = kernel.validate_plan(plan)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T375: the plan without the Contracts block gave " + repr(refused)
    )
    assert refused.detail == "the plan carries no Contracts block", (
        "T375: the plan without the Contracts block reasons " + repr(refused.detail)
    )


def test_a_numbered_test_line_off_the_six_field_grammar_is_refused_naming_the_line():
    """atelier kernel T376: a numbered test line off the six-field grammar is refused naming the line"""
    row = "| T1 | S1 | name | input -> expected | boundary |"
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator"),),
        (row,),
    )
    refused = kernel.validate_plan(plan)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T376: the plan whose test line carries five fields gave " + repr(refused)
    )
    assert "the numbered test line does not follow the test-line format: " + row in (
        refused.detail
    ), "T376: the five-field test line reasons " + repr(refused.detail)


def test_a_step_naming_a_test_id_the_plan_does_not_declare_is_refused_naming_step_and_id():
    """atelier kernel T377: a step naming a test id the plan does not declare is refused naming step and id"""
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator", tests="T9"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
    )
    refused = kernel.validate_plan(plan)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T377: the plan whose step names T9 gave " + repr(refused)
    )
    assert refused.detail == (
        "step 1 names the test line T9, which the plan does not declare"
    ), "T377: the plan whose step names T9 reasons " + repr(refused.detail)


def test_a_test_line_id_declared_twice_is_refused_naming_the_id():
    """atelier kernel T378: a test line id declared twice is refused naming the id"""
    row = "| T1 | S1 | name | input -> expected | boundary | C |"
    plan = contracted_plan(
        (plan_step_line(1, "Add the plan output contract validator"),),
        (row, row),
    )
    refused = kernel.validate_plan(plan)
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T378: the plan declaring T1 twice gave " + repr(refused)
    )
    assert refused.detail == "the plan declares the test line T1 twice", (
        "T378: the plan declaring T1 twice reasons " + repr(refused.detail)
    )


def test_the_validator_tolerates_pipes_and_both_arrows_of_the_published_test_line():
    """atelier kernel T379: the validator tolerates leading and trailing pipes and both arrows of the test line"""
    plan = contracted_plan(
        (
            plan_step_line(1, "Guard the binary files of the workspace", tests="T7"),
            plan_step_line(2, "Guard the bonus sets of the workspace", tests="T8"),
        ),
        (
            "| T7 | S-resources | n | 65 ids -> 65 PNG | boundary | C |",
            "T8 | S-mob | n | set -> bonus | branch | C",
        ),
    )
    accepted = kernel.validate_plan(plan)
    assert isinstance(accepted, kernel.Pass), (
        "T379: the plan of the two rows gave " + repr(accepted)
    )
    assert accepted.value.testIds == ("T7", "T8"), (
        "T379: the plan of the two rows yielded " + repr(accepted.value.testIds)
    )


def test_a_run_request_whose_plan_misses_the_output_contract_is_refused_at_the_seal_gate():
    """atelier kernel T380: a run request whose plan misses the output contract is refused at the seal gate"""
    plan = contracted_plan(
        (plan_step_line(1, "Close the kernel vocabulary and the shapes the run parses"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
        headings=("## TECHNICAL",),
    )
    manifest = json.loads(fixture("request-valid.json"))
    manifest["approvedPlan"]["sha256"] = hashlib.sha256(plan.encode("utf-8")).hexdigest()
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    refused = kernel.parse_run_request(
        json.dumps(manifest), plan.encode("utf-8"), goal, (identity,)
    )
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T380: the plan without the ## PLAN heading gave " + repr(refused)
    )
    assert refused.detail == "the plan carries no ## PLAN heading", (
        "T380: the plan without the ## PLAN heading reasons " + repr(refused.detail)
    )


def test_a_repair_manifest_whose_plan_misses_the_output_contract_is_refused_at_the_seal_gate():
    """atelier kernel T381: a repair manifest whose plan misses the output contract is refused at the seal gate"""
    plan = contracted_plan(
        (plan_step_line(1, "Close the kernel vocabulary and the shapes the run parses"),),
        ("| T1 | S1 | name | input -> expected | boundary | C |",),
        contracts=False,
    )
    manifest = json.loads(fixture("request-valid.json"))
    manifest["approvedPlan"]["sha256"] = hashlib.sha256(plan.encode("utf-8")).hexdigest()
    manifest["resolvedFindings"] = [{"round": 1, "repo": "agentic-toolkit", "id": "H1"}]
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    refused = kernel.parse_run_request(
        json.dumps(manifest), plan.encode("utf-8"), goal, (identity,)
    )
    assert isinstance(refused, kernel.Failure) and refused.code == "TICKET_INVALID", (
        "T381: the repair plan without the Contracts block gave " + repr(refused)
    )
    assert refused.detail == "the plan carries no Contracts block", (
        "T381: the repair plan without the Contracts block reasons " + repr(refused.detail)
    )


def test_the_plan_test_line_reader_returns_its_ids_and_its_defects():
    """atelier kernel T395: the plan test-line reader returns its ids and its defects and takes no list to mutate"""
    reader = getattr(kernel, "_read_plan_test_lines", None)
    assert callable(reader), (
        "T395: the kernel exposes no plan test-line reader: " + repr(reader)
    )
    parameters = list(inspect.signature(reader).parameters)
    assert parameters == ["plan_text"], (
        "T395: the plan test-line reader takes " + repr(parameters)
    )
    returned = typing.get_type_hints(reader).get("return")
    assert returned == typing.Tuple[typing.Tuple[str, ...], typing.Tuple[str, ...]], (
        "T395: the plan test-line reader returns " + repr(returned)
    )


def test_a_contracts_block_written_as_a_bold_lead_in_counts_as_the_block():
    """atelier kernel T405: a Contracts block written as a bold lead-in counts as the block"""
    line = plan_step_line(1, "Add the plan output contract validator")
    rows = ("| T1 | S1 | name | input -> expected | boundary | C |",)
    for marker in ("**Contracts**", "- **Contracts**"):
        plan = contracted_plan((line,), rows, contracts=False).replace(
            "## Test plan (lines verbatim)",
            marker + "\n\n## Test plan (lines verbatim)",
        )
        accepted = kernel.validate_plan(plan)
        assert isinstance(accepted, kernel.Pass), (
            "T405: the plan whose only Contracts marker is "
            + marker
            + " gave "
            + repr(accepted)
        )
        steps = accepted.value.steps
        assert len(steps) == 1, (
            "T405: the plan whose only Contracts marker is "
            + marker
            + " yielded "
            + repr(steps)
        )
        assert steps[0].tests == ("T1",), (
            "T405: the plan whose only Contracts marker is "
            + marker
            + " yielded the step tests "
            + repr(steps[0].tests)
        )
        assert accepted.value.testIds == ("T1",), (
            "T405: the plan whose only Contracts marker is "
            + marker
            + " yielded the test ids "
            + repr(accepted.value.testIds)
        )


CERT_BASE = "0123456789abcdef0123456789abcdef01234567"
CERT_APP = "86a21278f650fa127c3dee9a3900ad8e9fdcab567c9b9eb88c5acd339af8e31f"
CERT_TEST = "54530fb5a4caff248f44102641054e2e779ccc1bdc579e10b1db443d0207ee1b"


def certificate_bytes(edit=None):
    document = json.loads(fixture("certificate-valid.json"))
    if edit is not None:
        edit(document)
    return json.dumps(document).encode("utf-8")


def certificate_failure(raw):
    outcome = kernel.parse_certificate(raw)
    assert isinstance(outcome, kernel.Failure), "certificate accepted: " + repr(outcome)
    assert outcome.code == "CERTIFICATE_INVALID", "code " + outcome.code
    return outcome.detail


def test_the_closed_certificate_key_table_names_the_accepted_keys_of_every_level():
    """atelier kernel T475: the closed certificate key table names the accepted keys of every level"""
    removals = (
        ("_type", lambda d: d.pop("_type")),
        ("predicate", lambda d: d.pop("predicate")),
        ("predicateType", lambda d: d.pop("predicateType")),
        ("subject", lambda d: d.pop("subject")),
        ("subject.digest", lambda d: d["subject"][0].pop("digest")),
        ("subject.name", lambda d: d["subject"][0].pop("name")),
        ("subject.digest.sha256", lambda d: d["subject"][0]["digest"].pop("sha256")),
        ("predicate.baseCommit", lambda d: d["predicate"].pop("baseCommit")),
        ("predicate.command", lambda d: d["predicate"].pop("command")),
        ("predicate.cwd", lambda d: d["predicate"].pop("cwd")),
        ("predicate.green", lambda d: d["predicate"].pop("green")),
        ("predicate.red", lambda d: d["predicate"].pop("red")),
        ("predicate.testFile", lambda d: d["predicate"].pop("testFile")),
        ("predicate.testId", lambda d: d["predicate"].pop("testId")),
    )
    for key, edit in removals:
        detail = certificate_failure(certificate_bytes(edit))
        assert "is missing the field: " + key in detail, "T475: " + key + " in " + detail


def test_a_certificate_in_the_layout_certify_writes_is_accepted_with_its_base_commit_and_subject_rows():
    """atelier kernel T476: a certificate in the layout certify writes is accepted with its base commit and subject rows"""
    outcome = kernel.parse_certificate(fixture("certificate-valid.json").encode("utf-8"))
    assert isinstance(outcome, kernel.Pass), "T476: refused " + repr(outcome)
    assert outcome.value.baseCommit == CERT_BASE, "T476: base " + outcome.value.baseCommit
    assert outcome.value.subject == (
        kernel.CertificateSubject("src/example.py", CERT_APP),
        kernel.CertificateSubject("tests/test_example.py", CERT_TEST),
    ), "T476: subject " + repr(outcome.value.subject)


def test_a_key_outside_the_closed_table_is_certificate_invalid_naming_the_key():
    """atelier kernel T477: a key outside the closed table is CERTIFICATE_INVALID naming the key"""
    cases = (
        (lambda d: d.update(signature="x"), "signature"),
        (lambda d: d["subject"][0].update(uri="x"), "subject.uri"),
        (lambda d: d["subject"][0]["digest"].update(sha512="x"), "subject.digest.sha512"),
        (lambda d: d["predicate"].update(timestamp="x"), "predicate.timestamp"),
    )
    for edit, key in cases:
        detail = certificate_failure(certificate_bytes(edit))
        assert "carries the unknown field: " + key in detail, "T477: " + key + " in " + detail


def test_bytes_that_are_not_utf8_not_json_or_not_an_object_are_invalid_naming_the_defect():
    """atelier kernel T478: bytes that are not UTF-8, not JSON or not an object are invalid naming the defect"""
    for raw, word in ((b"\xff\xfe", "UTF-8"), (b"{", "JSON"), (b"[]", "object")):
        detail = certificate_failure(raw)
        assert word in detail, "T478: " + word + " in " + detail


def test_a_certificate_with_no_subject_row_is_invalid():
    """atelier kernel T479: a certificate with no subject row is invalid"""
    empty = certificate_failure(certificate_bytes(lambda d: d.update(subject=[])))
    assert "carries no subject row" in empty, "T479: " + empty
    absent = certificate_failure(certificate_bytes(lambda d: d.pop("subject")))
    assert "is missing the field: subject" in absent, "T479: " + absent


def test_a_subject_that_is_present_but_not_an_array_is_invalid_naming_it():
    """atelier kernel T509: a subject that is present but not an array is invalid naming it"""
    for value in ({}, "x", None):
        detail = certificate_failure(certificate_bytes(lambda d, v=value: d.update(subject=v)))
        assert "subject is not an array" in detail, "T509: " + repr(value) + " in " + detail


def test_a_subject_name_that_is_not_a_repository_relative_path_is_invalid_naming_it():
    """atelier kernel T480: a subject name that is not a repository-relative path is invalid naming it"""
    for name in ("/etc/passwd", "../x.py", "src/../../x.py", "C:/x.py", "src\\x.py", "", ".git/config"):
        detail = certificate_failure(
            certificate_bytes(lambda d, n=name: d["subject"][0].update(name=n))
        )
        assert "subject name " + name + " is not a path inside the repository" in detail, (
            "T480: " + repr(name) + " in " + detail
        )
    detail = certificate_failure(certificate_bytes(lambda d: d["subject"][0].update(name=7)))
    assert "subject row 0" in detail, "T480: integer name in " + detail
    nested = certificate_bytes(lambda d: d["subject"][0].update(name="src/nested/x.py"))
    assert isinstance(kernel.parse_certificate(nested), kernel.Pass), "T480: nested path refused"


def test_a_missing_table_key_a_foreign_type_or_a_malformed_digest_or_base_commit_is_invalid():
    """atelier kernel T481: a missing table key, a foreign type or a malformed digest or base commit is invalid"""
    cases = (
        (lambda d: d["predicate"].pop("green"), "is missing the field: predicate.green"),
        (lambda d: d.update(_type="other"), "_type is not"),
        (lambda d: d.update(predicateType="other"), "predicateType is not"),
        (lambda d: d["subject"][0]["digest"].update(sha256="abc"), "digest.sha256 is not a sha256"),
        (lambda d: d["predicate"].update(baseCommit=7), "predicate.baseCommit is not a string"),
    )
    for edit, expected in cases:
        detail = certificate_failure(certificate_bytes(edit))
        assert expected in detail, "T481: " + expected + " in " + detail


def test_a_predicate_that_is_not_an_object_is_invalid_naming_the_predicate():
    """atelier kernel T499: a predicate that is not an object is invalid naming the predicate"""
    for value in ("x", [], None):
        detail = certificate_failure(certificate_bytes(lambda d, v=value: d.update(predicate=v)))
        assert "predicate is not an object" in detail, "T499: " + repr(value) + " in " + detail


def test_a_subject_row_or_its_digest_that_is_not_an_object_is_invalid_naming_the_row():
    """atelier kernel T500: a subject row or its digest that is not an object is invalid naming the row"""
    row = certificate_failure(certificate_bytes(lambda d: d.update(subject=["x"])))
    assert "subject row 0 is not an object" in row, "T500: row in " + row
    digest = certificate_failure(certificate_bytes(lambda d: d["subject"][0].update(digest="x")))
    assert "subject row 0 digest is not an object" in digest, "T500: digest in " + digest


def test_a_certificate_with_several_defects_is_refused_for_the_first_non_object_then_unknown_then_missing():
    """atelier kernel T510: a certificate with several defects is refused for the first non-object value, then the first unknown field, then the first missing field"""
    cases = (
        (lambda d: (d.update(predicate="x"), d.update(signature=1)), "predicate is not an object"),
        (
            lambda d: (d["subject"][0].update(digest="x"), d.update(predicate="x")),
            "subject row 0 digest is not an object",
        ),
        (
            lambda d: (d["subject"].__setitem__(1, "x"), d["subject"][0].update(uri="u")),
            "subject row 1 is not an object",
        ),
        (lambda d: (d.update(signature=1), d.pop("_type")), "carries the unknown field: signature"),
        (
            lambda d: (d["subject"][0].update(uri="u"), d.pop("_type")),
            "carries the unknown field: subject.uri",
        ),
        (
            lambda d: (
                d["subject"][0]["digest"].update(sha512="x"),
                d["predicate"].update(timestamp=1),
            ),
            "carries the unknown field: subject.digest.sha512",
        ),
        (
            lambda d: (d.pop("_type"), d["predicate"].pop("green")),
            "is missing the field: _type",
        ),
    )
    for edit, expected in cases:
        detail = certificate_failure(certificate_bytes(edit))
        assert detail == expected, "T510: " + expected + " in " + detail


def test_a_base_commit_other_than_the_attempt_base_head_is_a_mismatch_naming_the_repository_and_both_commits():
    """atelier kernel T482: a base commit other than the attempt base head is a mismatch naming the repository and both commits"""
    certificate = kernel.Certificate("a" * 40, (kernel.CertificateSubject("src/a.py", "1" * 64),))
    errors = kernel.certificate_mismatches(
        certificate, "repo-a", "b" * 40, ("src",), {"src/a.py": "1" * 64}
    )
    assert len(errors) == 1, "T482: " + repr(errors)
    assert errors[0].code == "CERTIFICATE_MISMATCH", "T482: code " + errors[0].code
    for needle in ("repo-a", "a" * 40, "b" * 40):
        assert needle in errors[0].detail, "T482: " + needle + " in " + errors[0].detail


def test_a_subject_digest_the_tree_does_not_hold_or_a_path_it_lacks_is_a_mismatch_naming_the_path():
    """atelier kernel T483: a subject digest the tree does not hold or a path it lacks is a mismatch naming the path"""
    certificate = kernel.Certificate(
        "b" * 40,
        (
            kernel.CertificateSubject("src/a.py", "1" * 64),
            kernel.CertificateSubject("src/b.py", "2" * 64),
            kernel.CertificateSubject("src/c.py", "3" * 64),
        ),
    )
    digests = {"src/a.py": "1" * 64, "src/b.py": "9" * 64, "src/c.py": None}
    errors = kernel.certificate_mismatches(certificate, "repo-a", "b" * 40, ("src",), digests)
    assert [error.code for error in errors] == ["CERTIFICATE_MISMATCH"] * 2, "T483: " + repr(errors)
    assert [error.paths for error in errors] == [("src/b.py",), ("src/c.py",)], "T483: " + repr(errors)
    assert "src/b.py" in errors[0].detail and "src/c.py" in errors[1].detail, "T483: " + repr(errors)
    equal = {"src/a.py": "1" * 64, "src/b.py": "2" * 64, "src/c.py": "3" * 64}
    assert kernel.certificate_mismatches(certificate, "repo-a", "b" * 40, ("src",), equal) == (), "T483: equal digests refused"


def test_the_final_check_pair_falls_back_to_the_effective_check():
    """atelier kernel T516: the final check pair falls back to the effective step check"""
    check = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    final = {"argv": ["python3", "-m", "pytest", "tests/final", "-q"], "cwd": ".", "timeoutMs": 2000}
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": check,
        "checks": {"repo-a": {"argv": ["python3", "-m", "pytest", "tests/a", "-q"], "cwd": ".", "timeoutMs": 1500}},
        "finalCheck": final,
        "finalChecks": {"repo-a": {"argv": ["python3", "-m", "pytest", "tests/a", "-q"], "cwd": ".", "timeoutMs": 2500}},
        "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
    }
    parsed = kernel.parse_goal(goal_document(block))
    assert isinstance(parsed, kernel.Pass), "T516: the goal gave " + repr(parsed)
    goal = parsed.value
    assert kernel.goal_final_check(goal, "repo-a") == kernel.Pass(
        kernel.TicketCheck(
            argv=("python3", "-m", "pytest", "tests/a", "-q"), cwd=".", timeoutMs=2500
        )
    ), "T516: the final check of repo-a is " + repr(kernel.goal_final_check(goal, "repo-a"))
    assert kernel.goal_final_check(goal, "repo-b") == kernel.Pass(
        kernel.TicketCheck(
            argv=("python3", "-m", "pytest", "tests/final", "-q"), cwd=".", timeoutMs=2000
        )
    ), "T516: the final check of repo-b is " + repr(kernel.goal_final_check(goal, "repo-b"))
    fallback = dict(block)
    del fallback["finalCheck"]
    del fallback["finalChecks"]
    plain = kernel.parse_goal(goal_document(fallback))
    assert isinstance(plain, kernel.Pass), "T516: the goal without a final pair gave " + repr(plain)
    assert kernel.goal_final_check(plain.value, "repo-a") == kernel.Pass(
        kernel.TicketCheck(
            argv=("python3", "-m", "pytest", "tests/a", "-q"), cwd=".", timeoutMs=1500
        )
    ), "T516: the final check without a final pair fell back to " + repr(
        kernel.goal_final_check(plain.value, "repo-a")
    )
    declared = kernel.declared_final_checks(plain.value, ("repo-a", "repo-b"))
    assert isinstance(declared, kernel.Pass), "T516: declared final checks gave " + repr(declared)
    assert [name for name, _ in declared.value] == ["repo-a", "repo-b"], (
        "T516: the declared final checks name " + repr(declared.value)
    )


def test_a_final_check_with_a_defect_is_goal_invalid():
    """atelier kernel T517: a final check with a defect is GOAL_INVALID naming the final key"""
    check = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": check,
        "finalChecks": {"repo-a": {"argv": ["python3", "-V"], "cwd": "."}},
        "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
    }
    refused = kernel.parse_goal(goal_document(block))
    assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
        "T517: the defective final check gave " + repr(refused)
    )
    assert "the goal.finalChecks[repo-a]" in refused.detail, (
        "T517: the refusal names " + repr(refused.detail)
    )
    wrong_key = dict(block)
    wrong_key["finalChecks"] = {"../x": check}
    second = kernel.parse_goal(goal_document(wrong_key))
    assert isinstance(second, kernel.Failure) and "the goal.finalChecks key" in second.detail, (
        "T517: the bad final key gave " + repr(second)
    )


def test_a_universal_final_check_without_a_limit_is_goal_invalid():
    """atelier kernel T520: a universal final check missing its limit is GOAL_INVALID naming the goal.finalCheck"""
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000},
        "finalCheck": {"argv": ["python3", "-V"], "cwd": "."},
        "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
    }
    refused = kernel.parse_goal(goal_document(block))
    assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
        "T520: the final check without a limit gave " + repr(refused)
    )
    assert "the goal.finalCheck.timeoutMs must be a positive integer" in refused.detail, (
        "T520: the refusal names " + repr(refused.detail)
    )


def test_a_final_checks_map_that_is_an_array_is_goal_invalid():
    """atelier kernel T521: a finalChecks array is GOAL_INVALID naming the goal.finalChecks"""
    row = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    block = {
        "areaScope": ["src"],
        "forbiddenPaths": [],
        "check": row,
        "finalChecks": [row],
        "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
    }
    refused = kernel.parse_goal(goal_document(block))
    assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
        "T521: the final checks array gave " + repr(refused)
    )
    assert "the goal.finalChecks must be a JSON object" in refused.detail, (
        "T521: the refusal names " + repr(refused.detail)
    )


def test_a_goal_that_declares_only_a_final_check_pair_declares_no_effective_check():
    """atelier kernel T522: a goal that declares only a final check pair is GOAL_INVALID"""
    row = {"argv": ["python3", "-V"], "cwd": ".", "timeoutMs": 1000}
    for label, pair in (
        ("the universal final check", {"finalCheck": row}),
        ("the final checks map", {"finalChecks": {"repo-a": row}}),
    ):
        block = {
            "areaScope": ["src"],
            "forbiddenPaths": [],
            "successCriteria": [{"id": "SC-1", "observation": "one final check per repository"}],
        }
        block.update(pair)
        refused = kernel.parse_goal(goal_document(block))
        assert isinstance(refused, kernel.Failure) and refused.code == "GOAL_INVALID", (
            "T522: " + label + " alone gave " + repr(refused)
        )
        assert "the goal declares neither check nor checks" in refused.detail, (
            "T522: " + label + " alone reasons " + repr(refused.detail)
        )


def test_the_planner_dispatch_emits_both_check_pairs_through_one_helper():
    """atelier kernel T526: the planner dispatch emits both check pairs through one helper"""
    helper = getattr(kernel, "_dispatch_check_lines", None)
    assert callable(helper), (
        "T526: the kernel exposes no _dispatch_check_lines helper: " + repr(helper)
    )
    dispatch_source = inspect.getsource(kernel.build_planner_dispatch)
    for label, call in (
        ("the goal check", '_dispatch_check_lines(goal.checks, "check", "checks")'),
        (
            "the final check",
            '_dispatch_check_lines(goal.finalChecks, "finalCheck", "finalChecks")',
        ),
    ):
        assert call in dispatch_source, (
            "T526: build_planner_dispatch does not call the helper for "
            + label
            + ": "
            + repr(call)
        )
    assert "_dispatch_check_line(" not in dispatch_source, (
        "T526: build_planner_dispatch still spells a check line of its own"
    )
    helper_source = inspect.getsource(helper)
    assert "_dispatch_check_line(" in helper_source, (
        "T526: the helper does not spell a check line: " + repr(helper_source)
    )
    module_source = inspect.getsource(kernel)
    outside = module_source.replace(helper_source, "")
    stray = [
        line.strip() for line in outside.splitlines() if "_dispatch_check_line(" in line
    ]
    assert stray == ["def _dispatch_check_line(check: TicketCheck) -> str:"], (
        "T526: _dispatch_check_line is spelled outside the helper at " + repr(stray)
    )


def test_the_goal_path_admission_rule_has_one_home_and_both_sites_call_it():
    """atelier kernel T555: the goal path-admission rule has one home and both sites call it"""
    helper = getattr(kernel, "_goal_path_refusal", None)
    assert callable(helper), (
        "T555: the kernel exposes no _goal_path_refusal helper: " + repr(helper)
    )
    for label, site in (
        ("contain_step", kernel.contain_step),
        ("build_planner_dispatch", kernel.build_planner_dispatch),
    ):
        site_source = inspect.getsource(site)
        assert "_goal_path_refusal(" in site_source, (
            "T555: " + label + " does not call the helper: " + repr(site_source)
        )
        for primitive in ("_is_contained(", "_crosses_forbidden("):
            assert primitive not in site_source, (
                "T555: " + label + " still spells " + primitive + ": " + repr(site_source)
            )
    helper_source = inspect.getsource(helper)
    for primitive in ("_is_contained(", "_crosses_forbidden("):
        assert primitive in helper_source, (
            "T555: the helper does not spell " + primitive + ": " + repr(helper_source)
        )
