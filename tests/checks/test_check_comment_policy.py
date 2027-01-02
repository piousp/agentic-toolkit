"""Cases for scripts/check_comment_policy.py."""

import sys

from support.paths import ROOT

SCRIPT = "scripts/check_comment_policy.py"
DEMO = "skills/coding/demo/scripts/demo.py"
AGENT_DEMO = "agents/coding/demo/scripts/demo.py"


def write_script(root, text, relative=DEMO):
    """Write `text` as the script at `relative` under `root` and return its path."""
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_agent_script(root, text):
    """Write `text` as the demo agent script under `root` and return its path."""
    return write_script(root, text, AGENT_DEMO)


def check(run, *args):
    """Run check_comment_policy.py with `args` and return the result and both streams joined."""
    result = run([sys.executable, SCRIPT, *args])
    return result, result.out + result.err


def test_a_justifying_comment_is_rejected(run, tmp_path):
    """checks comment policy T245: a justifying comment in a skill script is rejected"""
    write_script(tmp_path, "VALUE = 1\n\n# this explains why\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 1, str(result)
    assert f"{DEMO}:3" in output, f"T245: the violation does not name the line\n{result}"


def test_a_comment_carrying_an_external_url_is_accepted(run, tmp_path):
    """checks comment policy T246: a comment carrying an external URL is accepted"""
    write_script(tmp_path, "VALUE = 1\n\n# see https://example.invalid/spec\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 0, f"T246: the URL comment was refused\n{result}"
    assert "check_comment_policy: ok (1 scripts)" in output, str(result)


def test_a_shebang_and_a_closed_pragma_are_accepted(run, tmp_path):
    """checks comment policy T247: a shebang on line 1 and a pragma of the closed set are accepted"""
    write_script(
        tmp_path,
        "#!/usr/bin/env python3\n"
        "import sys  # noqa: E402\n"
        "VALUE = 1  # type: ignore\n"
        "OTHER = 2  # pragma: no cover\n",
    )

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 0, f"T247: an allowed comment was refused\n{result}"
    assert "check_comment_policy: ok (1 scripts)" in output, str(result)


def test_a_pragma_outside_the_closed_set_is_rejected(run, tmp_path):
    """checks comment policy T248: a pragma outside the closed set is rejected"""
    write_script(tmp_path, "VALUE = 1\n\n# pylint: disable=all\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 1, f"T248: a pragma outside the set exited {result.code}\n{result}"
    assert f"{DEMO}:3" in output, f"T248: the violation does not name the line\n{result}"


def test_a_hash_inside_a_string_literal_is_not_a_comment(run, tmp_path):
    """checks comment policy T249: a hash inside a string literal is not a comment"""
    write_script(
        tmp_path,
        'STYLE = "--fg: #1f2328;"\n'
        'TITLE = "## title"\n',
    )

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 0, f"T249: a hash inside a string literal was refused\n{result}"


def test_a_root_that_is_not_a_directory_is_an_environment_error(run, tmp_path):
    """checks comment policy T250: a root that is not a directory is an environment error"""
    result, _ = check(run, "--root", str(tmp_path / "none"))

    assert result.code == 2, f"T250: a missing root exited {result.code}\n{result}"


def test_a_script_that_does_not_tokenize_is_an_environment_error(run, tmp_path):
    """checks comment policy T251: a skill script that does not tokenize is an environment error"""
    write_script(tmp_path, 'VALUE = "unterminated\n')

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 2, f"T251: an unterminated string exited {result.code}\n{result}"
    assert DEMO in output, f"T251: the environment error does not name the file\n{result}"


def test_this_repository_skill_and_agent_scripts_are_accepted(run):
    """checks comment policy T252: this repository's skill and agent scripts are accepted"""
    result, output = check(run, "--root", str(ROOT))

    assert result.code == 0, f"T252: the repository's skill and agent scripts were refused\n{result}"
    assert "check_comment_policy: ok (18 scripts)" in output, str(result)


def test_the_offline_entry_points_name_the_comment_policy():
    """checks comment policy T253: the offline entry points name the comment policy"""
    for entry in ("scripts/pre_push.sh", ".github/workflows/ci.yml", "AGENTS.md"):
        text = (ROOT / entry).read_text(encoding="utf-8")
        assert SCRIPT in text, f"T253: {entry} does not name {SCRIPT}"


def test_a_shebang_outside_the_first_line_is_rejected(run, tmp_path):
    """checks comment policy T260: a shebang outside the first line is rejected"""
    write_script(tmp_path, "VALUE = 1\n\n#!/usr/bin/env python3\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 1, f"T260: a shebang after line 1 exited {result.code}\n{result}"
    assert f"{DEMO}:3" in output, f"T260: the violation does not name the line\n{result}"


def test_the_default_root_is_the_repository_the_script_sits_in(run):
    """checks comment policy T261: the default root is the repository the script sits in"""
    result, output = check(run)

    assert result.code == 0, f"T261: the default root was refused\n{result}"
    assert "check_comment_policy: ok (18 scripts)" in output, str(result)


def test_a_justifying_comment_that_merely_mentions_a_pragma_word_is_rejected(run, tmp_path):
    """checks comment policy T269: a justifying comment that merely mentions a pragma word is rejected"""
    write_script(tmp_path, "VALUE = 1\n\n# this line needs no noqa at all\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 1, f"T269: a prose comment naming a pragma word exited {result.code}\n{result}"
    assert f"{DEMO}:3" in output, f"T269: the violation does not name the line\n{result}"


def test_a_justifying_comment_in_an_agent_script_is_rejected(run, tmp_path):
    """checks comment policy T442: a justifying comment in an agent script is rejected"""
    write_agent_script(tmp_path, "VALUE = 1\n\n# this explains why\n")

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 1, f"T442: a justifying comment in an agent script exited {result.code}\n{result}"
    assert f"{AGENT_DEMO}:3" in output, f"T442: the violation does not name the line\n{result}"


def test_a_shebang_a_closed_pragma_and_a_url_comment_in_an_agent_script_are_accepted(run, tmp_path):
    """checks comment policy T443: a shebang, a closed pragma and a URL comment in an agent script are accepted"""
    write_agent_script(
        tmp_path,
        "#!/usr/bin/env python3\n"
        "import sys  # noqa: E402\n"
        "SEE = 1  # see https://example.invalid/spec\n",
    )

    result, output = check(run, "--root", str(tmp_path))

    assert result.code == 0, f"T443: an allowed comment in an agent script was refused\n{result}"
    assert "check_comment_policy: ok (1 scripts)" in output, str(result)
