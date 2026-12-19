"""Cases for scripts/install.ps1, moved from tests/test_install.sh."""

import os
import shutil

import pytest

from test_install_sh import (
    bytes_equal,
    check_unreadable_source,
    command_output,
    contains,
    count_lines,
    count_matching,
    count_regex,
    drop_last_line,
    drop_manifest,
    first_line,
    has_exact_line,
    has_line,
    listing,
    sorted_lines,
    tail_line,
    text_of,
)

pytestmark = pytest.mark.pwsh


def test_t42_usage_errors_exit_2(install_pwsh):
    """T42 usage errors exit 2"""
    install_pwsh.run("--bogus", "--target", install_pwsh.t)
    install_pwsh.check("unknown flag exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "unknown flag is named on stderr", "yes", contains(install_pwsh.stderr, "--bogus")
    )
    install_pwsh.run("--harness", "vim", "--target", install_pwsh.t)
    install_pwsh.check("bad harness exits 2", "2", install_pwsh.status)
    install_pwsh.run("--lang", "fr", "--target", install_pwsh.t)
    install_pwsh.check("bad lang exits 2", "2", install_pwsh.status)
    install_pwsh.run("--target")
    install_pwsh.check("target without a value exits 2", "2", install_pwsh.status)
    install_pwsh.run("--target", "")
    install_pwsh.check("empty target exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "empty target is named on stderr", "yes", contains(install_pwsh.stderr, "--target")
    )
    install_pwsh.check(
        "empty target leaves home empty", "", install_pwsh.snapshot(install_pwsh.home)
    )
    install_pwsh.check(
        "rejected inputs leave the target empty", "", install_pwsh.snapshot(install_pwsh.t)
    )


def test_t43_a_clean_install_equals_install_sh_copy(install_pwsh):
    """T43 a clean install equals install.sh --copy"""
    ref = install_pwsh.tmp / "target-sh"
    ref.mkdir()
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.run_reference("--harness", "pi", "--copy", "--target", ref)
    install_pwsh.check("ps1 clean install exits 0", "0", install_pwsh.status)
    install_pwsh.check("reference clean install exits 0", "0", install_pwsh.ref_status)
    install_pwsh.check(
        "snapshots are equal", install_pwsh.snapshot(ref), install_pwsh.snapshot(install_pwsh.t)
    )
    install_pwsh.check(
        "manifests are byte-equal",
        "yes",
        bytes_equal(install_pwsh.manifest(ref), install_pwsh.manifest().read_bytes()),
    )
    install_pwsh.check(
        "reports are equal once the target is normalized",
        install_pwsh.normalize_report(ref, install_pwsh.ref_stdout),
        install_pwsh.normalize_report(install_pwsh.t, install_pwsh.stdout),
    )
    install_pwsh.check(
        "the summary is the copy-mode summary",
        "install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; "
        "harness pi, mode copy, lang en, target <target>",
        tail_line(install_pwsh.normalize_report(install_pwsh.t, install_pwsh.stdout)),
    )
    shutil.rmtree(install_pwsh.t)
    shutil.rmtree(ref)
    install_pwsh.t.mkdir()
    ref.mkdir()
    install_pwsh.run("--harness", "claude", "--lang", "es", "--copy", "--target", install_pwsh.t)
    install_pwsh.run_reference("--harness", "claude", "--lang", "es", "--copy", "--target", ref)
    install_pwsh.check(
        "claude es install exits alike", str(install_pwsh.ref_status), str(install_pwsh.status)
    )
    install_pwsh.check(
        "claude es snapshots are equal",
        install_pwsh.snapshot(ref),
        install_pwsh.snapshot(install_pwsh.t),
    )
    install_pwsh.check(
        "claude es reports are equal",
        install_pwsh.normalize_report(ref, install_pwsh.ref_stdout),
        install_pwsh.normalize_report(install_pwsh.t, install_pwsh.stdout),
    )


def test_t44_a_reinstall_changes_nothing(install_pwsh):
    """T44 a reinstall changes nothing"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    before = install_pwsh.snapshot(install_pwsh.t)
    manifest_before = text_of(install_pwsh.manifest())
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("reinstall exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "reinstall leaves the snapshot identical", before, install_pwsh.snapshot(install_pwsh.t)
    )
    install_pwsh.check(
        "reinstall leaves the manifest identical", manifest_before, text_of(install_pwsh.manifest())
    )
    install_pwsh.check(
        "reinstall reports only unchanged objects",
        "13",
        count_lines(install_pwsh.stdout, "unchanged: "),
    )
    install_pwsh.check(
        "reinstall summary",
        "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )


def test_t44b_the_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record(install_pwsh):
    """T44b the manifest stays in byte order after a reinstall recreates a record"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    (install_pwsh.t / "agents" / "demo-agent" / "AGENT.md").unlink()
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("reinstall after a removal exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "reinstall recreates the removed file",
        "install: 1 create, 0 update, 12 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )
    fresh = install_pwsh.tmp / "fresh"
    fresh.mkdir()
    install_pwsh.run("--harness", "pi", "--copy", "--target", fresh)
    install_pwsh.check(
        "manifest bytes equal those of a fresh install",
        "yes",
        bytes_equal(install_pwsh.manifest(fresh), install_pwsh.manifest().read_bytes()),
    )


def test_t45_an_uninstall_restores_the_clean_target(install_pwsh):
    """T45 an uninstall restores the clean target"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall exits 0", "0", install_pwsh.status)
    install_pwsh.check("uninstall leaves the target empty", "", install_pwsh.snapshot(install_pwsh.t))
    install_pwsh.check(
        "uninstall summary",
        f"uninstall: 13 remove, 0 absent, 0 keep; target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )
    install_pwsh.check(
        "uninstall reports 13 removals", "13", count_lines(install_pwsh.stdout, "remove: ")
    )
    install_pwsh.check(
        "uninstall removes in reverse byte order",
        "remove: skills/demo-skill/SKILL.md",
        first_line(install_pwsh.stdout, "remove: "),
    )


def test_t46_a_second_uninstall_is_a_no_op(install_pwsh):
    """T46 a second uninstall is a no-op"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("second uninstall exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "second uninstall reports nothing to uninstall",
        f"uninstall: nothing to uninstall; target {install_pwsh.t}",
        command_output(install_pwsh.stdout),
    )
    install_pwsh.check(
        "second uninstall leaves the target empty", "", install_pwsh.snapshot(install_pwsh.t)
    )
    shutil.rmtree(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall on a missing target exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "uninstall on a missing target does not create it",
        "no",
        "yes" if install_pwsh.t.exists() else "no",
    )


def test_t47_a_dry_run_writes_nothing(install_pwsh):
    """T47 a dry run writes nothing"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t, "--dry-run")
    install_pwsh.check("dry run exits 0", "0", install_pwsh.status)
    install_pwsh.check("dry run leaves the target empty", "", install_pwsh.snapshot(install_pwsh.t))
    install_pwsh.check(
        "dry run summary",
        "dry run install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written",
        tail_line(install_pwsh.stdout),
    )
    dry = drop_last_line(install_pwsh.stdout)
    real = install_pwsh.tmp / "real"
    real.mkdir()
    install_pwsh.run("--harness", "pi", "--copy", "--target", real)
    install_pwsh.check(
        "dry run action lines equal the real run's", drop_last_line(install_pwsh.stdout), dry
    )
    shutil.rmtree(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t, "--dry-run")
    install_pwsh.check("dry run on a missing target exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "dry run does not create the target",
        "no",
        "yes" if install_pwsh.t.exists() else "no",
    )
    install_pwsh.check(
        "dry run does not announce a created target",
        "no",
        contains(install_pwsh.stdout, "target created"),
    )
    installed = install_pwsh.snapshot(real)
    install_pwsh.run("--harness", "pi", "--target", real, "--uninstall", "--dry-run")
    install_pwsh.check("dry-run uninstall exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "dry-run uninstall leaves the target as installed", installed, install_pwsh.snapshot(real)
    )
    install_pwsh.check(
        "dry-run uninstall summary",
        "dry run uninstall: 13 remove, 0 absent, 0 keep; nothing written",
        tail_line(install_pwsh.stdout),
    )
    dry_uninstall = drop_last_line(install_pwsh.stdout)
    install_pwsh.run("--harness", "pi", "--target", real, "--uninstall")
    install_pwsh.check(
        "dry-run uninstall action lines equal the real run's",
        drop_last_line(install_pwsh.stdout),
        dry_uninstall,
    )


def test_t48_two_full_cycles_give_the_same_result(install_pwsh):
    """T48 two full cycles give the same result"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("first install exits 0", "0", install_pwsh.status)
    first_install = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("first uninstall exits 0", "0", install_pwsh.status)
    first_uninstall = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("second install exits 0", "0", install_pwsh.status)
    second_install = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("second uninstall exits 0", "0", install_pwsh.status)
    second_uninstall = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.check("both installs give the same snapshot", first_install, second_install)
    install_pwsh.check("first uninstall leaves the target empty", "", first_uninstall)
    install_pwsh.check("second uninstall leaves the target empty", "", second_uninstall)


def test_t49_a_foreign_file_is_never_overwritten(install_pwsh):
    """T49 a foreign file is never overwritten"""
    (install_pwsh.t / "AGENTS.md").write_text("mine", encoding="utf-8")
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("foreign file exits 1", "1", install_pwsh.status)
    install_pwsh.check("foreign file bytes unchanged", "mine", text_of(install_pwsh.t / "AGENTS.md"))
    install_pwsh.check(
        "foreign file is reported skipped",
        "yes",
        has_exact_line(install_pwsh.stdout, "skip: AGENTS.md (not installed by this installer)"),
    )
    install_pwsh.check(
        "foreign file is not recorded",
        "0",
        count_regex(text_of(install_pwsh.manifest()), r"^file.AGENTS.md."),
    )
    install_pwsh.check(
        "summary counts the skipped file",
        "install: 12 create, 0 update, 0 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall beside a foreign file exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "foreign file is the only thing left",
        f"F AGENTS.md {install_pwsh.cksum(install_pwsh.t / 'AGENTS.md')}",
        install_pwsh.snapshot(install_pwsh.t),
    )


def test_t49b_an_identical_foreign_file_is_present_not_managed(install_pwsh):
    """T49b an identical foreign file is present, not managed"""
    shutil.copy(
        install_pwsh.repo / "harness" / "PROMPT.md", install_pwsh.t / "AGENTS.md"
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("identical foreign file exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "identical foreign file is reported present",
        "yes",
        has_exact_line(install_pwsh.stdout, "present: AGENTS.md (not managed)"),
    )
    install_pwsh.check(
        "identical foreign file is not recorded",
        "0",
        count_regex(text_of(install_pwsh.manifest()), r"^file.AGENTS.md."),
    )
    install_pwsh.check(
        "summary counts the present file",
        "install: 12 create, 0 update, 0 unchanged, 1 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall beside the unmanaged file exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "uninstall leaves the identical file",
        f"F AGENTS.md {install_pwsh.cksum(install_pwsh.repo / 'harness' / 'PROMPT.md')}",
        install_pwsh.snapshot(install_pwsh.t),
    )


def test_t49c_a_foreign_agent_directory_is_skipped_whole(install_pwsh):
    """T49c a foreign agent directory is skipped whole"""
    foreign = install_pwsh.t / "agents" / "demo-agent"
    foreign.mkdir(parents=True)
    (foreign / "AGENT.md").write_text("theirs", encoding="utf-8")
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("foreign agent directory exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "foreign agent file bytes unchanged", "theirs", text_of(foreign / "AGENT.md")
    )
    install_pwsh.check(
        "foreign agent directory is reported skipped",
        "yes",
        has_exact_line(
            install_pwsh.stdout,
            "skip: agents/demo-agent (not installed by this installer)",
        ),
    )
    install_pwsh.check(
        "children of the skipped directory print no line",
        "1",
        count_regex(install_pwsh.stdout, r"^[a-z]*: agents/demo-agent"),
    )
    install_pwsh.check(
        "other agent is still copied",
        "yes",
        "yes" if (install_pwsh.t / "agents" / "other-agent" / "AGENT.md").is_file() else "no",
    )
    install_pwsh.check(
        "summary counts the existing container as present and one skip",
        "install: 8 create, 0 update, 0 unchanged, 1 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )


def test_t50_uninstall_keeps_a_modified_copy(install_pwsh):
    """T50 uninstall keeps a modified copy"""
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    copy = install_pwsh.t / "agents" / "demo-agent" / "AGENT.md"
    with open(copy, "a", encoding="utf-8") as handle:
        handle.write("local edit\n")
    edited = install_pwsh.cksum(copy)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall with a modified copy exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "modified copy is reported kept",
        "yes",
        has_exact_line(
            install_pwsh.stdout, "keep: agents/demo-agent/AGENT.md (modified since install)"
        ),
    )
    install_pwsh.check(
        "its directory is reported kept",
        "yes",
        has_exact_line(install_pwsh.stdout, "keep: agents/demo-agent (not empty)"),
    )
    install_pwsh.check("modified copy bytes unchanged", edited, install_pwsh.cksum(copy))
    install_pwsh.check(
        "only the modified copy and its ancestors are left",
        "D agents\nD agents/demo-agent\nF agents/demo-agent/AGENT.md " + edited,
        install_pwsh.snapshot(install_pwsh.t),
    )


def test_t50b_a_reinstall_never_overwrites_a_modified_copy(install_pwsh):
    """T50b a reinstall never overwrites a modified copy"""
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    with open(
        install_pwsh.t / "agents" / "demo-agent" / "AGENT.md", "a", encoding="utf-8"
    ) as handle:
        handle.write("local edit\n")
    before = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("reinstall beside a modified copy exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "modified copy is reported skipped",
        "yes",
        has_exact_line(
            install_pwsh.stdout, "skip: agents/demo-agent/AGENT.md (modified since install)"
        ),
    )
    install_pwsh.check(
        "reinstall leaves the snapshot identical", before, install_pwsh.snapshot(install_pwsh.t)
    )
    install_pwsh.check(
        "summary counts the skipped copy",
        "install: 0 create, 0 update, 12 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )


def test_t51_claude_falls_back_to_home_claude(install_pwsh):
    """T51 claude falls back to HOME/.claude"""
    home = install_pwsh.home
    install_pwsh.run("--harness", "claude")
    install_pwsh.check("unset variable install exits 0", "0", install_pwsh.status)
    prompt = home / ".claude" / "CLAUDE.md"
    install_pwsh.check(
        "prompt lands under HOME/.claude as a regular file",
        "yes",
        "yes" if prompt.is_file() and not prompt.is_symlink() else "no",
    )
    install_pwsh.check(
        "no seed file is written",
        "",
        listing(home / ".claude", ("settings.json", "mcp.json")),
    )
    shutil.rmtree(home / ".claude")
    install_pwsh.run_env("CLAUDE_CONFIG_DIR", "", "--harness", "claude")
    install_pwsh.check("empty variable install exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "empty variable counts as unset", "yes", "yes" if prompt.is_file() else "no"
    )


def test_t52_a_manifest_with_link_records_is_refused(install_pwsh):
    """T52 a manifest with link records is refused"""
    install_pwsh.run_reference("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("reference link install exits 0", "0", install_pwsh.ref_status)
    before = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall with link records exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "uninstall with link records leaves the target unchanged",
        before,
        install_pwsh.snapshot(install_pwsh.t),
    )
    install_pwsh.check(
        "uninstall with link records writes nothing to stdout", "", command_output(install_pwsh.stdout)
    )
    install_pwsh.check(
        "uninstall with link records names the manifest",
        "yes",
        contains(install_pwsh.stderr, "link records"),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("install with link records exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "install with link records leaves the target unchanged",
        before,
        install_pwsh.snapshot(install_pwsh.t),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall", "--dry-run")
    install_pwsh.check("dry-run uninstall with link records exits 2", "2", install_pwsh.status)


def test_t53_an_unreadable_manifest_exits_2_with_nothing_written(install_pwsh):
    """T53 an unreadable manifest exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("seed install exits 0", "0", install_pwsh.status)
    before = install_pwsh.snapshot(install_pwsh.t)
    os.chmod(install_pwsh.manifest(), 0o000)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    install_pwsh.check("install with an unreadable manifest exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "install with an unreadable manifest names the error",
        "yes",
        has_line(install_pwsh.stderr, "install: error: "),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall with an unreadable manifest exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "uninstall with an unreadable manifest names the error",
        "yes",
        has_line(install_pwsh.stderr, "install: error: "),
    )
    os.chmod(install_pwsh.manifest(), 0o644)
    install_pwsh.check(
        "an unreadable manifest leaves the target unchanged",
        before,
        install_pwsh.snapshot(install_pwsh.t),
    )


def test_t53b_an_unreadable_source_directory_exits_2_with_nothing_written(install_pwsh):
    """T53b an unreadable source directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    skills = install_pwsh.repo / "skills"
    os.chmod(skills, 0o000)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t)
    os.chmod(skills, 0o755)
    install_pwsh.check("an unreadable source directory exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "an unreadable source directory names the error",
        "yes",
        has_line(install_pwsh.stderr, "install: error: "),
    )
    install_pwsh.check(
        "an unreadable source directory writes nothing", "", install_pwsh.snapshot(install_pwsh.t)
    )


def test_t54_manifest_dests_differing_only_by_case_are_distinct(install_pwsh):
    """T54 manifest dests differing only by case are distinct"""
    install_pwsh.manifest().write_text(
        "# agentic-toolkit manifest v1\ndir\tskills/Foo\t-\ndir\tskills/foo\t-\n",
        encoding="utf-8",
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall", "--dry-run")
    install_pwsh.check("case-distinct dests exit 0", "0", install_pwsh.status)
    install_pwsh.check(
        "case-distinct dests are both reported",
        "absent: skills/Foo\nabsent: skills/foo",
        sorted_lines(install_pwsh.stdout, "absent: "),
    )
    install_pwsh.check(
        "case-distinct dests report two absents",
        "yes",
        contains(install_pwsh.stdout, "0 remove, 2 absent, 0 keep"),
    )


def test_t55_nothing_is_followed_through_a_symlinked_directory(install_pwsh):
    """T55 nothing is followed through a symlinked directory"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    moved = install_pwsh.tmp / "moved"
    shutil.move(str(install_pwsh.t / "agents" / "demo-agent"), str(moved))
    os.symlink(moved, install_pwsh.t / "agents" / "demo-agent")
    moved_snapshot = install_pwsh.snapshot(moved)
    sources = install_pwsh.snapshot(install_pwsh.repo)
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall beside a symlinked directory exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "uninstall keeps the link and every record below it",
        "4",
        count_regex(
            install_pwsh.stdout, r"^keep: agents/demo-agent.* \(modified since install\)$"
        ),
    )
    install_pwsh.check(
        "uninstall leaves the symlink in place",
        "yes",
        "yes" if os.path.islink(install_pwsh.t / "agents" / "demo-agent") else "no",
    )
    install_pwsh.check(
        "uninstall leaves the moved copy untouched", moved_snapshot, install_pwsh.snapshot(moved)
    )
    install_pwsh.check(
        "uninstall leaves the sources untouched", sources, install_pwsh.snapshot(install_pwsh.repo)
    )


def test_t55c_install_never_writes_through_a_symlinked_container(install_pwsh):
    """T55c install never writes through a symlinked container"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    shutil.rmtree(install_pwsh.t / "agents")
    foreign = install_pwsh.tmp / "foreign"
    foreign.mkdir()
    os.symlink(foreign, install_pwsh.t / "agents")
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check(
        "install beside a recorded container replaced by a symlink exits 1",
        "1",
        install_pwsh.status,
    )
    install_pwsh.check(
        "the replaced container is reported skipped",
        "skip: agents (modified since install)",
        sorted_lines(install_pwsh.stdout, "skip: "),
    )
    install_pwsh.check("nothing is written through the symlink", "", install_pwsh.snapshot(foreign))
    install_pwsh.check(
        "summary counts the skipped container",
        "install: 0 create, 0 update, 6 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )


def test_t55d_a_file_replacing_a_copied_directory_drops_the_records_below_it(install_pwsh):
    """T55d a file replacing a copied directory drops the records below it"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    shutil.rmtree(install_pwsh.t / "agents" / "demo-agent" / "references")
    source = install_pwsh.repo / "agents" / "demo" / "demo-agent" / "references"
    shutil.rmtree(source)
    source.write_text("now a file\n", encoding="utf-8")
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("reinstall with a file where a directory was exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "the new file is recorded",
        "1",
        count_regex(text_of(install_pwsh.manifest()), r"^file.agents/demo-agent/references."),
    )
    install_pwsh.check(
        "no record is left below the new file",
        "0",
        count_regex(text_of(install_pwsh.manifest()), r"^[a-z]*.agents/demo-agent/references/"),
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "uninstall leaves no absent record", "0", count_lines(install_pwsh.stdout, "absent: ")
    )
    install_pwsh.check(
        "uninstall leaves the target empty", "", install_pwsh.snapshot(install_pwsh.t)
    )


def test_t56_a_directory_replaced_by_a_file_is_skipped_with_its_children(install_pwsh):
    """T56 a directory replaced by a file is skipped with its children"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    references = install_pwsh.t / "agents" / "demo-agent" / "references"
    shutil.rmtree(references)
    references.write_text("mine", encoding="utf-8")
    before = install_pwsh.snapshot(install_pwsh.t)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t, "--dry-run")
    install_pwsh.check("dry run beside a replaced directory exits 1", "1", install_pwsh.status)
    dry = drop_last_line(install_pwsh.stdout)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("install beside a replaced directory exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "dry run action lines equal the real run's", drop_last_line(install_pwsh.stdout), dry
    )
    install_pwsh.check(
        "the replaced directory is reported skipped",
        "yes",
        has_exact_line(
            install_pwsh.stdout, "skip: agents/demo-agent/references (modified since install)"
        ),
    )
    install_pwsh.check(
        "children of the skipped directory print no line",
        "0",
        count_regex(install_pwsh.stdout, r"^[a-z]*: agents/demo-agent/references/"),
    )
    install_pwsh.check(
        "summary counts one skip",
        "install: 0 create, 0 update, 11 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install_pwsh.t}",
        tail_line(install_pwsh.stdout),
    )
    install_pwsh.check(
        "install writes nothing beyond the user's file", before, install_pwsh.snapshot(install_pwsh.t)
    )
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall beside a replaced directory exits 1", "1", install_pwsh.status)
    install_pwsh.check("uninstall keeps the user's file", "mine", text_of(references))
    install_pwsh.check(
        "uninstall reports the user's file kept",
        "yes",
        has_exact_line(
            install_pwsh.stdout, "keep: agents/demo-agent/references (modified since install)"
        ),
    )


def test_t56b_a_directory_replaced_by_a_symlink_is_skipped_with_its_children(install_pwsh):
    """T56b a directory replaced by a symlink is skipped with its children"""
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    moved = install_pwsh.tmp / "moved"
    shutil.move(str(install_pwsh.t / "agents" / "demo-agent"), str(moved))
    os.symlink(moved, install_pwsh.t / "agents" / "demo-agent")
    moved_snapshot = install_pwsh.snapshot(moved)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t, "--dry-run")
    install_pwsh.check("dry run beside a symlinked directory exits 1", "1", install_pwsh.status)
    dry = drop_last_line(install_pwsh.stdout)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("install beside a symlinked directory exits 1", "1", install_pwsh.status)
    install_pwsh.check(
        "dry run action lines equal the real run's", drop_last_line(install_pwsh.stdout), dry
    )
    install_pwsh.check(
        "the symlinked directory is reported skipped",
        "yes",
        has_exact_line(install_pwsh.stdout, "skip: agents/demo-agent (modified since install)"),
    )
    install_pwsh.check(
        "children of the skipped directory print no line",
        "1",
        count_regex(install_pwsh.stdout, r"^[a-z]*: agents/demo-agent"),
    )
    install_pwsh.check(
        "install leaves the moved copy untouched", moved_snapshot, install_pwsh.snapshot(moved)
    )


def test_t57_a_clone_path_with_glob_characters_installs_like_a_plain_path(install_pwsh):
    """T57 a clone path with glob characters installs like a plain path"""
    bracket = install_pwsh.tmp / "repo[1]"
    shutil.copytree(install_pwsh.repo, bracket, symlinks=True)
    plain_repo = install_pwsh.repo_real
    bracket_repo = os.path.realpath(bracket)
    for mode in ("copy", "link"):
        copy_flag = ["--copy"] if mode == "copy" else []
        plain_t = install_pwsh.tmp / f"plain-{mode}"
        bracket_t = install_pwsh.tmp / f"bracket-{mode}"
        plain_t.mkdir()
        bracket_t.mkdir()
        install_pwsh.script = install_pwsh.repo / "scripts" / "install.ps1"
        install_pwsh.run("--harness", "pi", *copy_flag, "--target", plain_t)
        plain_snapshot = drop_manifest(install_pwsh.snapshot(plain_t)).replace(plain_repo, "<repo>")
        plain_manifest = text_of(install_pwsh.manifest(plain_t)).replace(plain_repo, "<repo>")
        plain_report = install_pwsh.normalize_report(plain_t, install_pwsh.stdout)
        install_pwsh.script = bracket / "scripts" / "install.ps1"
        install_pwsh.run("--harness", "pi", *copy_flag, "--target", bracket_t)
        install_pwsh.check(f"{mode} install from a bracketed clone exits 0", "0", install_pwsh.status)
        install_pwsh.check(
            f"{mode} install from a bracketed clone leaves the plain snapshot",
            plain_snapshot,
            drop_manifest(install_pwsh.snapshot(bracket_t)).replace(bracket_repo, "<repo>"),
        )
        install_pwsh.check(
            f"{mode} install from a bracketed clone writes the plain manifest",
            plain_manifest,
            text_of(install_pwsh.manifest(bracket_t)).replace(bracket_repo, "<repo>"),
        )
        install_pwsh.check(
            f"{mode} install from a bracketed clone reports the plain lines",
            plain_report,
            install_pwsh.normalize_report(bracket_t, install_pwsh.stdout),
        )
        install_pwsh.check(
            f"{mode} install from a bracketed clone installs something",
            "yes",
            "yes" if plain_snapshot else "no",
        )


def test_t58_an_unreadable_artifact_directory_exits_2_with_nothing_written(install_pwsh):
    """T58 an unreadable artifact directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install_pwsh, "directory", "agents/tools/other-agent")


def test_t59_an_unreadable_nested_source_file_exits_2_with_nothing_written(install_pwsh):
    """T59 an unreadable nested source file exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install_pwsh, "file", "agents/demo/demo-agent/references/notes.md")


def test_t60_an_unreadable_nested_source_directory_exits_2_with_nothing_written(install_pwsh):
    """T60 an unreadable nested source directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install_pwsh, "directory", "agents/demo/demo-agent/references")


def test_t61_an_unrecorded_symlinked_container_is_installed_through(install_pwsh):
    """T61 an unrecorded symlinked container is installed through"""
    other = install_pwsh.tmp / "other"
    for copy_flag in ("--copy",):
        shutil.rmtree(install_pwsh.t, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)
        install_pwsh.t.mkdir()
        other.mkdir()
        os.symlink(other, install_pwsh.t / "agents")
        before_target = install_pwsh.snapshot(install_pwsh.t)
        install_pwsh.run("--harness", "pi", copy_flag, "--target", install_pwsh.t)
        install_pwsh.check(
            f"[{copy_flag}] install beside an unrecorded symlinked container exits 0",
            "0",
            install_pwsh.status,
        )
        install_pwsh.check(
            f"[{copy_flag}] the symlinked container is reported present",
            "present: agents",
            first_line(install_pwsh.stdout, "present: agents"),
        )
        install_pwsh.check(
            f"[{copy_flag}] both entries are created through the symlink",
            "yes",
            "yes"
            if (other / "demo-agent").exists() and (other / "other-agent").exists()
            else "no",
        )
        install_pwsh.check(
            f"[{copy_flag}] the container itself is not recorded",
            "0",
            count_regex(text_of(install_pwsh.manifest()), r"^dir.agents.-$"),
        )
        install_pwsh.check(
            f"[{copy_flag}] no entry is skipped",
            "0",
            count_lines(install_pwsh.stdout, "skip: "),
        )
        before_other = install_pwsh.snapshot(other)
        install_pwsh.run("--harness", "pi", copy_flag, "--target", install_pwsh.t)
        install_pwsh.check(f"[{copy_flag}] reinstall exits 0", "0", install_pwsh.status)
        install_pwsh.check(
            f"[{copy_flag}] reinstall creates nothing",
            "0",
            count_lines(install_pwsh.stdout, "create: "),
        )
        install_pwsh.check(
            f"[{copy_flag}] reinstall leaves the symlinked directory unchanged",
            before_other,
            install_pwsh.snapshot(other),
        )
        install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
        install_pwsh.check(f"[{copy_flag}] uninstall exits 0", "0", install_pwsh.status)
        install_pwsh.check(
            f"[{copy_flag}] uninstall keeps the container symlink",
            "yes",
            "yes" if os.path.islink(install_pwsh.t / "agents") else "no",
        )
        install_pwsh.check(
            f"[{copy_flag}] uninstall leaves the symlinked directory empty",
            "",
            install_pwsh.snapshot(other),
        )
        install_pwsh.check(
            f"[{copy_flag}] uninstall restores the target",
            before_target,
            install_pwsh.snapshot(install_pwsh.t),
        )


def test_t63_an_unreadable_category_directory_exits_2_with_nothing_written(install_pwsh):
    """T63 an unreadable category directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install_pwsh, "directory", "agents/demo")
    check_unreadable_source(install_pwsh, "directory", "skills/demo")


def test_t64_unreadable_skill_sources_exit_2_with_nothing_written(install_pwsh):
    """T64 unreadable skill sources exit 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install_pwsh, "directory", "skills/demo/demo-skill")
    check_unreadable_source(install_pwsh, "file", "skills/demo/demo-skill/SKILL.md")


def test_t65_hidden_categories_are_neither_planned_nor_checked(install_pwsh):
    """T65 hidden categories are neither planned nor checked"""
    if os.geteuid() == 0:
        return
    for container in ("agents", "skills"):
        artifact = install_pwsh.repo / container / ".hidden" / "hid-artifact"
        artifact.mkdir(parents=True)
        (artifact / "AGENT.md").write_text("x\n", encoding="utf-8")
        (artifact / "SKILL.md").write_text("x\n", encoding="utf-8")
        os.chmod(install_pwsh.repo / container / ".hidden", 0o000)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    for container in ("agents", "skills"):
        hidden = install_pwsh.repo / container / ".hidden"
        os.chmod(hidden, os.stat(hidden).st_mode | 0o700)
    install_pwsh.check("an unreadable hidden category does not fail the install", "0", install_pwsh.status)
    install_pwsh.check(
        "nothing from a hidden category is installed",
        "0",
        count_matching(install_pwsh.snapshot(install_pwsh.t), ("hid-artifact",)),
    )
    install_pwsh.check(
        "the visible artifacts are installed",
        "yes",
        "yes"
        if (install_pwsh.t / "agents" / "demo-agent" / "AGENT.md").is_file()
        and (install_pwsh.t / "skills" / "demo-skill" / "SKILL.md").is_file()
        else "no",
    )


def test_t66_an_unset_home_without_a_target_exits_2(install_pwsh):
    """T66 an unset home without a target exits 2"""
    for harness in ("pi", "claude"):
        install_pwsh.run_no_home("--harness", harness)
        install_pwsh.check(f"[{harness}] no home and no target exits 2", "2", install_pwsh.status)
        install_pwsh.check(
            f"[{harness}] no home and no target names the cause",
            "install: error: HOME is not set; pass --target DIR",
            command_output(install_pwsh.stderr),
        )
        install_pwsh.check(
            f"[{harness}] no home and no target prints no report line",
            "",
            command_output(install_pwsh.stdout),
        )
        install_pwsh.check(
            f"[{harness}] no home and no target creates nothing in the working directory",
            "",
            install_pwsh.snapshot(install_pwsh.tmp / "cwd"),
        )
        install_pwsh.run_no_home("--harness", harness, "--dry-run")
        install_pwsh.check(f"[{harness}] the dry run exits 2 as well", "2", install_pwsh.status)
    install_pwsh.run_no_home("--target", install_pwsh.t)
    install_pwsh.check("an explicit target needs no home", "0", install_pwsh.status)
    install_pwsh.check(
        "an explicit target installs the prompt",
        "yes",
        "yes" if (install_pwsh.t / "AGENTS.md").exists() else "no",
    )


def test_t67_backslashes_in_names_are_reported_and_handled_verbatim(install_pwsh):
    """T67 backslashes in names are reported and handled verbatim"""
    rel = "agents/demo-agent/references"
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    install_pwsh.check("install of a source named with a backslash exits 0", "0", install_pwsh.status)
    (install_pwsh.t / rel / "\\cnote.md").write_text("mine", encoding="utf-8")
    install_pwsh.run("--harness", "pi", "--target", install_pwsh.t, "--uninstall")
    install_pwsh.check("uninstall beside a foreign backslash file exits 0", "0", install_pwsh.status)
    install_pwsh.check(
        "the directory holding the foreign backslash file is kept as not empty",
        "yes",
        has_exact_line(install_pwsh.stdout, f"keep: {rel} (not empty)"),
    )
    install_pwsh.check(
        "the foreign backslash file survives",
        "mine",
        text_of(install_pwsh.t / rel / "\\cnote.md"),
    )


def test_t68_a_tab_in_the_clone_path_exits_2_before_the_target_is_created(install_pwsh):
    """T68 a tab in the clone path exits 2 before the target is created"""
    tab_repo = install_pwsh.tmp / "re\tpo"
    fresh = install_pwsh.tmp / "fresh-target"
    shutil.copytree(install_pwsh.repo, tab_repo, symlinks=True)
    install_pwsh.script = tab_repo / "scripts" / "install.ps1"
    for dry_flag in ("", "--dry-run"):
        shutil.rmtree(fresh, ignore_errors=True)
        flag = [dry_flag] if dry_flag else []
        install_pwsh.run("--harness", "pi", *flag, "--target", fresh)
        install_pwsh.check(f"[{dry_flag}] a tab in the clone path exits 2", "2", install_pwsh.status)
        install_pwsh.check(
            f"[{dry_flag}] a tab in the clone path names the error",
            "1",
            count_lines(
                install_pwsh.stderr, "install: error: path contains a tab or newline: "
            ),
        )
        install_pwsh.check(
            f"[{dry_flag}] a tab in the clone path prints no report line",
            "",
            command_output(install_pwsh.stdout),
        )
        install_pwsh.check(
            f"[{dry_flag}] the target is not created", "no", "yes" if fresh.exists() else "no"
        )


def test_t69_a_dangling_symlink_target_exits_2_in_every_run(install_pwsh):
    """T69 a dangling symlink target exits 2 in every run"""
    dangling = install_pwsh.tmp / "dangling"
    nowhere = install_pwsh.tmp / "nowhere"
    os.symlink(nowhere, dangling)
    for flag_name in ("", "--dry-run", "--uninstall"):
        flag = [flag_name] if flag_name else []
        install_pwsh.run("--harness", "pi", *flag, "--target", dangling)
        install_pwsh.check(f"[{flag_name}] a dangling symlink target exits 2", "2", install_pwsh.status)
        install_pwsh.check(
            f"[{flag_name}] a dangling symlink target names the error",
            f"install: error: target is not a directory: {dangling}",
            command_output(install_pwsh.stderr),
        )
        install_pwsh.check(
            f"[{flag_name}] a dangling symlink target prints no report line",
            "",
            command_output(install_pwsh.stdout),
        )
        install_pwsh.check(
            f"[{flag_name}] the symlink is left dangling",
            "yes",
            "yes" if os.path.islink(dangling) and not nowhere.exists() else "no",
        )


def test_t70_a_manifest_write_failure_exits_2_and_names_the_cause(install_pwsh):
    """T70 a manifest write failure exits 2 and names the cause"""
    if os.geteuid() == 0:
        return
    shutil.copy(
        install_pwsh.repo / "harness" / "PROMPT.md", install_pwsh.t / "AGENTS.md"
    )
    (install_pwsh.t / "settings.json").write_text("{}\n", encoding="utf-8")
    (install_pwsh.t / "mcp.json").write_text("{}\n", encoding="utf-8")
    (install_pwsh.t / "agents").mkdir()
    (install_pwsh.t / "skills").mkdir()
    os.chmod(install_pwsh.t, 0o555)
    install_pwsh.run("--harness", "pi", "--copy", "--target", install_pwsh.t)
    os.chmod(install_pwsh.t, 0o755)
    install_pwsh.check("an unwritable manifest exits 2", "2", install_pwsh.status)
    install_pwsh.check(
        "an unwritable manifest is named on stderr",
        "1",
        count_lines(install_pwsh.stderr, "install: error: cannot write the manifest"),
    )
    install_pwsh.check(
        "the manifest error carries the cause",
        "1",
        count_regex(install_pwsh.stderr, r"^install: error: cannot write the manifest: .+$"),
    )
    install_pwsh.check(
        "no manifest is left behind",
        "no",
        "yes" if install_pwsh.manifest().exists() else "no",
    )


def test_t71_a_manifest_with_a_utf8_bom_is_rejected(install_pwsh):
    """T71 a manifest with a UTF-8 BOM is rejected"""
    install_pwsh.manifest().write_bytes(
        "\ufeff# agentic-toolkit manifest v1\ndir\tagents\t-\n".encode("utf-8")
    )
    before = install_pwsh.snapshot(install_pwsh.t)
    for flag_name in ("", "--dry-run", "--uninstall"):
        flag = [flag_name] if flag_name else []
        install_pwsh.run("--harness", "pi", "--copy", *flag, "--target", install_pwsh.t)
        install_pwsh.check(f"[{flag_name}] a manifest with a BOM exits 2", "2", install_pwsh.status)
        install_pwsh.check(
            f"[{flag_name}] a manifest with a BOM is reported malformed",
            "1",
            count_lines(
                install_pwsh.stderr, "install: error: unreadable or malformed manifest: "
            ),
        )
        install_pwsh.check(
            f"[{flag_name}] a manifest with a BOM leaves the target unchanged",
            before,
            install_pwsh.snapshot(install_pwsh.t),
        )
