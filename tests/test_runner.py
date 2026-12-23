"""Tests for the subprocess runner the other cases drive."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from support.cli import run_script, script
from support.paths import ROOT


def write_probe(tmp_path, name, body):
    """Write one probe script into tmp_path and return its path."""
    path = tmp_path / f"{name}.py"
    path.write_text(body, encoding="utf-8")
    return path


def load_probe(path, monkeypatch, name=None):
    """Import one probe script under the module name the runner looks up."""
    name = path.stem if name is None else name
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def test_result_keeps_stdout_and_stderr_apart(run):
    result = run(
        [
            sys.executable,
            "-c",
            "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)",
        ]
    )

    assert result.code == 3, str(result)
    assert result.out.strip() == "out", str(result)
    assert result.err.strip() == "err", str(result)


def test_env_none_removes_the_variable(run, monkeypatch):
    monkeypatch.setenv("CI", "1")

    result = run(
        [
            sys.executable,
            "-c",
            "import os; print('present' if 'CI' in os.environ else 'absent')",
        ],
        env={"CI": None},
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == "absent", str(result)


def test_child_tempdir_stays_under_tmp_path(run, tmp_path, monkeypatch):
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(tmp_path / "inherited"))

    result = run(
        [sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"]
    )

    assert result.code == 0, str(result)
    assert Path(result.out.strip()) == tmp_path, str(result)


def test_default_cwd_is_the_repository_root(run, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = run(
        [sys.executable, "-c", "import os; print(os.path.realpath(os.getcwd()))"]
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == str(ROOT), str(result)


def test_a_hang_is_reported_with_its_argv(run, tmp_path):
    pidfile = tmp_path / "child.pid"
    argv = [
        sys.executable,
        "-c",
        "import os, pathlib, time; "
        f"pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid())); "
        "time.sleep(5)",
    ]

    with pytest.raises(AssertionError) as caught:
        run(argv, timeout=0.2)

    assert str(argv) in str(caught.value), str(caught.value)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pidfile.read_text()), 0)


def test_the_in_process_dispatch_runs_the_script_in_this_process(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_pid",
        "import os\n"
        "\n"
        "def main(argv):\n"
        "    print(os.getpid())\n"
        "    return 0\n",
    )
    load_probe(probe, monkeypatch)

    result = run_script(
        [sys.executable, str(probe), "one"],
        cwd=tmp_path,
        tmp=tmp_path,
        in_process=True,
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == str(os.getpid()), str(result)


def test_the_default_dispatch_spawns_the_script(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_spawned",
        "import os\n"
        "import sys\n"
        "\n"
        "def main(argv):\n"
        "    print(os.getpid())\n"
        "    return 0\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main(sys.argv[1:]))\n",
    )
    load_probe(probe, monkeypatch)

    result = run_script([sys.executable, str(probe), "one"], cwd=tmp_path, tmp=tmp_path)

    assert result.code == 0, str(result)
    assert result.out.strip() != str(os.getpid()), str(result)


def test_an_in_process_call_keeps_the_two_streams_apart(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_streams",
        "import sys\n"
        "\n"
        "def main(argv):\n"
        "    print('to stdout')\n"
        "    print('to stderr', file=sys.stderr)\n"
        "    return 0\n",
    )
    load_probe(probe, monkeypatch)

    result = run_script(
        [sys.executable, str(probe)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert result.out == "to stdout\n", str(result)
    assert result.err == "to stderr\n", str(result)


def test_an_in_process_dispatch_refuses_a_script_that_is_not_imported(tmp_path):
    path = tmp_path / "absent.py"
    argv = [sys.executable, str(path)]

    with pytest.raises(AssertionError) as caught:
        run_script(argv, cwd=tmp_path, tmp=tmp_path, in_process=True)

    assert str(path) in str(caught.value), str(caught.value)


def test_an_in_process_call_finds_the_script_by_a_relative_argv_path(tmp_path):
    write_probe(
        tmp_path,
        "probe_relative",
        "def main(argv):\n"
        "    print('the probe ran')\n"
        "    return 0\n",
    )
    script(tmp_path / "probe_relative.py")

    result = run_script(
        [sys.executable, "probe_relative.py"],
        cwd=tmp_path,
        tmp=tmp_path,
        in_process=True,
    )

    assert result.code == 0, str(result)
    assert result.out == "the probe ran\n", str(result)


def test_the_in_process_dispatch_finds_a_script_whose_name_a_package_took(
    tmp_path, monkeypatch
):
    probe = write_probe(
        tmp_path,
        "probe_taken",
        "def main(argv):\n"
        "    print('the probe ran')\n"
        "    return 0\n",
    )
    decoy = write_probe(
        tmp_path,
        "probe_decoy",
        "def main(argv):\n"
        "    print('the decoy ran')\n"
        "    return 0\n",
    )
    load_probe(decoy, monkeypatch)
    monkeypatch.setitem(sys.modules, probe.stem, sys.modules[decoy.stem])
    load_probe(probe, monkeypatch, name=f"{probe.stem}_script")

    result = run_script(
        [sys.executable, str(probe)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == "the probe ran", str(result)


def test_the_script_helper_imports_one_script_once_whatever_holds_its_name(
    tmp_path, monkeypatch
):
    probe = write_probe(
        tmp_path,
        "probe_once",
        "def main(argv):\n"
        "    print('the probe ran')\n"
        "    return 0\n",
    )
    decoy = write_probe(
        tmp_path,
        "probe_once_decoy",
        "def main(argv):\n"
        "    print('the decoy ran')\n"
        "    return 0\n",
    )
    load_probe(decoy, monkeypatch)
    monkeypatch.setitem(sys.modules, probe.stem, sys.modules[decoy.stem])

    first = script(probe)
    second = script(probe)

    assert second is first
    assert Path(first.__file__).resolve() == probe.resolve()


def test_a_script_that_raises_at_import_leaves_no_module_behind(tmp_path):
    probe = write_probe(
        tmp_path,
        "probe_broken",
        "raise RuntimeError('the probe cannot load')\n",
    )

    with pytest.raises(RuntimeError, match="the probe cannot load"):
        script(probe)

    resolved = probe.resolve()
    left = []
    for name, module in list(sys.modules.items()):
        path = getattr(module, "__file__", None)
        if path is not None and Path(path).resolve() == resolved:
            left.append(name)
    assert left == [], f"modules left behind: {left}"


def test_a_script_whose_sibling_has_its_name_taken_imports_the_sibling(
    tmp_path, monkeypatch
):
    core = write_probe(tmp_path, "web_core", "VALUE = 7\n")
    main = write_probe(
        tmp_path,
        "web_main",
        "from web_core import VALUE\n"
        "\n"
        "def main(argv):\n"
        "    print(VALUE)\n"
        "    return 0\n",
    )
    decoy = write_probe(tmp_path, "web_decoy", "OTHER = 1\n")
    load_probe(decoy, monkeypatch, name="web_core")
    script(core)

    script(main)
    result = run_script(
        [sys.executable, str(main)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert result.out == "7\n", str(result)


def test_the_import_of_a_script_restores_the_names_it_shadowed(tmp_path, monkeypatch):
    core = write_probe(tmp_path, "web_core", "VALUE = 7\n")
    main = write_probe(
        tmp_path,
        "web_main",
        "from web_core import VALUE\n"
        "\n"
        "def main(argv):\n"
        "    print(VALUE)\n"
        "    return 0\n",
    )
    decoy = write_probe(tmp_path, "web_decoy", "OTHER = 1\n")
    poison = load_probe(decoy, monkeypatch, name="web_core")
    script(core)
    assert "web_main" not in sys.modules

    script(main)

    assert sys.modules["web_core"] is poison, str(sys.modules["web_core"])
    assert "web_main" not in sys.modules


def test_a_script_imports_the_sibling_of_its_own_directory(tmp_path):
    first = tmp_path / "dirA"
    second = tmp_path / "dirB"
    first.mkdir()
    second.mkdir()
    write_probe(first, "core", "VALUE = 1\n")
    write_probe(second, "core", "VALUE = 2\n")
    main = write_probe(
        second,
        "main",
        "from core import VALUE\n"
        "\n"
        "def main(argv):\n"
        "    print(VALUE)\n"
        "    return 0\n",
    )
    script(first / "core.py")
    script(main)

    result = run_script(
        [sys.executable, str(main)], cwd=second, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert result.out == "2\n", str(result)


def test_the_code_of_an_in_process_call_is_the_one_main_names(tmp_path, monkeypatch):
    probes = {}
    for name, body in (
        ("probe_returns", "def main(argv):\n    return 7\n"),
        ("probe_exits_int", "def main(argv):\n    raise SystemExit(3)\n"),
        (
            "probe_exits_message",
            "def main(argv):\n    raise SystemExit('boom')\n",
        ),
    ):
        path = write_probe(tmp_path, name, body)
        load_probe(path, monkeypatch)
        probes[name] = path

    def code_of(name):
        return run_script(
            [sys.executable, str(probes[name])],
            cwd=tmp_path,
            tmp=tmp_path,
            in_process=True,
        )

    returned = code_of("probe_returns")
    assert returned.code == 7, str(returned)

    exited = code_of("probe_exits_int")
    assert exited.code == 3, str(exited)

    messaged = code_of("probe_exits_message")
    assert messaged.code == 1, str(messaged)
    assert "boom" in messaged.err, str(messaged)


def test_an_in_process_call_extends_and_removes_the_environment_for_the_call_only(
    tmp_path, monkeypatch
):
    probe = write_probe(
        tmp_path,
        "probe_env",
        "import os\n"
        "\n"
        "def main(argv):\n"
        "    print(os.environ.get('PROBE'))\n"
        "    return 0\n",
    )
    load_probe(probe, monkeypatch)
    argv = [sys.executable, str(probe)]
    before = dict(os.environ)

    extended = run_script(
        argv, cwd=tmp_path, env={"PROBE": "x"}, tmp=tmp_path, in_process=True
    )

    assert extended.out.strip() == "x", str(extended)
    assert dict(os.environ) == before

    removed = run_script(
        argv, cwd=tmp_path, env={"PROBE": None}, tmp=tmp_path, in_process=True
    )

    assert removed.out.strip() == "None", str(removed)
    assert dict(os.environ) == before


def test_an_in_process_call_runs_in_the_requested_directory_and_returns(
    tmp_path, monkeypatch
):
    probe = write_probe(
        tmp_path,
        "probe_cwd",
        "import os\n"
        "\n"
        "def main(argv):\n"
        "    print(os.getcwd())\n"
        "    return 0\n",
    )
    load_probe(probe, monkeypatch)
    before = os.getcwd()

    result = run_script(
        [sys.executable, str(probe)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert Path(result.out.strip()).resolve() == tmp_path.resolve(), str(result)
    assert os.getcwd() == before


def test_an_in_process_call_past_its_timeout_names_its_argv(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_sleep",
        "import time\n"
        "\n"
        "def main(argv):\n"
        "    time.sleep(5)\n"
        "    return 0\n",
    )
    load_probe(probe, monkeypatch)
    argv = [sys.executable, str(probe)]

    with pytest.raises(AssertionError) as caught:
        run_script(argv, cwd=tmp_path, tmp=tmp_path, timeout=0.2, in_process=True)

    assert str(argv) in str(caught.value), str(caught.value)


def test_the_environment_and_the_directory_survive_an_in_process_call_that_exits(
    tmp_path, monkeypatch
):
    probe = write_probe(
        tmp_path,
        "probe_exits_cleanly",
        "def main(argv):\n"
        "    raise SystemExit(2)\n",
    )
    load_probe(probe, monkeypatch)
    before_environ = dict(os.environ)
    before_cwd = os.getcwd()
    before_handler = signal.getsignal(signal.SIGALRM)

    result = run_script(
        [sys.executable, str(probe)],
        cwd=tmp_path,
        env={"PROBE": "gone"},
        tmp=tmp_path,
        in_process=True,
    )

    assert result.code == 2, str(result)
    assert dict(os.environ) == before_environ
    assert os.getcwd() == before_cwd
    assert signal.getsignal(signal.SIGALRM) is before_handler


def test_the_argv_and_the_cached_temp_dir_survive_an_exit_and_a_timeout(tmp_path, monkeypatch):
    exiting = write_probe(
        tmp_path,
        "probe_tempdir_then_exit",
        "import tempfile\n"
        "\n"
        "def main(argv):\n"
        "    print(tempfile.gettempdir())\n"
        "    raise SystemExit(2)\n",
    )
    sleeping = write_probe(
        tmp_path,
        "probe_tempdir_then_sleep",
        "import tempfile\n"
        "import time\n"
        "\n"
        "def main(argv):\n"
        "    print(tempfile.gettempdir())\n"
        "    time.sleep(5)\n"
        "    return 0\n",
    )
    script(exiting)
    script(sleeping)
    warm = tmp_path / "warm"
    warm.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(warm))
    before_argv = list(sys.argv)
    before_tempdir = tempfile.tempdir

    exited = run_script(
        [sys.executable, str(exiting)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert exited.code == 2, str(exited)
    assert exited.out.strip() == str(tmp_path), str(exited)
    assert sys.argv == before_argv
    assert tempfile.tempdir == before_tempdir

    with pytest.raises(AssertionError) as caught:
        run_script(
            [sys.executable, str(sleeping)],
            cwd=tmp_path,
            tmp=tmp_path,
            timeout=0.2,
            in_process=True,
        )

    assert "timed out" in str(caught.value), str(caught.value)
    assert sys.argv == before_argv
    assert tempfile.tempdir == before_tempdir


def test_both_dispatches_return_the_same_result_for_the_same_argv(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_parity",
        "import sys\n"
        "\n"
        "def main(argv):\n"
        "    print('to stdout')\n"
        "    print('to stderr', file=sys.stderr)\n"
        "    return 4\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main(sys.argv[1:]))\n",
    )
    load_probe(probe, monkeypatch)
    argv = [sys.executable, str(probe), "one"]

    spawned = run_script(argv, cwd=tmp_path, tmp=tmp_path)
    dispatched = run_script(argv, cwd=tmp_path, tmp=tmp_path, in_process=True)

    assert spawned == dispatched, f"{spawned}\n{dispatched}"


def test_an_in_process_call_reports_the_temp_dir_it_was_given(tmp_path, monkeypatch):
    probe = write_probe(
        tmp_path,
        "probe_tempdir",
        "import tempfile\n"
        "\n"
        "def main(argv):\n"
        "    print(tempfile.gettempdir())\n"
        "    return 0\n",
    )
    script(probe)
    warm = tmp_path / "warm"
    warm.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(warm))

    result = run_script(
        [sys.executable, str(probe)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert result.out.strip() == str(tmp_path), str(result)


def test_the_cached_temp_dir_of_the_process_survives_an_in_process_call(tmp_path):
    probe = write_probe(
        tmp_path,
        "probe_tempdir_kept",
        "import tempfile\n"
        "\n"
        "def main(argv):\n"
        "    tempfile.gettempdir()\n"
        "    return 0\n",
    )
    script(probe)
    before = tempfile.gettempdir()

    run_script(
        [sys.executable, str(probe)], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert tempfile.gettempdir() == before


def test_an_in_process_call_sees_the_script_as_its_argv0(tmp_path):
    probe = write_probe(
        tmp_path,
        "probe_argv",
        "import json\n"
        "import sys\n"
        "\n"
        "def main(argv):\n"
        "    print(json.dumps(sys.argv))\n"
        "    return 0\n",
    )
    script(probe)

    result = run_script(
        [sys.executable, str(probe), "one"], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert json.loads(result.out) == [str(probe), "one"], str(result)


def test_both_dispatches_reject_an_unknown_flag_with_the_same_result(tmp_path):
    probe = write_probe(
        tmp_path,
        "probe_argparse",
        "import argparse\n"
        "\n"
        "def main(argv):\n"
        "    parser = argparse.ArgumentParser()\n"
        "    parser.add_argument('--known')\n"
        "    print(parser.parse_args(argv))\n"
        "    return 0\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    import sys\n"
        "    sys.exit(main(sys.argv[1:]))\n",
    )
    script(probe)
    argv = [sys.executable, str(probe), "--nope"]

    spawned = run_script(argv, cwd=tmp_path, tmp=tmp_path)
    dispatched = run_script(argv, cwd=tmp_path, tmp=tmp_path, in_process=True)

    assert spawned.code == 2, str(spawned)
    assert dispatched == spawned, f"{spawned}\n{dispatched}"


def test_the_argv_of_the_runner_survives_an_in_process_call(tmp_path):
    probe = write_probe(
        tmp_path,
        "probe_argv_kept",
        "import sys\n"
        "\n"
        "def main(argv):\n"
        "    print(len(sys.argv))\n"
        "    return 0\n",
    )
    script(probe)
    before = list(sys.argv)

    result = run_script(
        [sys.executable, str(probe), "one"], cwd=tmp_path, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert sys.argv == before


def test_no_bytecode_is_written_under_the_tree(run, monkeypatch):
    monkeypatch.delenv("PYTHONDONTWRITEBYTECODE", raising=False)

    result = run([sys.executable, "-c", "import sys; print(sys.dont_write_bytecode)"])

    assert result.code == 0, str(result)
    assert result.out.strip() == "True", str(result)


def test_the_cli_of_the_code_review_area_runs_inside_this_process(tmp_path, monkeypatch):
    cli = ROOT / "skills" / "coding" / "pablo-code-review" / "scripts" / "code_review.py"
    script(cli)
    spawned = []
    original = subprocess.run

    def spy(argv, *args, **kwargs):
        spawned.append([str(part) for part in argv])
        return original(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)

    result = run_script(
        [sys.executable, str(cli), "--help"], cwd=ROOT, tmp=tmp_path, in_process=True
    )

    assert result.code == 0, str(result)
    assert spawned == [], f"spawned {len(spawned)} times: {spawned}"
