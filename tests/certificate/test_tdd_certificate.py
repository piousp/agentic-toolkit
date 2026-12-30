"""Cases for agents/coding/code-implementer/scripts/tdd_certificate.py."""

import ast
import hashlib
import json
import sys

from support.paths import ROOT
from support.trees import git_head, git_repo, write_files

SCRIPT = "agents/coding/code-implementer/scripts/tdd_certificate.py"
TEST_FILE = "tests/test_widget.py"
TEST_ID = "tests/test_widget.py::test_widget"
RED_TEST = "def test_widget():\n    assert 1 == 2\n"
GREEN_WIDGET = "def total(items):\n    return 3\n"
FAKE_TEST = (
    "import os\n"
    "import sys\n"
    "from pathlib import Path\n"
    "\n"
    'widget = Path(__file__).resolve().parent / "src" / "widget.py"\n'
    'if "len(" in widget.read_text(encoding="utf-8"):\n'
    '    print(f"FAILED {os.getcwd()}/tests/test_widget.py::test_widget - AssertionError: assert 1 == 2")\n'
    "    sys.exit(1)\n"
    'print("===== 2 passed in 0.01s =====")\n'
)
BASE_FILES = {
    ".gitignore": "ignored/\n",
    "src/widget.py": "def total(items):\n    return len(items)\n",
    "sub/keep.txt": "keep\n",
    "fake_test.py": FAKE_TEST,
}
REPORT = (
    "import os\n"
    "import sys\n"
    "\n"
    'print(f"FAILED {os.getcwd()}/tests/test_widget.py::test_widget - AssertionError: assert 1 == 2")\n'
    'print("E   assert 1 == 2")\n'
    "print()\n"
    'print("===== 1 failed in 0.02s =====")\n'
    "sys.exit(1)\n"
)


def parse_script():
    """Return the syntax tree of the published script."""
    path = ROOT / SCRIPT
    assert path.is_file(), f"{SCRIPT} is missing"
    return ast.parse(path.read_text(encoding="utf-8"))


def red_repo(tmp_path):
    """Build the base repository with the untracked failing test file and return its path."""
    repo = git_repo(tmp_path / "repo", BASE_FILES)
    write_files(repo, {TEST_FILE: RED_TEST})
    return repo


def green_repo(tmp_path):
    """Build the base repository with the fixed widget, the untracked files and the test file."""
    repo = git_repo(tmp_path / "repo", BASE_FILES)
    write_files(
        repo,
        {
            TEST_FILE: RED_TEST,
            "src/widget.py": GREEN_WIDGET,
            "notes/todo.txt": "todo\n",
            "ignored/notes.txt": "ignored\n",
        },
    )
    return repo


def paths_repo(tmp_path):
    """Build a failing red repository whose untracked paths and modified test file are its subjects."""
    repo = git_repo(
        tmp_path / "repo",
        {
            ".gitignore": "ignored/\n",
            "fake_test.py": FAKE_TEST,
            TEST_FILE: "def test_widget():\n    assert 1 == 1\n",
        },
    )
    write_files(
        repo,
        {
            TEST_FILE: RED_TEST,
            "src/widget.py": BASE_FILES["src/widget.py"],
            "notes/todo.txt": "todo\n",
            "ignored/notes.txt": "ignored\n",
        },
    )
    return repo


def certify_red(run, repo, certificate, *, command=None, test_id=TEST_ID, cwd=None):
    """Run `certify --phase red` over the repository at repo and return its result."""
    argv = [
        sys.executable,
        SCRIPT,
        "certify",
        "--phase",
        "red",
        "--repo",
        str(repo),
        "--command",
        f"{sys.executable} fake_test.py" if command is None else command,
        "--test-file",
        TEST_FILE,
        "--test-id",
        test_id,
        "--certificate",
        str(certificate),
    ]
    if cwd is not None:
        argv += ["--cwd", cwd]
    return run(argv)


def test_the_red_phase_writes_the_statement_with_the_base_commit_and_one_subject_row(run, tmp_path):
    """certificate CLI T414: the red phase writes the statement with the base commit and one subject row"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate)

    assert result.code == 0, f"T414: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T414: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    digest = hashlib.sha256((repo / TEST_FILE).read_bytes()).hexdigest()
    assert document["_type"] == "https://in-toto.io/Statement/v1"
    assert document["predicateType"] == "pablo-tdd-certificate/v1"
    assert document["subject"] == [{"digest": {"sha256": digest}, "name": TEST_FILE}]
    assert document["predicate"]["baseCommit"] == git_head(repo)


def test_the_red_assertion_roots_the_repository_path_at_a_dot_and_seals_its_sha256(run, tmp_path):
    """certificate CLI T415: the red assertion roots the repository path at a dot and seals its SHA-256"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate)

    assert result.code == 0, f"T415: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T415: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    expected = "FAILED ./tests/test_widget.py::test_widget - AssertionError: assert 1 == 2"
    red = document["predicate"]["red"]
    assert red["assertion"] == expected, (
        f"T415: the assertion is not rooted at a dot\n{red['assertion']!r}"
    )
    assert red["assertionSha256"] == hashlib.sha256(expected.encode("utf-8")).hexdigest()


def test_the_assertion_is_the_anchor_line_plus_the_contiguous_non_empty_lines_after_it(run, tmp_path):
    """certificate CLI T416: the assertion is the anchor line plus the contiguous non-empty lines after it"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "report.py": REPORT})
    write_files(repo, {TEST_FILE: RED_TEST})
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate, command=f"{sys.executable} report.py")

    assert result.code == 0, f"T416: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T416: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    expected = (
        "FAILED ./tests/test_widget.py::test_widget - AssertionError: assert 1 == 2\n"
        "E   assert 1 == 2"
    )
    assertion = document["predicate"]["red"]["assertion"]
    assert assertion == expected, f"T416: the assertion is not the anchor block\n{assertion!r}"


def test_cwd_runs_the_command_in_that_directory(run, tmp_path):
    """certificate CLI T417: --cwd runs the command in that directory"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(
        run, repo, certificate, command=f"{sys.executable} ../fake_test.py", cwd="sub"
    )

    assert result.code == 0, f"T417: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T417: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    assertion = document["predicate"]["red"]["assertion"]
    assert assertion.startswith("FAILED ./sub/tests/test_widget.py::test_widget"), (
        f"T417: the command did not run in --cwd\n{assertion!r}"
    )


def test_the_subject_rows_name_every_modified_and_untracked_path_once_sorted_and_no_ignored_path(run, tmp_path):
    """certificate CLI T421: the subject rows name every modified and untracked path once, sorted, and no ignored path"""
    repo = paths_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate)

    assert result.code == 0, f"T421: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T421: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    names = [row["name"] for row in document["subject"]]
    assert names == ["notes/todo.txt", "src/widget.py", "tests/test_widget.py"], (
        f"T421: the subject names are not the sorted changed paths\n{names}"
    )


def test_each_subject_digest_is_the_sha256_of_the_path_bytes(run, tmp_path):
    """certificate CLI T422: each subject digest is the SHA-256 of the path's bytes"""
    repo = paths_repo(tmp_path)
    write_files(repo, {"notes/empty.txt": ""})
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate)

    assert result.code == 0, f"T422: certify --phase red did not exit 0\n{result}"
    assert certificate.is_file(), f"T422: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    names = [row["name"] for row in document["subject"]]
    assert "notes/empty.txt" in names, f"T422: the zero-byte path is not a subject row: {names}"
    for row in document["subject"]:
        digest = hashlib.sha256((repo / row["name"]).read_bytes()).hexdigest()
        assert row["digest"]["sha256"] == digest, (
            f"T422: the digest of {row['name']} is not the SHA-256 of its bytes"
        )


def test_two_red_runs_over_the_same_tree_write_byte_identical_certificates(run, tmp_path):
    """certificate CLI T423: two red runs over the same tree write byte-identical certificates"""
    repo = red_repo(tmp_path)
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"

    first_result = certify_red(run, repo, first)
    second_result = certify_red(run, repo, second)

    assert first_result.code == 0, f"T423: the first run did not exit 0\n{first_result}"
    assert second_result.code == 0, f"T423: the second run did not exit 0\n{second_result}"
    first_bytes = first.read_bytes()
    assert first_bytes == second.read_bytes(), "T423: the two certificates are not byte-identical"
    text = first_bytes.decode("utf-8")
    assert text.endswith("\n") and not text.endswith("\n\n"), (
        "T423: the certificate does not end with exactly one newline"
    )
    document = json.loads(text)
    assert list(document) == ["_type", "predicate", "predicateType", "subject"], (
        f"T423: the top-level keys are not the sorted ones: {list(document)}"
    )
    assert list(document["predicate"]) == [
        "baseCommit",
        "command",
        "cwd",
        "red",
        "testFile",
        "testId",
    ], f"T423: the predicate keys are not the sorted ones: {list(document['predicate'])}"
    assert list(document["predicate"]["red"]) == [
        "assertion",
        "assertionSha256",
        "exitCode",
        "failingTest",
    ], f"T423: the red keys are not the sorted ones: {list(document['predicate']['red'])}"


def test_the_red_phase_refuses_a_command_that_exits_0(run, tmp_path):
    """certificate CLI T418: the red phase refuses a command that exits 0"""
    repo = red_repo(tmp_path)
    write_files(repo, {"passing.py": 'print("FAILED ./tests/test_widget.py::test_widget")\n'})
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate, command=f"{sys.executable} passing.py")

    assert result.code == 1, f"T418: certify --phase red did not exit 1\n{result}"
    assert not certificate.exists(), f"T418: certify --phase red wrote a certificate\n{result}"
    assert "exited 0" in result.err, f"T418: stderr does not name the exit code\n{result}"


def test_the_red_phase_refuses_an_output_that_names_no_test_id(run, tmp_path):
    """certificate CLI T419: the red phase refuses an output that names no test id"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    other = "tests/test_widget.py::test_other"

    result = certify_red(run, repo, certificate, test_id=other)

    assert result.code == 1, f"T419: certify --phase red did not exit 1\n{result}"
    assert not certificate.exists(), f"T419: certify --phase red wrote a certificate\n{result}"
    assert other in result.err, f"T419: stderr does not name the test id\n{result}"


def test_the_red_phase_refuses_a_tree_changed_outside_the_test_file(run, tmp_path):
    """certificate CLI T420: the red phase refuses a tree changed outside the test file"""
    repo = red_repo(tmp_path)
    write_files(repo, {"src/widget.py": "def total(items):\n    return len(items) + 1\n"})
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate)

    assert result.code == 1, f"T420: certify --phase red did not exit 1\n{result}"
    assert not certificate.exists(), f"T420: certify --phase red wrote a certificate\n{result}"
    assert "src/widget.py" in result.err, f"T420: stderr does not name the changed path\n{result}"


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
