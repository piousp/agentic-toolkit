"""Cases for skills/coding/pablo-refactor/scripts/refactor_machine.py."""

from refactor.helpers import (
    CANDIDATES,
    CONVENTIONS,
    DIFF_FILE,
    FIXTURES,
    PLAN,
    SELECTION,
    STATE_FILE,
    candidates_seal,
    cycle_step,
    detect,
    digest,
    document,
    freeze_area,
    freeze_diff,
    halves,
    machine,
    manifest_digest,
    output,
    plan,
    rows,
    sealed,
    seeded,
    select,
    state,
)
from support.trees import git_repo


def test_status_reports_no_machine_in_an_empty_directory(run, tmp_path):
    """refactor_machine status reports no machine in an empty directory"""
    result = machine(run, tmp_path, "status")

    assert result.code == 0, str(result)
    assert output(result) == "state: none", str(result)


def test_status_json_reports_the_state_as_json(run, tmp_path):
    """refactor_machine status --json reports the state as JSON"""
    result = machine(run, tmp_path, "status", "--json")

    assert result.code == 0, str(result)
    assert '"state": "none"' in output(result), str(result)


def test_rejects_a_corrupt_state_file(run, tmp_path):
    """refactor_machine rejects a corrupt state file"""
    (tmp_path / STATE_FILE).write_text("not json\n", encoding="utf-8")

    result = machine(run, tmp_path, "status")

    assert result.code == 2, str(result)
    assert output(result).startswith("refactor-machine: cannot parse the state file "), str(result)


def test_freeze_seals_the_diff_branch(run, tmp_path):
    """refactor_machine freeze seals the diff branch"""
    result = freeze_diff(run, tmp_path)

    assert result.code == 0, str(result)
    found = sealed(tmp_path / STATE_FILE)
    want = digest(DIFF_FILE)
    assert found == want, f"sealed {found}, want {want}\n{result}"


def test_rejects_a_second_machine_in_one_directory(run, tmp_path):
    """refactor_machine rejects a second machine in one directory"""
    freeze_diff(run, tmp_path)

    result = freeze_diff(run, tmp_path, spec="refactor/2026-01-02")

    assert result.code == 1, str(result)
    assert output(result).startswith(
        "refactor-machine: a machine already exists in this directory (state: freeze)"
    ), str(result)


def test_rejects_both_selector_branches_in_one_invocation(run, tmp_path):
    """refactor_machine rejects both selector branches in one invocation"""
    result = machine(
        run,
        tmp_path,
        "freeze",
        "--mode",
        "diff",
        "--diff-spec",
        "refactor/2026-01-01",
        "--diff-file",
        DIFF_FILE,
        "--conventions",
        CONVENTIONS,
        "--granularity",
        "module",
        "--target",
        "src",
    )

    assert result.code == 1, str(result)
    assert output(result).startswith(
        "refactor-machine: the exclusion is violated: pass exactly one selector branch, "
        "diff or area"
    ), str(result)


def test_names_the_conventions_fact_that_is_missing(run, tmp_path):
    """refactor_machine names the conventions fact that is missing"""
    conventions = FIXTURES / "conventions-missing-fact.json"

    result = freeze_diff(run, tmp_path, conventions=conventions)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: conventions is missing the fact: full_suite_command"
    ), str(result)


def test_rejects_an_unreadable_conventions_document(run, tmp_path):
    """refactor_machine rejects an unreadable conventions document"""
    broken = tmp_path / "conventions.json"
    broken.write_text("not json\n", encoding="utf-8")
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()

    result = freeze_diff(run, artifacts, conventions=broken)

    assert result.code == 2, str(result)
    assert output(result).startswith("refactor-machine: invalid JSON in "), str(result)


def test_freeze_seals_the_area_branch(run, tmp_path):
    """refactor_machine freeze seals the area branch"""
    repo = git_repo(
        tmp_path / "repo",
        {
            "src/a.py": "def a():\n    return 1\n",
            "src/nested/b.py": "def b():\n    return 2\n",
        },
    )
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()

    result = freeze_area(run, artifacts, cwd=repo)

    assert result.code == 0, str(result)
    found = sealed(artifacts / STATE_FILE)
    want = manifest_digest(repo)
    assert found == want, f"sealed {found}, want {want}\n{result}"


def test_rejects_an_area_target_that_does_not_exist(run, tmp_path):
    """refactor_machine rejects an area target that does not exist"""
    working = tmp_path / "empty"
    working.mkdir()
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()

    result = freeze_area(run, artifacts, target="nosuchdir", cwd=working)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: selector target does not exist: nosuchdir"
    ), str(result)


def test_rejects_a_function_target_without_a_symbol(run, tmp_path):
    """refactor_machine rejects a function target without a symbol"""
    result = freeze_area(run, tmp_path, granularity="function", target="foo")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: a function selector is <path>:<symbol>, got: foo"
    ), str(result)


def test_detect_seals_the_candidate_block(run, tmp_path):
    """refactor_machine detect seals the candidate block"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, CANDIDATES)

    assert result.code == 0, str(result)
    state_file = tmp_path / STATE_FILE
    found_state = state(state_file)
    assert found_state == "detect", f"state {found_state}\n{result}"
    found = candidates_seal(state_file)
    want = digest(CANDIDATES)
    assert found == want, f"seal {found}, want {want}\n{result}"


def test_detect_reads_the_validated_candidate_block(run, tmp_path):
    """refactor_machine detect reads the validated candidate block"""
    block = tmp_path / "candidates.md"
    block.write_text(
        """## Refactor Candidates: refactor/2026-01-01

### Scope
- Diff: git diff | Base: absent
- Files in scope: 2 | Context files read (1-hop): 0
- Coverage: complete
- Out of language scope: (none)

### Findings

#### [RF-1] A2 weak encapsulation: P1
- Evidence: `src/a.py:12` returns the list the object holds (1 occurrence)
- Anchored in scope: `src/a.py:12` (line in a changed hunk)
- Gate: passes; closest row N4 doesn't apply because the evidence line is inside the diff
- Refactor direction: hand the caller a copy of the internal list

#### [RF-2] A1 missing or misplaced abstractions: P3
- Evidence: `src/b.py:40` repeats the walk of `src/c.py:18` (2 occurrences)
- Anchored in scope: `src/b.py:40` (line in a changed hunk)
- Gate: passes; closest row N2 doesn't apply because both walks accept the same paths
- Refactor direction: reuse the existing walk helper

### Summary: 2 candidates (1 P1, 0 P2, 1 P3), 0 unresolved, 0 filtered out
""",
        encoding="utf-8",
    )
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, block)

    assert result.code == 0, str(result)
    recorded = document(tmp_path / STATE_FILE)["candidates"]
    assert recorded == [
        {
            "id": "RF-1",
            "category": "A2 weak encapsulation",
            "priority": "P1",
            "evidence": "`src/a.py:12` returns the list the object holds (1 occurrence)",
        },
        {
            "id": "RF-2",
            "category": "A1 missing or misplaced abstractions",
            "priority": "P3",
            "evidence": "`src/b.py:40` repeats the walk of `src/c.py:18` (2 occurrences)",
        },
    ], f"candidates {recorded}\n{result}"


def test_names_the_candidate_row_and_the_field_it_lacks(run, tmp_path):
    """refactor_machine names the candidate row and the field it lacks"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-bad-row.md")

    assert result.code == 1, str(result)
    assert output(result) == "refactor-machine: candidates[1] is missing priority", str(result)


def test_rejects_a_repeated_candidate_id(run, tmp_path):
    """refactor_machine rejects a repeated candidate id"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-duplicate-id.md")

    assert result.code == 1, str(result)
    assert output(result) == "refactor-machine: candidate id RF-1 appears twice", str(result)


def test_rejects_detect_without_a_machine_to_move_on(run, tmp_path):
    """refactor_machine rejects detect without a machine to move on"""
    result = detect(run, tmp_path, CANDIDATES)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: illegal transition: detect runs only from freeze, the machine is in none"
    ), str(result)


def test_detect_accepts_an_empty_candidate_block(run, tmp_path):
    """refactor_machine detect accepts an empty candidate block"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-empty.md")

    assert result.code == 0, str(result)
    found = state(tmp_path / STATE_FILE)
    assert found == "detect", f"state {found}\n{result}"


def test_rejects_a_candidate_id_outside_rf_n(run, tmp_path):
    """refactor_machine rejects a candidate id outside RF-<n>"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-bad-id.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: candidates[0] carries id CAND-1, which is not RF-<n>"
    ), str(result)


def test_rejects_a_candidate_priority_outside_p1_p2_and_p3(run, tmp_path):
    """refactor_machine rejects a candidate priority outside P1, P2 and P3"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-bad-priority.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: candidates[1] carries priority P4, which is not P1, P2 or P3"
    ), str(result)


def test_rejects_an_empty_candidate_category(run, tmp_path):
    """refactor_machine rejects an empty candidate category"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-empty-category.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: candidates[1] carries an empty category"
    ), str(result)


def test_rejects_empty_candidate_evidence(run, tmp_path):
    """refactor_machine rejects empty candidate evidence"""
    freeze_diff(run, tmp_path)

    result = detect(run, tmp_path, FIXTURES / "candidates-empty-evidence.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: candidates[1] carries an empty evidence"
    ), str(result)


def test_select_records_the_partition_it_was_handed(run, tmp_path):
    """refactor_machine select records the partition it was handed"""
    seeded(run, tmp_path)

    result = select(run, tmp_path, SELECTION)

    assert result.code == 0, str(result)
    assert output(result) == (
        "refactor-machine: select ok; state: select; selected: 2; not selected: 1"
    ), str(result)
    state_file = tmp_path / STATE_FILE
    found_state = state(state_file)
    assert found_state == "select", f"state {found_state}\n{result}"
    recorded = halves(state_file)
    want = halves(SELECTION)
    assert recorded == want, f"recorded {recorded}, want {want}\n{result}"


def test_rejects_a_partition_that_leaves_a_candidate_out(run, tmp_path):
    """refactor_machine rejects a partition that leaves a candidate out"""
    seeded(run, tmp_path)

    result = select(run, tmp_path, FIXTURES / "selection-incomplete.json")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: the partition is incomplete: RF-2 is in neither half"
    ), str(result)
    found = state(tmp_path / STATE_FILE)
    assert found == "detect", f"state {found}\n{result}"


def test_rejects_a_selection_that_names_an_unsealed_id(run, tmp_path):
    """refactor_machine rejects a selection that names an unsealed id"""
    seeded(run, tmp_path)

    result = select(run, tmp_path, FIXTURES / "selection-unknown-id.json")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: the selection names RF-9, which is not in the sealed block"
    ), str(result)


def test_rejects_a_candidate_that_sits_in_both_halves(run, tmp_path):
    """refactor_machine rejects a candidate that sits in both halves"""
    seeded(run, tmp_path)

    result = select(run, tmp_path, FIXTURES / "selection-both-halves.json")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: RF-2 appears in both halves of the partition"
    ), str(result)


def test_rejects_select_on_a_frozen_machine(run, tmp_path):
    """refactor_machine rejects select on a frozen machine"""
    freeze_diff(run, tmp_path)

    result = select(run, tmp_path, SELECTION)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: illegal transition: select runs only from detect or select, "
        "the machine is in freeze"
    ), str(result)


def test_replaces_a_recorded_partition_without_a_new_cycle(run, tmp_path):
    """refactor_machine replaces a recorded partition without a new cycle"""
    revised = FIXTURES / "selection-revised.json"
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = select(run, tmp_path, revised)

    assert result.code == 0, str(result)
    assert output(result) == (
        "refactor-machine: select ok; state: select; selected: 1; not selected: 2"
    ), str(result)
    state_file = tmp_path / STATE_FILE
    found_state = state(state_file)
    assert found_state == "select", f"state {found_state}\n{result}"
    recorded = halves(state_file)
    want = halves(revised)
    assert recorded == want, f"recorded {recorded}, want {want}\n{result}"


def test_accepts_a_partition_that_selects_nothing(run, tmp_path):
    """refactor_machine accepts a partition that selects nothing"""
    none_selected = FIXTURES / "selection-none.json"
    seeded(run, tmp_path)

    result = select(run, tmp_path, none_selected)

    assert result.code == 0, str(result)
    assert output(result) == (
        "refactor-machine: select ok; state: select; selected: 0; not selected: 3"
    ), str(result)
    state_file = tmp_path / STATE_FILE
    found_state = state(state_file)
    assert found_state == "select", f"state {found_state}\n{result}"
    recorded = halves(state_file)
    want = halves(none_selected)
    assert recorded == want, f"recorded {recorded}, want {want}\n{result}"


def test_plan_records_the_dispositions_of_the_selection(run, tmp_path):
    """refactor_machine plan records the dispositions of the selection"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, PLAN)

    assert result.code == 0, str(result)
    assert output(result) == (
        "refactor-machine: plan ok; state: plan; dispositions: 2; coverage: exact"
    ), str(result)
    state_file = tmp_path / STATE_FILE
    found_state = state(state_file)
    assert found_state == "plan", f"state {found_state}\n{result}"
    recorded = rows(state_file)
    assert recorded == [
        {
            "id": "RF-1",
            "category": "A2 weak encapsulation",
            "priority": "P1",
            "disposition": "dispatched",
        },
        {
            "id": "RF-2",
            "category": "A1 missing or misplaced abstractions",
            "priority": "P2",
            "disposition": "deferred",
        },
    ], f"rows {recorded}\n{result}"


def test_plan_derives_the_dispositions_from_the_plan_table(run, tmp_path):
    """refactor_machine plan derives the dispositions from the plan table"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, PLAN)

    assert result.code == 0, str(result)
    recorded = rows(tmp_path / STATE_FILE)
    assert recorded == [
        {
            "id": "RF-1",
            "category": "A2 weak encapsulation",
            "priority": "P1",
            "disposition": "dispatched",
        },
        {
            "id": "RF-2",
            "category": "A1 missing or misplaced abstractions",
            "priority": "P2",
            "disposition": "deferred",
        },
    ], f"rows {recorded}\n{result}"


def test_rejects_plan_before_a_selection_is_recorded(run, tmp_path):
    """refactor_machine rejects plan before a selection is recorded"""
    seeded(run, tmp_path)

    result = plan(run, tmp_path, PLAN)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: illegal transition: plan runs only from select, "
        "the machine is in detect; a registered selection is required before plan"
    ), str(result)
    found = state(tmp_path / STATE_FILE)
    assert found == "detect", f"state {found}\n{result}"


def test_rejects_a_selected_candidate_without_a_disposition_row(run, tmp_path):
    """refactor_machine rejects a selected candidate without a disposition row"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-missing-row.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: coverage mismatch: RF-2 has no disposition row"
    ), str(result)
    found = state(tmp_path / STATE_FILE)
    assert found == "select", f"state {found}\n{result}"


def test_rejects_a_row_for_a_candidate_the_selection_left_out(run, tmp_path):
    """refactor_machine rejects a row for a candidate the selection left out"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-unselected-row.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: coverage mismatch: RF-3 is not a selected candidate"
    ), str(result)


def test_rejects_a_disposition_row_that_contradicts_the_sealed_priority(run, tmp_path):
    """refactor_machine rejects a disposition row that contradicts the sealed priority"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-bad-priority.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: coverage mismatch: RF-1 carries priority P2, the sealed block says P1"
    ), str(result)


def test_rejects_a_disposition_row_that_contradicts_the_sealed_category(run, tmp_path):
    """refactor_machine rejects a disposition row that contradicts the sealed category"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-bad-category.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: coverage mismatch: RF-1 carries category A3 poor data types, "
        "the sealed block says A2 weak encapsulation"
    ), str(result)


def test_rejects_a_disposition_outside_dispatched_and_deferred(run, tmp_path):
    """refactor_machine rejects a disposition outside dispatched and deferred"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-bad-disposition.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: disposition for RF-1 is neither dispatched nor deferred"
    ), str(result)


def test_rejects_a_transition_after_plan(run, tmp_path):
    """refactor_machine rejects a transition after plan"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)
    plan(run, tmp_path, PLAN)

    result = plan(run, tmp_path, PLAN)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: illegal transition: plan runs only from select, the machine is in plan"
    ), str(result)
    found = state(tmp_path / STATE_FILE)
    assert found == "plan", f"state {found}\n{result}"


def test_runs_a_whole_cycle_on_one_area(run, tmp_path):
    """refactor_machine runs a whole cycle on one area"""
    repo = git_repo(tmp_path / "repo", {"src/a.py": "def a():\n    return 1\n"})
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()

    steps = [
        cycle_step(
            run,
            artifacts,
            repo,
            "freeze",
            "--mode",
            "area",
            "--granularity",
            "module",
            "--target",
            "src",
            "--conventions",
            CONVENTIONS,
        ),
        cycle_step(run, artifacts, repo, "detect", "--candidates", CANDIDATES),
        cycle_step(run, artifacts, repo, "select", "--selection", SELECTION),
        cycle_step(run, artifacts, repo, "plan", "--plan", PLAN),
    ]

    codes = [step.code for step in steps]
    assert codes == [0, 0, 0, 0], "\n".join(str(step) for step in steps)
    state_file = artifacts / STATE_FILE
    found_state = state(state_file)
    assert found_state == "plan", f"state {found_state}\n{steps[-1]}"
    recorded = rows(state_file)
    assert len(recorded) == 2, f"rows {recorded}\n{steps[-1]}"


def test_closes_a_cycle_that_found_nothing(run, tmp_path):
    """refactor_machine closes a cycle that found nothing"""
    seeded(run, tmp_path, FIXTURES / "candidates-empty.md")

    selected = select(run, tmp_path, FIXTURES / "selection-empty.json")
    planned = plan(run, tmp_path, FIXTURES / "plan-empty.md")

    assert selected.code == 0, str(selected)
    assert output(selected) == (
        "refactor-machine: select ok; state: select; selected: 0; not selected: 0"
    ), str(selected)
    assert planned.code == 0, str(planned)
    assert output(planned) == (
        "refactor-machine: plan ok; state: plan; dispositions: 0; coverage: exact"
    ), str(planned)
    found = state(tmp_path / STATE_FILE)
    assert found == "plan", f"state {found}\n{planned}"


def test_leaves_the_state_untouched_when_detect_is_refused(run, tmp_path):
    """refactor_machine leaves the state untouched when detect is refused"""
    seeded(run, tmp_path)
    state_file = tmp_path / STATE_FILE
    before = digest(state_file)

    result = detect(run, tmp_path, CANDIDATES)

    after = digest(state_file)
    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: illegal transition: detect runs only from freeze, "
        "the machine is in detect"
    ), str(result)
    assert before == after, f"before {before}, after {after}\n{result}"
    found = state(state_file)
    assert found == "detect", f"state {found}\n{result}"


def test_rejects_a_selection_it_cannot_read(run, tmp_path):
    """refactor_machine rejects a selection it cannot read"""
    seeded(run, tmp_path)
    missing = tmp_path / "nosuch-selection.json"

    result = select(run, tmp_path, missing)

    assert result.code == 2, str(result)
    assert output(result) == f"refactor-machine: cannot read {missing}", str(result)


def test_rejects_a_plan_with_no_disposition_table(run, tmp_path):
    """refactor_machine rejects a plan with no disposition table"""
    seeded(run, tmp_path)
    select(run, tmp_path, SELECTION)

    result = plan(run, tmp_path, FIXTURES / "plan-no-table.md")

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: coverage mismatch: RF-1 has no disposition row"
    ), str(result)


def test_rejects_a_diff_branch_without_its_flags(run, tmp_path):
    """refactor_machine rejects a diff branch without its flags"""
    result = machine(run, tmp_path, "freeze", "--mode", "diff", "--conventions", CONVENTIONS)

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: the diff branch is --diff-spec <spec> --diff-file <path>"
    ), str(result)


def test_rejects_an_area_branch_without_its_target(run, tmp_path):
    """refactor_machine rejects an area branch without its target"""
    result = machine(
        run,
        tmp_path,
        "freeze",
        "--mode",
        "area",
        "--granularity",
        "module",
        "--conventions",
        CONVENTIONS,
    )

    assert result.code == 1, str(result)
    assert output(result) == (
        "refactor-machine: the area branch is --granularity <granularity> --target <target>"
    ), str(result)
