"""Cases for the dead-symbol guard of the pablo-atelier atelier scripts."""

import ast
from pathlib import Path

from support.paths import ROOT

SCRIPTS = ROOT / "skills" / "coding" / "pablo-atelier" / "scripts"
SOURCES = ("skills", "tests", "scripts", "agents")
SELF = Path(__file__).resolve()


def top_level_names(source):
    """Return the name and the line of every name the module defines at its top level."""
    definitions = []
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definitions.append((node.name, node.lineno))
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    definitions.append((target.id, node.lineno))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            definitions.append((node.target.id, node.lineno))
    return tuple(definitions)


def referenced_names(sources):
    """Return every name the sources carry as a name, an attribute, an import or an exact literal."""
    referenced = set()
    for source in sources:
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                referenced.add(node.id)
            elif isinstance(node, ast.Attribute):
                referenced.add(node.attr)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    referenced.add(alias.name)
                    referenced.add(alias.name.split(".")[0])
                    if alias.asname:
                        referenced.add(alias.asname)
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    referenced.add(alias.name)
                    if alias.asname:
                        referenced.add(alias.asname)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                referenced.add(node.value)
    return referenced


def unreferenced_findings(modules, references):
    """Return one finding per top-level name of the modules the references never name."""
    findings = []
    for module, source in modules.items():
        for symbol, line in top_level_names(source):
            if symbol not in references:
                findings.append(
                    module + ":" + str(line) + ": " + symbol + " is defined and never referenced"
                )
    return tuple(findings)


def duplicate_findings(modules):
    """Return one finding per name a module defines at its top level more than once."""
    findings = []
    for module, source in modules.items():
        lines = {}
        for symbol, line in top_level_names(source):
            lines.setdefault(symbol, []).append(line)
        for symbol, found in lines.items():
            if len(found) > 1:
                findings.append(
                    module
                    + ": "
                    + symbol
                    + " is defined twice at lines "
                    + " and ".join(str(line) for line in found)
                )
    return tuple(findings)


def dead_symbol_findings(modules, reference_sources):
    """Return every dead symbol the modules carry, against the sources the scan reads."""
    references = referenced_names(reference_sources)
    return unreferenced_findings(modules, references) + duplicate_findings(modules)


def atelier_modules():
    """Return the five atelier scripts by module name and source text."""
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(SCRIPTS.glob("atelier_*.py"))
    }


def corpus_sources():
    """Return the text of every python source the reference scan reads.

    The guard's own text names the symbols it forbids, so it is not evidence of their use.
    """
    sources = []
    for directory in SOURCES:
        for path in sorted((ROOT / directory).rglob("*.py")):
            if path.resolve() == SELF:
                continue
            sources.append(path.read_text(encoding="utf-8"))
    return sources


def restored_scripts():
    """Return copies of the five scripts carrying the four cleaned dead symbols again."""
    copies = atelier_modules()
    copies["atelier_decision.py"] = copies["atelier_decision.py"].replace(
        "VOTE_LABELS: Tuple",
        "VOTES: Tuple[str, ...] = (\"allow\", \"deny\", \"tie\")\n\nVOTE_LABELS: Tuple",
        1,
    )
    machine = copies["atelier_machine.py"]
    machine = machine.replace(
        "GLOB_MARKERS: Tuple",
        "PATH_PATTERN = re.compile(r\"[*?\\[\\]]\")\n\n"
        "INSTALL_FORBIDDEN: Tuple[str, ...] = "
        "(\"uninstall\", \"remove\", \"rm\", \"un\", \"update\", \"install-script\")\n\n"
        "GLOB_MARKERS: Tuple",
        1,
    )
    machine = machine.replace(
        "def guard_delete(",
        "def implementation_evidence(document, git, runner):\n"
        "    \"\"\"Return the measured evidence of the open attempt.\"\"\"\n"
        "    return None\n\n\n"
        "def guard_delete(",
        1,
    )
    copies["atelier_machine.py"] = machine
    return copies


def test_no_top_level_name_of_the_atelier_scripts_is_unreferenced():
    """T1 no top level name of the atelier scripts is unreferenced: the five scripts against the python sources of the repository yield no finding."""
    modules = atelier_modules()
    assert sorted(modules) == [
        "atelier_decision.py",
        "atelier_goal.py",
        "atelier_kernel.py",
        "atelier_machine.py",
        "atelier_pr_body.py",
    ], "T1: the guarded modules are " + repr(sorted(modules))
    findings = dead_symbol_findings(modules, corpus_sources())
    assert findings == (), "T1: the dead symbols are " + repr(findings)
    assert "TICKET_MAX_BYTES" in referenced_names(corpus_sources()), (
        "T1: an exact literal of a test does not count as a reference"
    )


def test_the_four_cleaned_dead_symbols_restored_are_reported():
    """T3 the four cleaned dead symbols restored are reported: copies carrying PATH_PATTERN, implementation_evidence, the shadowed INSTALL_FORBIDDEN and VOTES yield four findings."""
    copies = restored_scripts()
    assert "VOTES" in copies["atelier_decision.py"], (
        "T3: the copy of the decision seat carries no restored VOTES"
    )
    findings = dead_symbol_findings(copies, corpus_sources())
    assert len(findings) == 4, "T3: the restored dead symbols yield " + repr(findings)
    orphans = sorted(
        finding.split(": ", 1)[1].split(" ")[0]
        for finding in findings
        if "never referenced" in finding
    )
    assert orphans == ["PATH_PATTERN", "VOTES", "implementation_evidence"], (
        "T3: the reported orphans are " + repr(orphans)
    )
    duplicates = [finding for finding in findings if "defined twice" in finding]
    assert len(duplicates) == 1, "T3: the shadowed definition is reported as " + repr(duplicates)
    assert "INSTALL_FORBIDDEN" in duplicates[0], (
        "T3: the duplicate finding is " + repr(duplicates[0])
    )
    lines = [
        index
        for index, line in enumerate(copies["atelier_machine.py"].splitlines(), start=1)
        if line.startswith("INSTALL_FORBIDDEN")
    ]
    assert len(lines) == 2, "T3: the copy carries INSTALL_FORBIDDEN at " + repr(lines)
    assert str(lines[0]) in duplicates[0] and str(lines[1]) in duplicates[0], (
        "T3: the duplicate finding names both lines: " + repr(duplicates[0])
    )


def test_a_top_level_name_defined_twice_in_one_module_is_reported_with_both_lines():
    """T2 a top level name defined twice in one module is reported with both lines: an atelier script carrying a second definition of INSTALL_FORBIDDEN yields one finding naming both lines."""
    modules = atelier_modules()
    source = modules["atelier_machine.py"]
    defined = [
        index
        for index, line in enumerate(source.splitlines(), start=1)
        if line.startswith("INSTALL_FORBIDDEN")
    ]
    assert len(defined) == 1, "T2: the atelier script defines INSTALL_FORBIDDEN at " + repr(defined)
    injected = source + "\nINSTALL_FORBIDDEN = (\"uninstall\", \"remove\")\n"
    repeated = len(injected.splitlines())
    assert repeated > defined[0], "T2: the repeated definition reads line " + repr(repeated)
    copies = dict(modules)
    copies["atelier_machine.py"] = injected
    findings = dead_symbol_findings(copies, corpus_sources())
    assert len(findings) == 1, "T2: the duplicate definition yields " + repr(findings)
    assert findings[0].startswith("atelier_machine.py: "), (
        "T2: the finding names its module: " + repr(findings[0])
    )
    assert "INSTALL_FORBIDDEN" in findings[0], "T2: the finding is " + repr(findings[0])
    assert str(defined[0]) in findings[0] and str(repeated) in findings[0], (
        "T2: the finding names both lines: " + repr(findings[0])
    )
