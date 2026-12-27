"""Cases for the parallel dispatch contract the pablo-atelier skill publishes."""

from support.agent_docs import para, section
from support.paths import ROOT

README = ROOT / "skills" / "coding" / "pablo-atelier" / "README.md"
REFACTOR_PLANNER = ROOT / "agents" / "coding" / "refactor-planner" / "AGENT.md"
REFACTOR_SKILL = ROOT / "skills" / "coding" / "pablo-refactor" / "SKILL.md"
REFACTOR_README = ROOT / "skills" / "coding" / "pablo-refactor" / "README.md"
ROADMAP = ROOT / "docs" / "roadmap" / "parallelism.md"


def flat(text):
    """Return the text with its whitespace collapsed to one line."""
    return " ".join(text.split())


def test_the_atelier_readme_publishes_the_declared_path_list_the_agent_slot_and_the_fragment_slot():
    """T6 the atelier README publishes the declared path list, the agent slot and the fragment slot: the schema-4 paragraph carries them."""
    paragraph = flat(para(README.read_text(encoding="utf-8"), "The run manifest is exactly"))
    missing = [
        needle
        for needle in ("declared path", "`agent`", "`fragment`", "code-implementer")
        if needle not in paragraph
    ]
    assert not missing, "T6: the schema-4 paragraph does not carry " + repr(missing)


def test_the_atelier_readme_publishes_the_manifest_equality():
    """T11 the atelier README publishes the manifest equality: the schema-4 paragraph carries the refusal of a manifest that differs from the plan line."""
    paragraph = flat(para(README.read_text(encoding="utf-8"), "The run manifest is exactly"))
    sentence = (
        "refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ from the declared "
        "paths of the step's plan line"
    )
    missing = [
        needle
        for needle in ("`allowedPaths`", "differ", "`TICKET_INVALID`", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T11: the schema-4 paragraph does not carry " + repr(missing)


def test_the_atelier_readme_publishes_the_agent_row_and_the_worker_block():
    """T16 the atelier README publishes the agent row and the worker block: the dispatch paragraph carries the implementer block, the worker block and its missing mode row."""
    paragraph = flat(
        para(README.read_text(encoding="utf-8"), "A step opens only once every step its")
    )
    sentence = (
        "the block prints `agent: code-implementer` beside `mode: tdd` and `seam confirmed:`, and a "
        "worker step prints `agent: worker`, the report path, the four report headings and "
        "`- Reached: DONE` and carries no `mode:` row"
    )
    missing = [
        needle
        for needle in (
            "agent: code-implementer",
            "agent: worker",
            "Reached: DONE",
            "no `mode:` ",
            sentence,
        )
        if needle not in paragraph
    ]
    assert not missing, "T16: the dispatch paragraph does not carry " + repr(missing)


def test_the_atelier_readme_publishes_the_repair_bound_and_its_overlap_refusal():
    """T24 the atelier README publishes the repair bound and its overlap refusal: the repair paragraph carries the union bound and the STEP_OVERLAP refusal."""
    paragraph = flat(para(README.read_text(encoding="utf-8"), "A gate with a `BLOCK`"))
    sentence = (
        "Every repair step is bounded by the goal area and the union of the sealed plan and the "
        "refactor alone, and two repair steps of one manifest whose paths overlap are refused "
        "with `STEP_OVERLAP`"
    )
    missing = [
        needle
        for needle in ("the union of the sealed plan and the refactor", "`STEP_OVERLAP`", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T24: the repair paragraph does not carry " + repr(missing)


def test_the_atelier_readme_publishes_the_refactor_batch_and_its_overlap_refusal():
    """T27 the atelier README publishes the refactor batch and its overlap refusal: the refactor paragraph carries one batch and the STEP_OVERLAP refusal."""
    paragraph = flat(
        para(README.read_text(encoding="utf-8"), "Between the last commit and the review")
    )
    sentence = (
        "the steps of a refactor plan are sealed as one batch and overlapping steps are refused with "
        "`STEP_OVERLAP`"
    )
    missing = [
        needle
        for needle in ("refactor plan", "`STEP_OVERLAP`", "one batch", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T27: the refactor paragraph does not carry " + repr(missing)


def test_refactor_planner_groups_the_selected_candidates_by_area_into_few_large_steps_with_disjoint_paths():
    """T36 refactor-planner groups the selected candidates by area into few large steps with disjoint paths: the sequence rules carry the grouping rule and the disjoint paths rule."""
    rules = flat(
        section(REFACTOR_PLANNER.read_text(encoding="utf-8"), "## Phase 3 - Sequence")
    )
    sentence = "are grouped by area into few large steps with disjoint paths"
    missing = [
        needle
        for needle in ("grouped by area", "few large steps", "disjoint paths", sentence)
        if needle not in rules
    ]
    assert not missing, "T36: the sequence rules do not carry " + repr(missing)


def test_pablo_refactor_publishes_the_grouping_in_its_skill_and_its_readme():
    """T37 pablo-refactor publishes the same grouping in its skill and its README: both carry group, area and disjoint."""
    skill = flat(section(REFACTOR_SKILL.read_text(encoding="utf-8"), "## plan"))
    readme = flat(section(REFACTOR_README.read_text(encoding="utf-8"), "## What it produces"))
    sentence = "group the selected candidates by area into few large steps with disjoint paths"
    missing = [
        f"{name}: {needle}"
        for name, text in (("SKILL.md", skill), ("README.md", readme))
        for needle in ("group", "area", "disjoint", sentence)
        if needle not in text
    ]
    assert not missing, "T37: the plan rules do not carry " + repr(missing)


def test_the_parallelism_roadmap_records_the_parallel_dispatch_the_fragment_join_and_the_deferred_measurement():
    """T38 the roadmap records the parallel dispatch, the fragment join and the deferred measurement: the roadmap carries the three records."""
    text = flat(ROADMAP.read_text(encoding="utf-8"))
    sentences = (
        "`atelier-master` opens every ready disjoint step of one attempt and dispatches all of "
        "them in one turn, one executor per step",
        "a final `agent: worker` step joins the fragments and deletes them",
        "`FRAGMENT_REMAINS`",
        "the real atelier run that would observe the parallel batch and the merged fragment is "
        "deferred to a later piece of work",
    )
    missing = [needle for needle in sentences if needle not in text]
    assert not missing, "T38: the roadmap does not carry " + repr(missing)


REFUSALS = ROOT / "skills" / "coding" / "pablo-atelier" / "references" / "refusals.md"
SEQUENCE = ROOT / "skills" / "coding" / "pablo-atelier" / "references" / "sequence.md"


def test_the_atelier_documents_publish_the_fragment_residue_refusal():
    """T340 the atelier README, its refusal table and the sequence publish the fragment residue refusal: each names the code and the surviving fragment rule."""
    sentence = (
        "verify refuses with `FRAGMENT_REMAINS` while a declared documentation fragment survives "
        "in the committed head tree"
    )
    readme = flat(para(README.read_text(encoding="utf-8"), "`verify` repeats the containment"))
    refusals = flat(REFUSALS.read_text(encoding="utf-8"))
    sequence = flat(para(SEQUENCE.read_text(encoding="utf-8"), "`M verify` repeats the containment"))
    missing = [
        f"{name}: {needle}"
        for name, text, needles in (
            ("README.md", readme, ("`FRAGMENT_REMAINS`", "fragment", "survives", sentence)),
            ("references/refusals.md", refusals, ("`FRAGMENT_REMAINS`", "surviving")),
            ("references/sequence.md", sequence, ("`FRAGMENT_REMAINS`", "survives")),
        )
        for needle in needles
        if needle not in text
    ]
    assert not missing, "T340: the atelier documents do not carry " + repr(missing)


PLANNER_DISPATCH = "plan-dispatch --goal FILE --run-dir DIR"


def test_the_atelier_documents_publish_the_planner_dispatch_task_lines():
    """T345 the sequence and the README publish the planner dispatch task lines: both carry the declared path rule, the disjoint ready steps rule and the fragment join rule."""
    sentence = (
        "the declared paths of every step, for disjoint ready steps dispatched in one turn and for "
        "a final `agent: worker` step that joins and deletes the declared fragments"
    )
    readme = flat(para(README.read_text(encoding="utf-8"), PLANNER_DISPATCH))
    sequence = flat(para(SEQUENCE.read_text(encoding="utf-8"), PLANNER_DISPATCH))
    missing = [
        f"{name}: {needle}"
        for name, text, needles in (
            ("README.md", readme, ("declared path", "disjoint", "fragment", sentence)),
            (
                "references/sequence.md",
                sequence,
                ("declared path", "disjoint", "agent: worker", sentence),
            ),
        )
        for needle in needles
        if needle not in text
    ]
    assert not missing, "T345: the planner dispatch paragraphs do not carry " + repr(missing)


ATELIER_MASTER = ROOT / "agents" / "general" / "atelier-master" / "AGENT.md"
WORKER = ROOT / "agents" / "general" / "worker" / "AGENT.md"
SKILL = ROOT / "skills" / "coding" / "pablo-atelier" / "SKILL.md"


def test_atelier_master_dispatches_every_ready_disjoint_step_of_one_attempt_in_one_turn():
    """T346 atelier-master dispatches every ready disjoint step of one attempt in one turn, one executor per step, across the plan, the repair cycle and the refactor stage: the dispatch item carries the one-turn rule for the three stages."""
    paragraph = flat(para(ATELIER_MASTER.read_text(encoding="utf-8"), "**Implementation.**"))
    sentence = (
        "Every ready disjoint step of one attempt is dispatched in one turn with one executor per "
        "step, in the plan, the repair cycle and the refactor stage"
    )
    missing = [
        needle
        for needle in ("in one turn", "one executor per step", "repair", "refactor", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T346: the atelier-master dispatch item does not carry " + repr(missing)


def test_atelier_master_copies_each_steps_declared_paths_verbatim_into_the_manifest():
    """T347 atelier-master copies each step's declared paths verbatim into the manifest: the manifest item carries the verbatim copy of the paths the plan line declares and the refusal of a manifest that differs."""
    paragraph = flat(para(ATELIER_MASTER.read_text(encoding="utf-8"), "**Manifest and init.**"))
    sentence = (
        "Each step's `allowedPaths` are copied verbatim from the paths its plan line declares, and "
        "`init` refuses with `TICKET_INVALID` a manifest whose `allowedPaths` differ"
    )
    missing = [
        needle
        for needle in ("verbatim", "`allowedPaths`", "`TICKET_INVALID`", "differ", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T347: the atelier-master manifest item does not carry " + repr(missing)


def test_the_worker_contract_admits_the_sealed_report_template_as_a_caller_template():
    """T348 the worker contract admits the sealed report template as a caller template: the output format paragraph names the four report headings and the reached line the atelier dispatch carries."""
    paragraph = flat(
        para(
            WORKER.read_text(encoding="utf-8"),
            "Use the Execution Summary whenever no lens output contract",
        )
    )
    sentence = (
        "The sealed report template the atelier dispatch carries is a caller template: the four "
        "headings `State and evidence`, `Changed files`, `Flags and open questions` and `Not "
        "verified`, and the line `- Reached: DONE`"
    )
    missing = [
        needle
        for needle in (
            "State and evidence",
            "Flags and open questions",
            "Not verified",
            "- Reached: DONE",
            sentence,
        )
        if needle not in paragraph
    ]
    assert not missing, "T348: the worker output paragraph does not carry " + repr(missing)


def test_the_sequence_dispatches_the_repair_and_the_refactor_steps_in_one_turn():
    """T349 the sequence dispatches the repair and the refactor steps in one turn: the repair dispatch item and the refactor paragraph carry the one-turn batch with one executor per step."""
    text = SEQUENCE.read_text(encoding="utf-8")
    repair = flat(para(text, "Dispatch `code-implementer` once per sealed step"))
    refactor = flat(para(text, "The steps of a refactor plan are dispatched"))
    missing = [
        f"{name}: {needle}"
        for name, body in (("repair", repair), ("refactor", refactor))
        for needle in ("in one turn", "one executor per step")
        if needle not in body
    ]
    assert not missing, "T349: the sequence does not dispatch the steps in one turn: " + repr(missing)


def test_the_skill_repair_paragraph_bounds_a_repair_step_by_the_goal_area_and_the_union():
    """T350 the skill's repair paragraph bounds a repair step by the goal area and the union of the sealed plan and the refactor: the repair paragraph carries the union bound and the overlap refusal and drops the widening of the approved step."""
    paragraph = flat(
        para(
            SKILL.read_text(encoding="utf-8"),
            "A blocking item or a verdict other than `PASS` blocks",
        )
    )
    sentence = (
        "every repair step is bounded by the goal area and the union of the sealed plan and the "
        "refactor alone, whatever number it carries, and two repair steps whose paths overlap are "
        "refused with `STEP_OVERLAP`"
    )
    missing = [
        needle
        for needle in ("the union of the sealed plan and the refactor", "`STEP_OVERLAP`", sentence)
        if needle not in paragraph
    ]
    assert not missing, "T350: the skill repair paragraph does not carry " + repr(missing)
    assert "widens the approved step" not in paragraph, (
        "T350: the skill repair paragraph still widens the approved step"
    )


CODE_PLANNER = ROOT / "agents" / "coding" / "code-planner" / "AGENT.md"
CODE_PLANNER_README = ROOT / "agents" / "coding" / "code-planner" / "README.md"


def test_code_planner_declares_in_where_every_path_a_step_touches():
    """T351 code-planner declares in where every path a step touches: the grammar line and the where rule carry the declared path list whose paths are the step's allowedPaths."""
    text = CODE_PLANNER.read_text(encoding="utf-8")
    grammar = flat(para(text, "N. <action>"))
    rules = flat(para(text, "- `action` names the behavior in"))
    sentence = (
        "`where:` declares every path the step touches as a comma-separated `path:line` list, and "
        "that declared path list is the step's `allowedPaths`, which `init` refuses with "
        "`TICKET_INVALID` when a manifest entry differs"
    )
    missing = [
        f"{name}: {needle}"
        for name, body, needles in (
            ("grammar line", grammar, ("where: <path[:line]>[, <path[:line]>…]",)),
            (
                "where rule",
                rules,
                ("declared path", "`allowedPaths`", "`TICKET_INVALID`", sentence),
            ),
        )
        for needle in needles
        if needle not in body
    ]
    assert not missing, (
        "T351: code-planner does not declare in where every path a step touches: " + repr(missing)
    )


def test_code_planner_keeps_independent_dag_branches_disjoint():
    """T352 code-planner keeps independent DAG branches disjoint: the depends-on rule carries the disjoint independent steps and the shared path that forces a depends-on."""
    rules = flat(para(CODE_PLANNER.read_text(encoding="utf-8"), "- `depends on:` names the earlier steps"))
    sentence = (
        "Independent steps of the DAG declare disjoint paths, so the coordinator opens them in one "
        "attempt and dispatches them in one turn, one executor per step; a step that shares a path "
        "with another waits for it in `depends on:`, because the batch takes disjoint steps only"
    )
    missing = [
        needle
        for needle in ("disjoint", "one attempt", "one executor per step", "shares a path", sentence)
        if needle not in rules
    ]
    assert not missing, "T352: the depends-on rule does not keep independent branches disjoint: " + repr(
        missing
    )


def test_code_planner_writes_step_documentation_to_declared_fragments_closed_by_a_worker_join_step():
    """T353 code-planner writes step documentation to declared fragments closed by an agent worker join step: the slot rule carries fragment:, agent: worker and the join step that declares the fragments' paths and deletes them."""
    rules = flat(para(CODE_PLANNER.read_text(encoding="utf-8"), "- `seam:` names the test seam"))
    sentence = (
        "Step documentation goes to a declared `fragment:` instead of a shared document, and the "
        "plan closes with an `agent: worker` step that declares the fragments' paths in its own "
        "`where:`, joins them into the repository's documents and deletes them"
    )
    missing = [
        needle
        for needle in (
            "fragment:",
            "agent: worker",
            "declares the fragments' paths",
            sentence,
        )
        if needle not in rules
    ]
    assert not missing, (
        "T353: code-planner does not write step documentation to declared fragments closed by a "
        "worker join step: " + repr(missing)
    )


def test_code_planner_groups_a_repair_plans_findings_by_area_into_few_large_steps():
    """T354 code-planner groups a repair plan's findings by area into few large steps: the specify rules carry the grouping rule and the repair bound by the union of the sealed plan and the refactor."""
    rules = flat(section(CODE_PLANNER.read_text(encoding="utf-8"), "## Phase 3 - Specify"))
    sentence = (
        "A repair plan's findings are grouped by area into few large steps: one step carries every "
        "finding whose fix sits in the same area, and every repair step is bounded by the goal area "
        "and the union of the sealed plan and the refactor alone, whatever number it carries"
    )
    missing = [
        needle
        for needle in (
            "grouped by area",
            "few large steps",
            "the union of the sealed plan and the refactor",
            sentence,
        )
        if needle not in rules
    ]
    assert not missing, "T354: a repair plan does not group its findings by area: " + repr(missing)


def test_the_code_planner_readme_publishes_the_declared_paths_the_fragments_and_the_grouping():
    """T355 the code-planner README publishes the declared paths, the fragments and the grouping: the atelier-steps block names the declared path list and the body carries fragment:, agent: worker and the grouping rule."""
    text = CODE_PLANNER_README.read_text(encoding="utf-8")
    block = flat(para(text, "```atelier-steps"))
    body = flat(para(text, "That block is the declaration a run reads"))
    whole = flat(text)
    sentence = (
        "Step documentation goes to a declared `fragment:` instead of a shared document, and the "
        "plan closes with an `agent: worker` step that declares the fragments' paths, joins them "
        "and deletes them"
    )
    missing = [
        f"{name}: {needle}"
        for name, chunk, needles in (
            ("atelier-steps block", block, ("where: <path[:line]>[, <path[:line]>…]",)),
            ("body", body, ("declared path", "fragment:", "agent: worker", sentence)),
            (
                "README",
                whole,
                (
                    "grouped by area",
                    "few large steps",
                    "the union of the sealed plan and the refactor",
                ),
            ),
        )
        for needle in needles
        if needle not in chunk
    ]
    assert not missing, "T355: the code-planner README does not publish them: " + repr(missing)
