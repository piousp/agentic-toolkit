"""Cases for the dispatch seam of pablo-atelier."""

import importlib

HEAVY = ("test_workflow", "test_operation", "test_escalation", "test_run", "test_state")
PRESERVED = ("test_pr_body", "test_configuration", "test_goal", "test_guards", "test_artifact")


def module_marks(name):
    """Return the names of the marks the module `name` declares for every case it holds."""
    module = importlib.import_module("atelier." + name)
    declared = getattr(module, "pytestmark", [])
    if not isinstance(declared, (list, tuple)):
        declared = [declared]
    return {mark.name for mark in declared}


def test_the_in_process_marker_is_exactly_the_five_heavy_modules():
    """T12 the in-process marker covers the five heavy modules and no preserved one"""
    unmarked = [name for name in HEAVY if "in_process" not in module_marks(name)]
    assert unmarked == [], "heavy modules without the in-process marker: " + ", ".join(unmarked)

    marked = {name: sorted(module_marks(name)) for name in PRESERVED if module_marks(name)}
    assert marked == {}, "preserved modules that declare a marker: " + str(marked)
