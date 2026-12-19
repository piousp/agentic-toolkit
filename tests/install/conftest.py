"""The install harness: one temporary clone, target and home per case."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from support.cli import run_script
from support.paths import FIX, ROOT

FIXTURE = FIX / "install" / "repo"
MANIFEST = ".agentic-toolkit.manifest"

RUNNERS = {
    "sh": ["sh"],
    "pwsh": ["pwsh", "-NoProfile", "-NonInteractive", "-File"],
}
SCRIPTS = {"sh": "install.sh", "pwsh": "install.ps1"}


def cksum(path):
    """Return the cksum line of one file: the CRC and the byte count."""
    with open(path, "rb") as handle:
        completed = subprocess.run(
            ["cksum"], stdin=handle, capture_output=True, text=True, check=True
        )
    return completed.stdout.strip()


def sha256_of(path):
    """Return the hex sha256 of one file's bytes."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_record(kind, dest, value):
    """Return one manifest line: three tab-separated fields and a newline."""
    return f"{kind}\t{dest}\t{value}\n"


def expected_pi_link_layout(repo):
    """Return the pi link layout the harness fixture installs."""
    return "\n".join(
        [
            f"L AGENTS.md -> {repo}/harness/PROMPT.md",
            "D agents",
            f"L agents/demo-agent -> {repo}/agents/demo/demo-agent",
            f"L agents/other-agent -> {repo}/agents/tools/other-agent",
            f"F mcp.json {cksum(f'{repo}/harness/mcp.example.json')}",
            f"F settings.json {cksum(f'{repo}/harness/settings.example.json')}",
            "D skills",
            f"L skills/demo-skill -> {repo}/skills/demo/demo-skill",
        ]
    )


def expected_claude_link_layout(repo):
    """Return the claude link layout the harness fixture installs."""
    return "\n".join(
        [
            f"L CLAUDE.md -> {repo}/harness/PROMPT.md",
            "D agents",
            f"L agents/demo-agent -> {repo}/agents/demo/demo-agent",
            f"L agents/other-agent -> {repo}/agents/tools/other-agent",
            "D skills",
            f"L skills/demo-skill -> {repo}/skills/demo/demo-skill",
        ]
    )


def expected_pi_copy_layout(repo):
    """Return the pi copy layout the harness fixture installs."""
    return "\n".join(
        [
            f"F AGENTS.md {cksum(f'{repo}/harness/PROMPT.md')}",
            "D agents",
            "D agents/demo-agent",
            f"F agents/demo-agent/AGENT.md {cksum(f'{repo}/agents/demo/demo-agent/AGENT.md')}",
            "D agents/demo-agent/references",
            "F agents/demo-agent/references/notes.md "
            + cksum(f"{repo}/agents/demo/demo-agent/references/notes.md"),
            "D agents/other-agent",
            f"F agents/other-agent/AGENT.md {cksum(f'{repo}/agents/tools/other-agent/AGENT.md')}",
            f"F mcp.json {cksum(f'{repo}/harness/mcp.example.json')}",
            f"F settings.json {cksum(f'{repo}/harness/settings.example.json')}",
            "D skills",
            "D skills/demo-skill",
            f"F skills/demo-skill/SKILL.md {cksum(f'{repo}/skills/demo/demo-skill/SKILL.md')}",
        ]
    )


def expected_pi_copy_manifest(repo):
    """Return the manifest a pi copy install of the fixture writes."""
    return "".join(
        [
            "# agentic-toolkit manifest v1\n",
            manifest_record("file", "AGENTS.md", sha256_of(f"{repo}/harness/PROMPT.md")),
            manifest_record("dir", "agents", "-"),
            manifest_record("dir", "agents/demo-agent", "-"),
            manifest_record(
                "file",
                "agents/demo-agent/AGENT.md",
                sha256_of(f"{repo}/agents/demo/demo-agent/AGENT.md"),
            ),
            manifest_record("dir", "agents/demo-agent/references", "-"),
            manifest_record(
                "file",
                "agents/demo-agent/references/notes.md",
                sha256_of(f"{repo}/agents/demo/demo-agent/references/notes.md"),
            ),
            manifest_record("dir", "agents/other-agent", "-"),
            manifest_record(
                "file",
                "agents/other-agent/AGENT.md",
                sha256_of(f"{repo}/agents/tools/other-agent/AGENT.md"),
            ),
            manifest_record("file", "mcp.json", sha256_of(f"{repo}/harness/mcp.example.json")),
            manifest_record(
                "file", "settings.json", sha256_of(f"{repo}/harness/settings.example.json")
            ),
            manifest_record("dir", "skills", "-"),
            manifest_record("dir", "skills/demo-skill", "-"),
            manifest_record(
                "file",
                "skills/demo-skill/SKILL.md",
                sha256_of(f"{repo}/skills/demo/demo-skill/SKILL.md"),
            ),
        ]
    )


class InstallHarness:
    """One temporary clone, one target and one home, and the runs against them."""

    cksum = staticmethod(cksum)
    sha256_of = staticmethod(sha256_of)
    manifest_record = staticmethod(manifest_record)
    expected_pi_link_layout = staticmethod(expected_pi_link_layout)
    expected_claude_link_layout = staticmethod(expected_claude_link_layout)
    expected_pi_copy_layout = staticmethod(expected_pi_copy_layout)
    expected_pi_copy_manifest = staticmethod(expected_pi_copy_manifest)

    def __init__(self, tmp, impl):
        if shutil.which(RUNNERS[impl][0]) is None:
            raise RuntimeError(
                f"install harness [{impl}]: {RUNNERS[impl][0]} is not on PATH"
            )
        self.tmp = Path(tmp)
        self.impl = impl
        self.t = self.tmp / "target"
        self.home = self.tmp / "home"
        self.repo = self.tmp / "repo"
        self.script = self.repo / "scripts" / SCRIPTS[impl]
        self.status = 0
        self.stdout = ""
        self.stderr = ""
        self.ref_status = 0
        self.ref_stdout = ""
        self.ref_stderr = ""
        self.problems = []
        self.prepare()

    def prepare(self):
        """Build the clone, the empty target and the empty home of one case."""
        (self.repo / "scripts").mkdir(parents=True)
        self.t.mkdir()
        self.home.mkdir()
        shutil.copytree(FIXTURE, self.repo, dirs_exist_ok=True, symlinks=True)
        for name in SCRIPTS.values():
            source = ROOT / "scripts" / name
            if source.is_file():
                shutil.copy(source, self.repo / "scripts" / name)

    @property
    def repo_real(self):
        """The clone path with its symlinks resolved, as the installer records it."""
        return os.path.realpath(self.repo)

    def manifest(self, directory=None):
        """Return the manifest path of a target, this case's target by default."""
        return (self.t if directory is None else Path(directory)) / MANIFEST

    def environment(self, *, no_home=False, extra=None):
        """Return the variables one run receives, None removing one."""
        variables = {
            "PI_CODING_AGENT_DIR": None,
            "CLAUDE_CONFIG_DIR": None,
            "XDG_CACHE_HOME": str(self.tmp / "xdg" / "cache"),
            "XDG_DATA_HOME": str(self.tmp / "xdg" / "data"),
            "XDG_CONFIG_HOME": str(self.tmp / "xdg" / "config"),
            "POWERSHELL_TELEMETRY_OPTOUT": "1",
            "POWERSHELL_UPDATECHECK": "Off",
            "HOME": None if no_home else str(self.home),
        }
        variables.update(extra or {})
        return variables

    def argv(self, script, args, impl=None):
        """Return the command line that runs one script with its arguments."""
        runner = RUNNERS[self.impl if impl is None else impl]
        return [*runner, str(script), *[str(arg) for arg in args]]

    def run(self, *args, env=None, cwd=None, no_home=False):
        """Run the installer once, keeping its streams and its exit code."""
        if no_home and cwd is None:
            (self.tmp / "cwd").mkdir(exist_ok=True)
            cwd = self.tmp / "cwd"
        completed = run_script(
            self.argv(self.script, args),
            cwd=self.tmp if cwd is None else cwd,
            env=self.environment(no_home=no_home, extra=env),
            tmp=self.tmp,
        )
        self.status = completed.code
        self.stdout = completed.out
        self.stderr = completed.err
        return completed

    def run_reference(self, *args):
        """Run the sh installer from the same clone, keeping its streams apart."""
        completed = run_script(
            self.argv(self.repo / "scripts" / "install.sh", args, impl="sh"),
            cwd=self.tmp,
            env={
                "PI_CODING_AGENT_DIR": None,
                "CLAUDE_CONFIG_DIR": None,
                "HOME": str(self.home),
            },
            tmp=self.tmp,
        )
        self.ref_status = completed.code
        self.ref_stdout = completed.out
        self.ref_stderr = completed.err
        return completed

    def run_env(self, var, value, *args):
        """Run the installer once with one more variable in its environment."""
        return self.run(*args, env={var: value})

    def run_no_home(self, *args):
        """Run the installer once from an empty cwd without HOME."""
        return self.run(*args, no_home=True)

    def snapshot(self, directory):
        """Return one line per entry under a directory, in byte order."""
        directory = str(directory)
        entries = []
        for root, dirs, files in os.walk(directory, followlinks=False):
            for name in [*dirs, *files]:
                entries.append(os.path.join(root, name))
        entries.sort(key=lambda path: path.encode())
        lines = []
        for path in entries:
            rel = os.path.relpath(path, directory)
            if os.path.islink(path):
                lines.append(f"L {rel} -> {os.readlink(path)}")
            elif os.path.isdir(path):
                lines.append(f"D {rel}")
            else:
                lines.append(f"F {rel} {self.cksum(path)}")
        return "\n".join(lines)

    def normalize_report(self, directory, text):
        """Return the text with every occurrence of a directory read as <target>."""
        return text.replace(str(directory), "<target>")

    def check(self, label, expected, found):
        """Record one comparison; the case fails at teardown when any differs."""
        if str(expected) != str(found):
            self.problems.append(f"{label}: {expected} / {found}")


def harness_fixture(tmp_path, impl):
    """Build one harness and fail the case at teardown on any mismatch."""
    harness = InstallHarness(tmp_path, impl)
    yield harness
    if harness.problems:
        pytest.fail(
            f"install [{impl}] problems: " + "; ".join(harness.problems),
            pytrace=False,
        )


@pytest.fixture(params=["sh"])
def install(request, tmp_path):
    """Prepare one clone, target and home, and fail the case on any mismatch."""
    yield from harness_fixture(tmp_path, request.param)


@pytest.fixture
def install_pwsh(tmp_path):
    """Prepare the pwsh harness on one clone, target and home."""
    yield from harness_fixture(tmp_path, "pwsh")
