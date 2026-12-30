"""Cases for agents/coding/code-implementer/scripts/tdd_certificate.py."""

import ast
import sys

from support.paths import ROOT

SCRIPT = "agents/coding/code-implementer/scripts/tdd_certificate.py"


def parse_script():
    """Return the syntax tree of the published script."""
    path = ROOT / SCRIPT
    assert path.is_file(), f"{SCRIPT} is missing"
    return ast.parse(path.read_text(encoding="utf-8"))


def test_the_parser_registers_exactly_certify_and_verify(run):
    """certificate CLI T411: the parser registers exactly certify and verify"""
    result = run([sys.executable, SCRIPT, "--help"])

    assert result.code == 0, f"T411: --help did not exit 0\n{result}"
    assert "{certify,verify}" in result.out, (
        f"T411: the usage does not carry exactly certify and verify\n{result}"
    )


def test_the_script_imports_only_the_standard_library():
    """certificate file T412: the script imports only the standard library"""
    roots = set()
    for node in ast.walk(parse_script()):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            roots.add((node.module or "").split(".")[0])

    outside = sorted(root for root in roots if root not in sys.stdlib_module_names)

    assert not outside, f"T412: imports outside the standard library: {outside}"


def test_the_docstring_names_process_evidence_not_a_quality_predictor():
    """certificate file T413: the docstring names the certificate process evidence and not a quality predictor, with the ESEM study URL"""
    docstring = ast.get_docstring(parse_script())

    assert docstring is not None, "T413: the script carries no module docstring"
    assert "not a quality predictor" in docstring, f"T413: the docstring does not state that the certificate is not a quality predictor\n{docstring}"
    assert "https://dl.acm.org/doi/10.1145/2652524.2652526" in docstring, f"T413: the docstring does not carry the ESEM study URL\n{docstring}"
