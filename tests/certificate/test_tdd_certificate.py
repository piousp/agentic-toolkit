"""Cases for agents/coding/code-implementer/scripts/tdd_certificate.py."""

import ast
import hashlib
import json
import sys

from support.paths import ROOT
from support.trees import _git, git_head, git_repo, write_files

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
EXIT_TEST = (
    "import os\n"
    "import sys\n"
    "from pathlib import Path\n"
    "\n"
    'widget = Path(__file__).resolve().parent / "src" / "widget.py"\n'
    'if "len(" in widget.read_text(encoding="utf-8"):\n'
    '    print(f"FAILED {os.getcwd()}/tests/test_widget.py::test_widget - AssertionError: assert 1 == 2")\n'
    "    sys.exit(1)\n"
    'print("===== 1 failed, 2 passed, 3 skipped in 0.12s =====")\n'
    "sys.exit(3)\n"
)
BASE_FILES = {
    ".gitignore": "ignored/\n",
    "src/widget.py": "def total(items):\n    return len(items)\n",
    "sub/keep.txt": "keep\n",
    "fake_test.py": FAKE_TEST,
}
SUMMARY_TEST = (
    "import os\n"
    "import sys\n"
    "from pathlib import Path\n"
    "\n"
    'widget = Path(__file__).resolve().parent / "src" / "widget.py"\n'
    'if "len(" in widget.read_text(encoding="utf-8"):\n'
    '    print(f"FAILED {os.getcwd()}/tests/test_widget.py::test_widget - AssertionError: assert 1 == 2")\n'
    "    sys.exit(1)\n"
    'print(os.environ["SUMMARY_LINE"])\n'
    "sys.exit(0)\n"
)
SUMMARY_CASES = (
    ("===== 1 failed, 2 passed, 3 skipped in 0.12s =====", (2, 1, 3, 6)),
    ("Tests run: 7, Failures: 2, Errors: 0, Skipped: 1", (4, 2, 1, 7)),
    ("8 tests completed, 3 failed, 1 skipped", (4, 3, 1, 8)),
    ("Tests:       3 failed, 1 skipped, 5 passed, 9 total", (5, 3, 1, 9)),
)
REFUSED_SUMMARIES = (
    "===== 1 error, 2 passed in 0.10s =====",
    "Tests: 2 passed, 5 total",
)
GREEN_TEST = (
    "import pytest\n"
    "\n"
    "def test_widget():\n"
    "    assert 1 == 1\n"
    "\n"
    "def test_second():\n"
    "    assert 1 == 1\n"
    "\n"
    '@pytest.mark.skip(reason="skipped")\n'
    "def test_skipped():\n"
    "    assert 1 == 1\n"
)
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
NOTES_TEST = (
    "import os\n"
    "import sys\n"
    "from pathlib import Path\n"
    "\n"
    'widget = Path(__file__).resolve().parent / "src" / "widget.py"\n'
    'notes = Path(__file__).resolve().parent / "notes" / "todo.txt"\n'
    'if "len(" in widget.read_text(encoding="utf-8") and notes.is_file():\n'
    '    print(f"FAILED {os.getcwd()}/tests/test_widget.py::test_widget - AssertionError: assert 1 == 2")\n'
    "    sys.exit(1)\n"
    'print("===== 2 passed in 0.01s =====")\n'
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


def notes_repo(tmp_path):
    """Build a repository whose failing command reads the untracked notes/todo.txt beside the widget."""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "notes_test.py": NOTES_TEST})
    write_files(repo, {TEST_FILE: RED_TEST, "notes/todo.txt": "todo\n"})
    return repo


def certify_red(
    run, repo, certificate, *, command=None, test_id=TEST_ID, cwd=None, test_file=TEST_FILE
):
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
        test_file,
        "--test-id",
        test_id,
        "--certificate",
        str(certificate),
    ]
    if cwd is not None:
        argv += ["--cwd", cwd]
    return run(argv)


def certify_green(
    run, repo, certificate, *, command=None, test_id=TEST_ID, cwd=None, env=None, test_file=TEST_FILE
):
    """Run `certify --phase green` over the repository at repo and return its result."""
    argv = [
        sys.executable,
        SCRIPT,
        "certify",
        "--phase",
        "green",
        "--repo",
        str(repo),
        "--command",
        f"{sys.executable} fake_test.py" if command is None else command,
        "--test-file",
        test_file,
        "--test-id",
        test_id,
        "--certificate",
        str(certificate),
    ]
    if cwd is not None:
        argv += ["--cwd", cwd]
    return run(argv, env=env)


def verify(run, repo, certificate):
    """Run `verify` over the certificate at certificate and the repository at repo."""
    return run(
        [
            sys.executable,
            SCRIPT,
            "verify",
            "--certificate",
            str(certificate),
            "--repo",
            str(repo),
        ]
    )


def completed_certificate(run, tmp_path, *, command=None, cwd=None):
    """Certify a red repository and its green fix and return the repository and certificate."""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} fake_test.py" if command is None else command
    red_result = certify_red(run, repo, certificate, command=command, cwd=cwd)
    assert red_result.code == 0, f"the red certify did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    green_result = certify_green(run, repo, certificate, command=command, cwd=cwd)
    assert green_result.code == 0, f"the green certify did not exit 0\n{green_result}"
    return repo, certificate


def edit_certificate(certificate, change):
    """Apply change to the certificate document at certificate and write it back."""
    document = json.loads(certificate.read_text(encoding="utf-8"))
    change(document)
    certificate.write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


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
        "subject",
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


def test_the_green_phase_keeps_the_red_observation_and_the_base_commit_and_fills_the_green_counts(
    run, tmp_path
):
    """certificate CLI T424: the green phase keeps the red observation and the base commit and fills the green counts"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    red_result = certify_red(run, repo, certificate)
    assert red_result.code == 0, f"T424: certify --phase red did not exit 0\n{red_result}"
    red_document = json.loads(certificate.read_text(encoding="utf-8"))
    write_files(repo, {"src/widget.py": GREEN_WIDGET})

    result = certify_green(run, repo, certificate)

    assert result.code == 0, f"T424: certify --phase green did not exit 0\n{result}"
    predicate = json.loads(certificate.read_text(encoding="utf-8"))["predicate"]
    assert predicate["red"] == red_document["predicate"]["red"], (
        f"T424: the green phase did not keep the red observation\n{predicate['red']!r}"
    )
    assert predicate["baseCommit"] == red_document["predicate"]["baseCommit"], (
        f"T424: the green phase did not keep the base commit\n{predicate['baseCommit']!r}"
    )
    assert predicate.get("green") == {
        "exitCode": 0,
        "passed": 2,
        "failed": 0,
        "skipped": 0,
        "total": 2,
    }, f"T424: the green counts are not the table's\n{predicate.get('green')!r}"


def test_the_green_exit_code_is_the_command_exit_code(run, tmp_path):
    """certificate CLI T425: the green exit code is the command's exit code"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "exit_test.py": EXIT_TEST})
    write_files(repo, {TEST_FILE: RED_TEST})
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} exit_test.py"
    red_result = certify_red(run, repo, certificate, command=command)
    assert red_result.code == 0, f"T425: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})

    result = certify_green(run, repo, certificate, command=command)

    assert result.code == 0, f"T425: certify --phase green did not exit 0\n{result}"
    green = json.loads(certificate.read_text(encoding="utf-8"))["predicate"].get("green")
    assert green == {"exitCode": 3, "passed": 2, "failed": 1, "skipped": 3, "total": 6}, (
        f"T425: the green exit code is not the command's\n{green!r}"
    )


def test_every_summary_family_of_the_closed_table_yields_its_four_counts(run, tmp_path):
    """certificate CLI T426: every summary family of the closed table yields its four counts"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "summary_test.py": SUMMARY_TEST})
    write_files(repo, {TEST_FILE: RED_TEST})
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} summary_test.py"
    red_result = certify_red(run, repo, certificate, command=command)
    assert red_result.code == 0, f"T426: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})

    for line, (passed, failed, skipped, total) in SUMMARY_CASES:
        result = certify_green(run, repo, certificate, command=command, env={"SUMMARY_LINE": line})

        assert result.code == 0, f"T426: certify --phase green refused {line!r}\n{result}"
        green = json.loads(certificate.read_text(encoding="utf-8"))["predicate"].get("green")
        assert green == {
            "exitCode": 0,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "total": total,
        }, f"T426: the counts of {line!r} are not the table's\n{green!r}"

    live_repo = git_repo(tmp_path / "live", BASE_FILES)
    write_files(live_repo, {TEST_FILE: RED_TEST})
    live_certificate = tmp_path / "live.json"
    live_command = f"{sys.executable} -m pytest -q tests"
    live_red = certify_red(run, live_repo, live_certificate, command=live_command)
    assert live_red.code == 0, f"T426: the live red certify did not exit 0\n{live_red}"
    write_files(live_repo, {TEST_FILE: GREEN_TEST})

    live_result = certify_green(run, live_repo, live_certificate, command=live_command)

    assert live_result.code == 0, f"T426: the live green certify did not exit 0\n{live_result}"
    live_green = json.loads(live_certificate.read_text(encoding="utf-8"))["predicate"].get(
        "green"
    )
    assert live_green == {"exitCode": 0, "passed": 2, "failed": 0, "skipped": 1, "total": 3}, (
        f"T426: the live pytest counts are not the table's\n{live_green!r}"
    )


def test_a_summary_carrying_a_token_the_four_counts_cannot_represent_is_refused(run, tmp_path):
    """certificate CLI T427: a summary carrying a token the four counts cannot represent is refused"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "summary_test.py": SUMMARY_TEST})
    write_files(repo, {TEST_FILE: RED_TEST})
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} summary_test.py"
    red_result = certify_red(run, repo, certificate, command=command)
    assert red_result.code == 0, f"T427: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    before = certificate.read_bytes()

    for line in REFUSED_SUMMARIES:
        result = certify_green(run, repo, certificate, command=command, env={"SUMMARY_LINE": line})

        assert result.code == 1, f"T427: certify --phase green did not refuse {line!r}\n{result}"
        assert certificate.read_bytes() == before, (
            f"T427: the certificate changed on the refused {line!r}"
        )


def test_an_output_matching_no_summary_row_writes_no_green_observation(run, tmp_path):
    """certificate CLI T428: an output matching no summary row writes no green observation"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "summary_test.py": SUMMARY_TEST})
    write_files(repo, {TEST_FILE: RED_TEST})
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} summary_test.py"
    red_result = certify_red(run, repo, certificate, command=command)
    assert red_result.code == 0, f"T428: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    before = certificate.read_bytes()

    result = certify_green(run, repo, certificate, command=command, env={"SUMMARY_LINE": "ok"})

    assert result.code == 1, f"T428: certify --phase green did not refuse the output\n{result}"
    assert certificate.read_bytes() == before, (
        "T428: the certificate changed on the refused output"
    )


def test_the_green_phase_exits_2_when_the_certificate_is_missing_or_carries_no_predicate_red(
    run, tmp_path
):
    """certificate CLI T429: the green phase exits 2 when the certificate is missing or carries no predicate.red"""
    repo = git_repo(tmp_path / "repo", {**BASE_FILES, "summary_test.py": SUMMARY_TEST})
    write_files(repo, {TEST_FILE: RED_TEST})
    command = f"{sys.executable} summary_test.py"
    missing = tmp_path / "missing.json"

    missing_result = certify_green(run, repo, missing, command=command)

    assert missing_result.code == 2, (
        f"T429: certify --phase green did not exit 2 on a missing certificate\n{missing_result}"
    )
    assert not missing.exists(), f"T429: certify --phase green wrote a certificate\n{missing_result}"

    broken = tmp_path / "broken.json"
    write_files(
        tmp_path,
        {
            "broken.json": json.dumps(
                {
                    "_type": "https://in-toto.io/Statement/v1",
                    "predicate": {"baseCommit": "0" * 40},
                    "predicateType": "pablo-tdd-certificate/v1",
                    "subject": [],
                },
                indent=2,
                sort_keys=True,
            )
            + "\n"
        },
    )
    before = broken.read_bytes()

    broken_result = certify_green(run, repo, broken, command=command)

    assert broken_result.code == 2, (
        f"T429: certify --phase green did not exit 2 on a certificate with no predicate.red\n"
        f"{broken_result}"
    )
    assert broken.read_bytes() == before, (
        "T429: certify --phase green rewrote the certificate carrying no predicate.red"
    )


def test_verify_exits_0_when_every_observation_replays(run, tmp_path):
    """certificate CLI T430: verify exits 0 when every observation replays"""
    repo, certificate = completed_certificate(run, tmp_path)

    result = verify(run, repo, certificate)

    assert result.code == 0, f"T430: verify did not exit 0\n{result}"
    assert "tdd_certificate: verified" in result.out, (
        f"T430: verify did not name the verified certificate\n{result}"
    )


def test_verify_leaves_the_repository_at_the_same_commit_and_status_and_removes_the_temporary_tree(
    run, tmp_path
):
    """certificate CLI T431: verify leaves the repository at the same commit and the same status and removes the temporary tree"""
    repo, certificate = completed_certificate(run, tmp_path)
    before_head = git_head(repo)
    before_status = _git(repo, "status", "--porcelain")

    result = verify(run, repo, certificate)

    assert result.code == 0, f"T431: verify did not exit 0\n{result}"
    assert "tdd_certificate: verified" in result.out, (
        f"T431: verify did not name the verified certificate\n{result}"
    )
    assert git_head(repo) == before_head, f"T431: verify moved the commit\n{result}"
    assert _git(repo, "status", "--porcelain") == before_status, (
        f"T431: verify changed the working tree status\n{result}"
    )
    kept = sorted(
        entry.name
        for entry in tmp_path.iterdir()
        if entry.name.startswith("tdd-certificate-")
    )
    assert not kept, f"T431: the temporary tree remains: {kept}"


def test_verify_exits_1_when_the_certificate_is_not_a_readable_statement(run, tmp_path):
    """certificate CLI T438: verify exits 1 when the certificate is not a readable statement"""
    repo, _ = completed_certificate(run, tmp_path)
    empty = tmp_path / "empty.json"
    broken = tmp_path / "broken.json"
    write_files(tmp_path, {"empty.json": "{}\n", "broken.json": "not json\n"})

    for certificate in (empty, broken):
        result = verify(run, repo, certificate)

        assert result.code == 1, (
            f"T438: verify did not exit 1 on {certificate.name}\n{result}"
        )
        assert str(certificate) in result.err, (
            f"T438: stderr does not carry {certificate}\n{result}"
        )


def test_verify_names_the_first_mismatch_when_the_recorded_failing_test_differs(run, tmp_path):
    """certificate CLI T433: verify names the first mismatch when the recorded failing test differs"""
    repo, certificate = completed_certificate(run, tmp_path)

    def change(document):
        document["predicate"]["red"]["failingTest"] = "tests/test_widget.py::test_other"

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T433: verify did not exit 1\n{result}"
    assert "failingTest" in result.err, f"T433: stderr does not name failingTest\n{result}"


def test_verify_names_the_first_mismatch_when_the_sealed_assertion_digest_differs(run, tmp_path):
    """certificate CLI T434: verify names the first mismatch when the sealed assertion digest differs"""
    repo, certificate = completed_certificate(run, tmp_path)

    def change(document):
        document["predicate"]["red"]["assertionSha256"] = "0" * 64

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T434: verify did not exit 1\n{result}"
    assert "assertionSha256" in result.err, (
        f"T434: stderr does not name assertionSha256\n{result}"
    )


def test_verify_exits_1_when_the_base_commit_is_not_a_commit_of_the_repository(run, tmp_path):
    """certificate CLI T437: verify exits 1 when the base commit is not a commit of the repository"""
    repo, certificate = completed_certificate(run, tmp_path)

    def change(document):
        document["predicate"]["baseCommit"] = "0" * 40

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T437: verify did not exit 1\n{result}"
    assert "baseCommit" in result.err, f"T437: stderr does not name baseCommit\n{result}"


def test_verify_names_the_first_mismatch_when_a_subject_digest_differs(run, tmp_path):
    """certificate CLI T436: verify names the first mismatch when a subject digest differs"""
    repo, certificate = completed_certificate(run, tmp_path)
    write_files(repo, {"src/widget.py": GREEN_WIDGET + "\n"})

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T436: verify did not exit 1\n{result}"
    assert "src/widget.py" in result.err, f"T436: stderr does not name the subject\n{result}"


def test_verify_names_the_first_mismatch_when_the_recorded_red_exit_code_differs(run, tmp_path):
    """certificate CLI T432: verify names the first mismatch when the recorded red exit code differs"""
    repo, certificate = completed_certificate(run, tmp_path)

    def change(document):
        document["predicate"]["red"]["exitCode"] = 2

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T432: verify did not exit 1\n{result}"
    assert "red.exitCode" in result.err, f"T432: stderr does not name red.exitCode\n{result}"


def test_verify_names_the_first_mismatch_when_a_green_count_differs(run, tmp_path):
    """certificate CLI T435: verify names the first mismatch when a green count differs"""
    repo, certificate = completed_certificate(run, tmp_path)

    def change(document):
        document["predicate"]["green"]["passed"] += 1

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T435: verify did not exit 1\n{result}"
    assert "green.passed" in result.err, f"T435: stderr does not name green.passed\n{result}"


def test_verify_replays_both_observations_at_the_recorded_cwd(run, tmp_path):
    """certificate CLI T439: verify replays both observations at the recorded cwd"""
    repo, certificate = completed_certificate(
        run, tmp_path, command=f"{sys.executable} ../fake_test.py", cwd="sub"
    )

    result = verify(run, repo, certificate)

    assert result.code == 0, f"T439: verify did not exit 0\n{result}"
    assert "tdd_certificate: verified" in result.out, (
        f"T439: verify did not name the verified certificate\n{result}"
    )


def test_a_missing_flag_or_an_unreadable_path_is_an_environment_error(run, tmp_path):
    """certificate CLI T440: a missing flag or an unreadable path is an environment error"""
    repo, certificate = completed_certificate(run, tmp_path)
    red = red_repo(tmp_path / "red")
    no_repo = run([sys.executable, SCRIPT, "verify", "--certificate", str(certificate)])
    absent_repo = verify(run, tmp_path / "absent", certificate)
    missing_test_file = certify_red(
        run, red, tmp_path / "missing_test_file.json", test_file="tests/missing.py"
    )
    blue_phase = run(
        [
            sys.executable,
            SCRIPT,
            "certify",
            "--phase",
            "blue",
            "--repo",
            str(red),
            "--command",
            f"{sys.executable} fake_test.py",
            "--test-file",
            TEST_FILE,
            "--test-id",
            TEST_ID,
            "--certificate",
            str(tmp_path / "blue.json"),
        ]
    )
    missing_certificate = verify(run, repo, tmp_path / "missing.json")
    bad_command = certify_red(
        run, red, tmp_path / "bad_command.json", command="tdd-certificate-not-on-path"
    )

    for name, result in (
        ("verify without --repo", no_repo),
        ("--repo not a directory", absent_repo),
        ("--test-file missing", missing_test_file),
        ("--phase blue", blue_phase),
        ("verify on a missing certificate", missing_certificate),
        ("a command not on PATH", bad_command),
    ):
        assert result.code == 2, f"T440: {name} did not exit 2\n{result}"


def test_a_command_that_cannot_be_spawned_keeps_the_temporary_tree(run, tmp_path):
    """certificate CLI T441: a command that cannot be spawned keeps the temporary tree"""
    repo, certificate = completed_certificate(run, tmp_path)
    missing_command = "tdd-certificate-not-on-path"

    def change(document):
        document["predicate"]["command"] = missing_command

    edit_certificate(certificate, change)

    result = verify(run, repo, certificate)

    assert result.code == 2, f"T441: verify did not exit 2\n{result}"
    assert missing_command in result.err, f"T441: stderr does not carry the command\n{result}"
    kept = sorted(
        entry.name
        for entry in tmp_path.iterdir()
        if entry.name.startswith("tdd-certificate-")
    )
    assert len(kept) == 1, f"T441: the temporary tree is not kept: {kept}"


def test_the_green_phase_refuses_certificate_bytes_that_are_not_a_json_object_with_exit_2_naming_the_path(
    run, tmp_path
):
    """certificate CLI T442: the green phase refuses certificate bytes that are not a JSON object, exits 2 naming the path and writes no certificate"""
    repo = red_repo(tmp_path)
    cases = {"not_json.json": "not json\n", "not_object.json": "[]\n"}
    write_files(tmp_path, cases)

    for name, text in cases.items():
        certificate = tmp_path / name

        result = certify_green(run, repo, certificate)

        assert result.code == 2, (
            f"T442: certify --phase green did not exit 2 on {name}\n{result}"
        )
        assert str(certificate) in result.err, (
            f"T442: stderr does not carry {certificate}\n{result}"
        )
        assert certificate.read_text(encoding="utf-8") == text, (
            f"T442: certify --phase green rewrote {name}"
        )


def test_a_repo_that_is_not_the_repository_root_is_refused_naming_the_root(run, tmp_path):
    """certificate CLI T444: a --repo that is not the repository root is refused naming the root"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo / "sub", certificate)

    assert result.code == 2, (
        f"T444: certify --phase red did not exit 2 on a subdirectory\n{result}"
    )
    assert not certificate.exists(), f"T444: certify --phase red wrote a certificate\n{result}"
    assert "not the repository root" in result.err, (
        f"T444: stderr does not name the repository root refusal\n{result}"
    )
    assert str(repo.resolve()) in result.err, (
        f"T444: stderr does not carry the resolved repository root\n{result}"
    )


def test_the_red_phase_refuses_a_cwd_outside_the_repository_before_it_runs_the_command(
    run, tmp_path
):
    """certificate CLI T445: the red phase refuses a --cwd outside the repository before it runs the command"""
    repo = red_repo(tmp_path)
    write_files(
        repo,
        {"toucher.py": "from pathlib import Path\nPath('ran.txt').write_text('ran')\n"},
    )
    certificate = tmp_path / "certificate.json"

    result = certify_red(
        run,
        repo,
        certificate,
        command=f"{sys.executable} {repo / 'toucher.py'}",
        cwd="..",
    )

    assert result.code == 2, (
        f"T445: certify --phase red did not exit 2 on a cwd outside the repository\n{result}"
    )
    assert not certificate.exists(), f"T445: certify --phase red wrote a certificate\n{result}"
    assert "outside the repository: .." in result.err, (
        f"T445: stderr does not carry the outside path\n{result}"
    )
    assert not (tmp_path / "ran.txt").exists(), (
        f"T445: certify --phase red ran the command before refusing the cwd\n{result}"
    )


def test_a_dotslash_spelling_of_the_test_file_certifies_red_as_the_git_relative_path(
    run, tmp_path
):
    """certificate CLI T446: a ./ spelling of the test file certifies red and is recorded as the git-relative path"""
    repo = paths_repo(tmp_path)
    certificate = tmp_path / "certificate.json"

    result = certify_red(run, repo, certificate, test_file=f"./{TEST_FILE}")

    assert result.code == 0, (
        f"T446: certify --phase red did not exit 0 on a ./ spelling\n{result}"
    )
    assert certificate.is_file(), f"T446: certify --phase red wrote no certificate\n{result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    recorded = document["predicate"]["testFile"]
    assert recorded == TEST_FILE, (
        f"T446: the recorded test file is not the git-relative path\n{recorded!r}"
    )
    names = [row["name"] for row in document["subject"]]
    assert names.count(TEST_FILE) == 1, f"T446: the test file is not named once: {names}"


def test_an_absolute_spelling_of_the_test_file_certifies_red_and_green_and_verifies(
    run, tmp_path
):
    """certificate CLI T447: an absolute test file spelling certifies red and green and verifies at exit 0"""
    repo = red_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    absolute = str(repo / TEST_FILE)

    red_result = certify_red(run, repo, certificate, test_file=absolute)
    assert red_result.code == 0, f"T447: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    green_result = certify_green(run, repo, certificate, test_file=absolute)
    assert green_result.code == 0, (
        f"T447: certify --phase green did not exit 0 on an absolute spelling\n{green_result}"
    )

    result = verify(run, repo, certificate)

    assert result.code == 0, f"T447: verify did not exit 0\n{result}"


def test_verify_refuses_a_field_whose_json_type_is_wrong_naming_the_field_path(run, tmp_path):
    """certificate CLI T448: verify refuses a field whose JSON type is wrong, naming the field path"""
    repo, certificate = completed_certificate(run, tmp_path)
    original = certificate.read_text(encoding="utf-8")
    cases = (
        (("predicate", "red", "assertion"), 1, "predicate.red.assertion is not a string"),
        (
            ("predicate", "green", "exitCode"),
            "0",
            "predicate.green.exitCode is not an integer",
        ),
        (("predicate", "red", "exitCode"), True, "predicate.red.exitCode is not an integer"),
    )

    for keys, value, message in cases:
        certificate.write_text(original, encoding="utf-8")

        def change(document, keys=keys, value=value):
            holder = document
            for key in keys[:-1]:
                holder = holder[key]
            holder[keys[-1]] = value

        edit_certificate(certificate, change)

        result = verify(run, repo, certificate)

        assert result.code == 1, f"T448: verify did not exit 1 on {message}\n{result}"
        assert "not a statement" in result.err, (
            f"T448: stderr does not name the statement refusal for {message}\n{result}"
        )
        assert message in result.err, f"T448: stderr does not carry {message}\n{result}"


def test_verify_refuses_a_path_field_that_is_not_a_path_inside_the_repository(run, tmp_path):
    """certificate CLI T449: verify refuses a path field that is not a path inside the repository"""
    repo, certificate = completed_certificate(run, tmp_path)
    original = certificate.read_text(encoding="utf-8")

    def escape_test_file(document):
        document["predicate"]["testFile"] = str(tmp_path / "escape.py")

    def escape_subject_row(document):
        document["subject"][0]["name"] = "../escape.py"

    for change, message in (
        (escape_test_file, "predicate.testFile is not a path inside the repository"),
        (escape_subject_row, "subject row ../escape.py is not a path inside the repository"),
    ):
        certificate.write_text(original, encoding="utf-8")
        edit_certificate(certificate, change)

        result = verify(run, repo, certificate)

        assert result.code == 1, f"T449: verify did not exit 1 on {message}\n{result}"
        assert "not a statement" in result.err, (
            f"T449: stderr does not name the statement refusal for {message}\n{result}"
        )
        assert message in result.err, f"T449: stderr does not carry {message}\n{result}"


def test_verify_stages_the_red_subject_rows_and_exits_0_when_they_are_unchanged(run, tmp_path):
    """certificate CLI T450: verify stages the red subject rows and exits 0 when they are unchanged"""
    repo = notes_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    command = f"{sys.executable} notes_test.py"
    red_result = certify_red(run, repo, certificate, command=command)
    assert red_result.code == 0, f"T450: certify --phase red did not exit 0\n{red_result}"
    document = json.loads(certificate.read_text(encoding="utf-8"))
    names = [row["name"] for row in document["predicate"]["red"]["subject"]]
    assert names == ["notes/todo.txt", TEST_FILE], (
        f"T450: the red subject rows are not the red-time tree\n{names}"
    )
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    green_result = certify_green(run, repo, certificate, command=command)
    assert green_result.code == 0, (
        f"T450: certify --phase green did not exit 0\n{green_result}"
    )

    result = verify(run, repo, certificate)

    assert result.code == 0, f"T450: verify did not exit 0\n{result}"


def test_verify_names_the_red_subject_whose_digest_no_longer_matches_its_red_digest(run, tmp_path):
    """certificate CLI T451: verify names the red subject whose digest no longer matches its red digest"""
    repo = paths_repo(tmp_path)
    certificate = tmp_path / "certificate.json"
    red_result = certify_red(run, repo, certificate)
    assert red_result.code == 0, f"T451: certify --phase red did not exit 0\n{red_result}"
    write_files(repo, {"src/widget.py": GREEN_WIDGET})
    green_result = certify_green(run, repo, certificate)
    assert green_result.code == 0, (
        f"T451: certify --phase green did not exit 0\n{green_result}"
    )

    result = verify(run, repo, certificate)

    assert result.code == 1, f"T451: verify did not exit 1\n{result}"
    assert "mismatch: red subject src/widget.py" in result.err, (
        f"T451: stderr does not name the red subject whose digest changed\n{result}"
    )
