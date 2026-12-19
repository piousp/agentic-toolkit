"""Cases for skills/pi-tooling/find-pi-session/scripts/find_pi_session.py."""

import sys
from pathlib import Path
from uuid import uuid4

from support.paths import ROOT

SCRIPT = str(ROOT / "skills" / "pi-tooling" / "find-pi-session" / "scripts" / "find_pi_session.py")


def test_resolves_without_creating(run, tmp_path):
    """find-pi-session resolves without creating"""
    result = run(
        [sys.executable, SCRIPT],
        env={
            "PI_SESSION_ID": "fixture",
            "PI_SESSION_FILE": str(tmp_path / "s.jsonl"),
        },
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == str(tmp_path / "s.files"), str(result)
    assert not (tmp_path / "s.files").exists(), str(result)


def test_handles_ephemeral_sessions(run):
    """find-pi-session handles ephemeral sessions"""
    session_id = uuid4().hex
    result = run(
        [sys.executable, SCRIPT],
        env={"PI_SESSION_ID": session_id, "PI_SESSION_FILE": None},
    )

    assert result.code == 0, str(result)
    ephemeral = Path("/tmp/pi/session") / session_id
    assert result.out.strip() == str(ephemeral), str(result)
    assert not ephemeral.exists(), str(result)


def test_creates_on_request(run, tmp_path):
    """find-pi-session creates on request"""
    result = run(
        [sys.executable, SCRIPT, "--create"],
        env={
            "PI_SESSION_ID": "fixture",
            "PI_SESSION_FILE": str(tmp_path / "s.jsonl"),
        },
    )

    assert result.code == 0, str(result)
    assert (tmp_path / "s.files").is_dir(), str(result)


def test_exits_2_outside_pi(run):
    """find-pi-session exits 2 outside pi"""
    result = run(
        [sys.executable, SCRIPT],
        env={"PI_SESSION_ID": None, "PI_SESSION_FILE": None},
    )

    assert result.code == 2, str(result)
