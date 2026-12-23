"""Cases for the dispatch seam of pablo-code-review."""

import importlib
from pathlib import Path

import pytest

from code_review.helpers import argv
from support.cli import run_script
from support.paths import ROOT

DRIVEN = (
    "test_agent_docs",
    "test_calibrate",
    "test_cli_errors",
    "test_collect",
    "test_comments",
    "test_confirms",
    "test_finalize",
    "test_findings",
    "test_parse_code_reviewer",
    "test_parse_qa",
    "test_parse_tests_reviewer",
    "test_postit",
    "test_prepare",
    "test_prepare_pr",
    "test_render_shapes",
    "test_render_validation",
    "test_rounds",
    "test_severity",
    "test_severity_report",
)
PRESERVED = ("test_cli_process", "test_docs_contract", "test_serve")
IDLE = (
    "test_code_review_dispatch",
    "test_docs_planner_agents",
    "test_post",
    "test_postit_validation",
    "test_repo_cache",
    "test_review_model",
    "test_severity_docs",
)
AREA = Path(__file__).resolve().parent


def module_marks(name):
    """Return the names of the marks the module `name` declares for every case it holds."""
    module = importlib.import_module("code_review." + name)
    declared = getattr(module, "pytestmark", [])
    if not isinstance(declared, (list, tuple)):
        declared = [declared]
    return {mark.name for mark in declared}


def driven():
    """Return the modules that drive the CLI in process, the ones the marker covers."""
    return list(DRIVEN)


@pytest.mark.parametrize("name", DRIVEN, ids=DRIVEN)
def test_every_module_that_drives_the_cli_carries_the_in_process_marker(name):
    """T8 a module that drives the CLI in process carries the in-process marker."""
    assert "in_process" in module_marks(name), f"{name} does not carry the in-process marker"


def test_the_preserved_modules_carry_no_in_process_marker():
    """T9 a preserved module declares no in-process marker."""
    marked = {name: sorted(module_marks(name)) for name in PRESERVED if module_marks(name)}
    assert marked == {}, "preserved modules that declare a marker: " + str(marked)


def test_the_area_is_partitioned_into_converted_preserved_and_idle():
    """T10 the area holds exactly the driven, preserved and idle modules, each one once."""
    expected = list(DRIVEN + PRESERVED + IDLE)
    repeated = sorted({name for name in expected if expected.count(name) > 1})
    assert repeated == [], "modules named twice in the partition: " + ", ".join(repeated)

    on_disk = sorted(path.stem for path in AREA.glob("test_*.py"))
    assert on_disk == sorted(expected)


def test_the_runner_finds_the_cli_module_the_area_imported(tmp_path):
    """T11 the runner dispatches the CLI the area imported, inside this process."""
    result = run_script(argv("--help"), cwd=ROOT, tmp=tmp_path, in_process=True)
    assert result.code == 0, str(result)
