"""Cases for the closed kernel of pablo-atelier."""

import hashlib
import json

from atelier.helpers import fixture, script

kernel = script("atelier_kernel")
machine = script("atelier_machine")


def test_rejection_vocabulary_is_closed_and_literal():
    """atelier kernel T1: realigned literal of the domain vocabulary and its 32 codes"""
    # The two families as they are specified apart from the module: the 32 domain
    # codes, the four additions among them, and the 4 protocol codes.
    domain = (
        "ATTEMPT_BUDGET_EXHAUSTED",
        "ATTEMPT_IN_FLIGHT",
        "BASELINE_FAILED",
        "CHECK_DISAGREEMENT",
        "CHECK_FAILED",
        "CHECK_TIMEOUT",
        "CONFIRMATION_DENIED",
        "DECISION_INVALID",
        "DECISION_PENDING",
        "DERIVATION_PENDING",
        "DIFF_INVALID",
        "DIFF_OUTSIDE_PATHS",
        "EMPTY_DIFF",
        "ESCALATION_EXHAUSTED",
        "EVIDENCE_TOO_LARGE",
        "FRAGMENT_REMAINS",
        "GOAL_INVALID",
        "HUMAN_APPROVAL_REQUIRED",
        "INVALID_TRANSITION",
        "MODEL_OUTPUT_INVALID",
        "MODEL_UNAVAILABLE",
        "OBJECTIVE_RECHECK_FAILED",
        "RESTART_LIMIT_REACHED",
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
        "ATTEMPT_IN_FLIGHT",
        "BASELINE_FAILED",
        "CHECK_DISAGREEMENT",
        "CHECK_FAILED",
        "CHECK_TIMEOUT",
        "CONFIRMATION_DENIED",
        "DECISION_INVALID",
        "DECISION_PENDING",
        "DERIVATION_PENDING",
        "DIFF_INVALID",
        "DIFF_OUTSIDE_PATHS",
        "EMPTY_DIFF",
        "ESCALATION_EXHAUSTED",
        "EVIDENCE_TOO_LARGE",
        "FRAGMENT_REMAINS",
        "GOAL_INVALID",
        "HUMAN_APPROVAL_REQUIRED",
        "INVALID_TRANSITION",
        "MODEL_OUTPUT_INVALID",
        "MODEL_UNAVAILABLE",
        "OBJECTIVE_RECHECK_FAILED",
        "RESTART_LIMIT_REACHED",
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
    accepted = kernel.parse_run_request(request([{"round": 1, "id": "H1"}]), plan, goal, (identity,))
    assert isinstance(accepted, kernel.Pass), "T128: the declared findings gave " + repr(accepted)
    assert accepted.value.resolvedFindings == (kernel.FindingIdentity(1, "H1"),), (
        "T128: the declared findings are " + repr(accepted.value.resolvedFindings)
    )
    absent = kernel.parse_run_request(fixture("request-valid.json"), plan, goal, (identity,))
    assert isinstance(absent, kernel.Pass), "T128: the absent declaration gave " + repr(absent)
    assert absent.value.resolvedFindings == (), (
        "T128: the absent declaration is " + repr(absent.value.resolvedFindings)
    )
    refused = (
        ("a repeated identity", [{"round": 1, "id": "H1"}, {"round": 1, "id": "H1"}]),
        ("a round of zero", [{"round": 0, "id": "H1"}]),
        ("a round that is no integer", [{"round": "1", "id": "H1"}]),
        ("an empty id", [{"round": 1, "id": ""}]),
        ("an unknown row key", [{"round": 1, "id": "H1", "severity": "HIGH"}]),
        ("a declaration that is no array", {"round": 1, "id": "H1"}),
        ("a row that is no object", ["H1"]),
        ("a boolean round", [{"round": True, "id": "H1"}]),
        ("an id that is no string", [{"round": 1, "id": 1}]),
        ("a round without an id", [{"round": 1}]),
        ("an id without a round", [{"id": "H1"}]),
    )
    for name, rows in refused:
        result = kernel.parse_run_request(request(rows), plan, goal, (identity,))
        assert isinstance(result, kernel.Failure) and result.code == "TICKET_INVALID", (
            "T128: " + name + " gave " + repr(result)
        )


def test_the_finding_identity_is_spelled_by_one_helper():
    """atelier kernel T133: the finding identity is spelled r<round>:<id> by one helper"""
    helper = getattr(kernel, "finding_identity", None)
    assert callable(helper), "T133: the kernel exposes no finding_identity helper: " + repr(helper)
    assert helper(1, "H1") == "r1:H1", (
        "T133: the identity of round 1 H1 is " + repr(helper(1, "H1"))
    )
    assert helper(12, "M9") == "r12:M9", (
        "T133: the identity of round 12 M9 is " + repr(helper(12, "M9"))
    )
    sealed_rows = ({"round": 2, "id": "M9"},)
    assert machine.finding_identities(sealed_rows) == ("r2:M9",), (
        "T133: the sealed identities are " + repr(machine.finding_identities(sealed_rows))
    )
    declared = (kernel.FindingIdentity(1, "H1"),)
    assert machine.declared_identities(declared) == ("r1:H1",), (
        "T133: the declared identities are " + repr(machine.declared_identities(declared))
    )
    plan = fixture("plan.txt").encode("utf-8")
    goal = fixture("goal-valid.md").encode("utf-8")
    identity = kernel.RepoIdentity(repo="agentic-toolkit", branch="atelier/workflow")
    manifest = json.loads(fixture("request-valid.json"))
    manifest["resolvedFindings"] = [{"round": 1, "id": "H1"}, {"round": 1, "id": "H1"}]
    repeated = kernel.parse_run_request(json.dumps(manifest), plan, goal, (identity,))
    assert (
        isinstance(repeated, kernel.Failure)
        and repeated.code == "TICKET_INVALID"
        and repeated.detail == "resolvedFindings repeats the finding r1:H1"
    ), "T133: the repeated declaration gave " + repr(repeated)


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
    assert goal.check == kernel.TicketCheck(
        argv=("python3", "-m", "pytest", "tests/atelier", "-q"), cwd=".", timeoutMs=300000
    ), "T166: check is " + repr(goal.check)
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
    plan = (
        "# Approved plan\n\nThe plan declares two steps.\n\n```atelier-steps\n"
        + "\n".join(
            str(number)
            + ". Close the step "
            + str(number)
            + " \u2014 where: skills/coding/pablo-atelier/scripts/atelier_kernel.py"
            + " \u2014 covers: R1 \u2014 depends on: none \u2014 seam: S1 goal-projection"
            + " \u2014 tests: T1 \u2192 verify: python3 -V"
            for number in (1, 2)
        )
        + "\n```\n"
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


def plan_with_steps(*lines):
    """Return a plan document that declares the given step lines in its atelier-steps block."""
    return (
        "# Approved plan\n"
        "\n"
        "The steps the plan declares sit in the fenced block below.\n"
        "\n"
        "```atelier-steps\n" + "\n".join(lines) + "\n```\n"
    )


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
    first = derive_steps(text, declared, goal_check)
    second = derive_steps(text, declared, goal_check)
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
        goal_check,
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
