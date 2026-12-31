"""Cases for the replay section of agents/coding/code-implementer/README.md."""

import json
import re
import shlex
import sys
from pathlib import Path

from certificate.test_tdd_certificate import GREEN_WIDGET, SCRIPT, completed_certificate
from support.cli import Result, script
from support.paths import ROOT
from support.trees import write_files

README = ROOT / "agents/coding/code-implementer/README.md"
KERNEL = ROOT / "skills/coding/pablo-atelier/scripts/atelier_kernel.py"
HEADING = "## Replay a certificate"
COMMAND = (
    "python3 agents/coding/code-implementer/scripts/tdd_certificate.py"
    " verify --certificate FILE --repo DIR"
)
GOAL_ARGV = [
    "python3",
    "<script path>",
    "verify",
    "--certificate",
    "<certificate path>",
    "--repo",
    ".",
]
TRAVELS = (
    "The certificate travels with the job as a file, because a run writes it outside the repository."
)
CI_LINES = (
    "- uses: actions/checkout@v4",
    "fetch-depth: 0",
    "run: " + COMMAND.replace("--repo DIR", "--repo ."),
)
ONLY_FLAGS = (
    "`verify` takes only `--certificate` and `--repo` and needs neither the atelier run directory"
    " nor the agent."
)
EXIT_SENTENCES = (
    "`0`: the certificate replays: the base commit is in the history of `DIR`, every subject digest"
    " matches, the red exit code and assertion replay over the base commit with the red subject rows,"
    " and the green exit code and counts replay over `DIR`.",
    "`1`: an evidence refusal or the first mismatch: `FILE` is not a statement, a recorded value does"
    " not replay, or the replay changed `DIR`, and stderr names the first one that fails.",
    "`2`: an input or environment error: a flag is missing or unknown, `DIR` is not the root of a git"
    " repository, `FILE` cannot be read, or the recorded command cannot be spawned, in which case stderr"
    " also names the temporary tree it keeps.",
)
SCOPE_SENTENCES = (
    "`DIR` holds the new tree, and `predicate.baseCommit` is reachable in its history (a full clone or"
    " `fetch-depth: 0`).",
    "`verify` re-runs the target test alone and judges no quality, coverage, suite or type-check.",
)


def replay_section() -> str:
    """Return the replay section of the README, up to the next section."""
    text = README.read_text(encoding="utf-8")
    marker = f"\n{HEADING}\n"
    assert marker in text, f"{README.name} has no {HEADING!r} section"
    return text.split(marker, 1)[1].split("\n## ", 1)[0]


def flat(text: str) -> str:
    """Return text with every run of whitespace collapsed to one space."""
    return " ".join(text.split())


def documented_command() -> str:
    """Return the verify command line the section documents."""
    for line in replay_section().splitlines():
        if line.strip().startswith(COMMAND.split(" --certificate")[0]):
            return line.strip()
    raise AssertionError("the replay section documents no verify command line")


def ci_block() -> str:
    """Return the body of the one yaml block of the replay section."""
    blocks = re.findall(r"```yaml\n(.*?)```", replay_section(), re.DOTALL)
    assert len(blocks) == 1, f"the replay section holds {len(blocks)} yaml blocks, expected 1"
    return blocks[0]


def goal_check_text() -> str:
    """Return the body of the one json block of the README."""
    blocks = re.findall(r"```json\n(.*?)```", README.read_text(encoding="utf-8"), re.DOTALL)
    assert len(blocks) == 1, f"the README holds {len(blocks)} json blocks, expected 1"
    return blocks[0]


def command_replay(repo: Path, certificate: Path) -> tuple[list[str], Path]:
    """Return the documented command with its placeholders filled, and its cwd."""
    mapping = {"python3": sys.executable, "FILE": str(certificate), "DIR": str(repo)}
    return [mapping.get(token, token) for token in shlex.split(documented_command())], ROOT


def goal_check_replay(repo: Path, certificate: Path) -> tuple[list[str], Path]:
    """Return the argv of the documented goal check with its placeholders filled, and its cwd."""
    mapping = {
        "python3": sys.executable,
        "<script path>": str(ROOT / SCRIPT),
        "<certificate path>": str(certificate),
    }
    argv = json.loads(goal_check_text())["argv"]
    return [mapping.get(token, token) for token in argv], repo


def replay_twice(run, tmp_path, documented) -> tuple[Result, Result]:
    """Replay a certified repository, change one byte of a subject file and replay again."""
    documented(tmp_path, tmp_path)
    repo, certificate = completed_certificate(run, tmp_path)
    argv, cwd = documented(repo, certificate)
    clean = run(argv, cwd=cwd)
    write_files(repo, {"src/widget.py": GREEN_WIDGET.replace("return 3", "return 4")})
    changed = run(argv, cwd=cwd)
    return clean, changed


def test_the_documented_command_replays_a_certified_tree_and_refuses_a_one_byte_change(run, tmp_path):
    """replay docs T469: the documented verify command exits 0 on a certified tree and 1 after one byte changes."""
    assert shlex.split(documented_command())[0] == "python3"
    clean, changed = replay_twice(run, tmp_path, command_replay)
    assert (documented_command(), clean.code, changed.code) == (COMMAND, 0, 1), f"{clean}\n{changed}"


def test_the_documented_command_passes_only_the_two_flags_verify_registers():
    """replay docs T470: the documented command parses with exactly the two flags verify registers."""
    parsed = script(ROOT / SCRIPT).build_parser().parse_args(shlex.split(documented_command())[2:])
    assert (ONLY_FLAGS in flat(replay_section()), vars(parsed)) == (
        True,
        {"subcommand": "verify", "certificate": "FILE", "repo": "DIR"},
    )


def test_the_replay_section_states_the_meaning_of_each_exit_code():
    """replay docs T471: the section states what exit 0, 1 and 2 of verify mean."""
    text = flat(replay_section())
    assert [sentence for sentence in EXIT_SENTENCES if sentence not in text] == []


def test_the_replay_section_states_the_tree_history_and_the_limit_of_verify():
    """replay docs T472: the section states the tree and history verify needs and what it does not judge."""
    text = flat(replay_section())
    assert [sentence for sentence in SCOPE_SENTENCES if sentence not in text] == []


def test_the_goal_check_block_is_an_atelier_check_that_replays_in_the_repository_root(run, tmp_path):
    """replay docs T473: the json block is a valid atelier check and replays from the repository root."""
    kernel = script(KERNEL)
    parsed = kernel.parse_ticket_check(goal_check_text())
    clean, changed = replay_twice(run, tmp_path, goal_check_replay)
    assert (
        isinstance(parsed, kernel.Pass),
        json.loads(goal_check_text())["argv"],
        clean.code,
        changed.code,
    ) == (True, GOAL_ARGV, 0, 1), f"{clean}\n{changed}"


def test_the_ci_note_checks_out_full_history_and_runs_the_documented_command():
    """replay docs T474: the CI note checks out the full history and runs the documented command."""
    lines = [line.strip() for line in ci_block().splitlines()]
    assert ([line for line in CI_LINES if line not in lines], TRAVELS in flat(replay_section())) == ([], True)
