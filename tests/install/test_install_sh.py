"""Cases for scripts/install.sh, moved from tests/test_install.sh."""

import os
import re
import shutil
import subprocess

from support.paths import ROOT


def command_output(text):
    """The text as a shell command substitution returns it, without trailing newlines."""
    return text.rstrip("\n")


def tail_line(text):
    """The last line of the text, as tail -n 1 returns it."""
    lines = text.splitlines()
    return lines[-1] if lines else ""


def drop_last_line(text):
    """Every line but the last one, as sed '$d' returns them."""
    return "\n".join(text.splitlines()[:-1])


def first_line(text, prefix):
    """The first line of the text that starts with a prefix, or an empty string."""
    for line in text.splitlines():
        if line.startswith(prefix):
            return line
    return ""


def count_lines(text, prefix):
    """How many lines start with a prefix, as grep -c prints it."""
    return str(sum(1 for line in text.splitlines() if line.startswith(prefix)))


def count_matching(text, needles):
    """How many lines hold any of the needles, as grep -c -e prints it."""
    return str(sum(1 for line in text.splitlines() if any(needle in line for needle in needles)))


def contains(text, needle):
    """Whether the needle occurs in the text, as yes or no."""
    return "yes" if needle in text else "no"


def linked(path):
    """Whether the path is a symlink, as yes or no."""
    return "yes" if os.path.islink(path) else "no"


def readable(path):
    """Whether the path is readable, as yes or no."""
    return "yes" if os.access(path, os.R_OK) else "no"


def read_link(path):
    """The link target of a path, or an empty string when it is not a link."""
    return os.readlink(path) if os.path.islink(path) else ""


def text_of(path):
    """The text of one file."""
    return path.read_text(encoding="utf-8")


def drop_manifest(snapshot):
    """The snapshot lines without the manifest of the target."""
    return "\n".join(
        line for line in snapshot.splitlines() if " .agentic-toolkit.manifest " not in line
    )


def bytes_equal(path, expected):
    """cmp -s of one file against the expected bytes, as yes or no."""
    return "yes" if path.read_bytes() == expected else "no"


def diff_output(*args):
    """The stdout of diff, empty when the files or the trees are equal."""
    completed = subprocess.run(
        ["diff", *[str(arg) for arg in args]], capture_output=True, text=True
    )
    return completed.stdout


def symlinks_under(directory):
    """Every symlink under a directory, one path per line, as find -type l prints them."""
    found = []
    for root, dirs, files in os.walk(directory, followlinks=False):
        for name in [*dirs, *files]:
            path = os.path.join(root, name)
            if os.path.islink(path):
                found.append(path)
    return "\n".join(sorted(found))


def listing(directory, needles):
    """The names inside a directory that hold any needle, as ls | grep prints them."""
    return "\n".join(
        sorted(name for name in os.listdir(directory) if any(needle in name for needle in needles))
    )


def manifest_fields(text):
    """The tab-separated fields of every manifest line that carries three of them."""
    fields = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            fields.append(parts)
    return fields


def count_regex(text, pattern):
    """How many lines of the text match a pattern, as grep -c prints it."""
    return str(sum(1 for line in text.splitlines() if re.search(pattern, line)))


def has_line(text, prefix):
    """Whether a line of the text starts with a prefix, as yes or no."""
    return "yes" if any(line.startswith(prefix) for line in text.splitlines()) else "no"


def has_exact_line(text, needle):
    """Whether one line of the text equals the needle, as yes or no."""
    return "yes" if needle in text.splitlines() else "no"


def sorted_lines(text, prefix):
    """The lines that start with a prefix, in byte order."""
    lines = [line for line in text.splitlines() if line.startswith(prefix)]
    return "\n".join(sorted(lines, key=lambda line: line.encode()))


def manifest_dests(harness, directory):
    """The dest of every manifest record, in byte order."""
    lines = text_of(harness.manifest(directory)).splitlines()[1:]
    dests = [line.split("\t")[1] for line in lines]
    return "\n".join(sorted(dests, key=lambda dest: dest.encode()))


def disk_dests(directory):
    """Every path under a directory but the manifest, relative, in byte order."""
    found = []
    for root, dirs, files in os.walk(directory, followlinks=False):
        for name in [*dirs, *files]:
            rel = os.path.relpath(os.path.join(root, name), directory)
            if rel != ".agentic-toolkit.manifest":
                found.append(rel)
    return "\n".join(sorted(found, key=lambda rel: rel.encode()))


def check_unreadable_source(install, kind, rel):
    """Make one source unreadable and expect a clean refusal with exit 2."""
    path = install.repo / rel
    os.chmod(path, 0o000)
    install.run("--harness", "pi", "--target", install.t)
    os.chmod(path, os.stat(path).st_mode | 0o700)
    pattern = rf"^install: error: unreadable source {kind}: .*/{re.escape(rel)}$"
    install.check(f"an unreadable source {kind} exits 2", "2", install.status)
    install.check(
        f"an unreadable source {kind} is named on stderr",
        "1",
        count_regex(install.stderr, pattern),
    )
    install.check(
        f"an unreadable source {kind} prints no report line",
        "",
        command_output(install.stdout),
    )
    install.check(
        f"an unreadable source {kind} writes nothing", "", install.snapshot(install.t)
    )


def test_t1_an_unknown_flag_is_a_usage_error(install):
    """T1 an unknown flag is a usage error"""
    install.run("--bogus", "--target", install.t)
    install.check("unknown flag exits 2", "2", install.status)
    install.check("unknown flag is named on stderr", "yes", contains(install.stderr, "--bogus"))
    install.check("unknown flag leaves the target empty", "", install.snapshot(install.t))


def test_t2_values_outside_the_closed_sets_are_rejected(install):
    """T2 values outside the closed sets are rejected"""
    install.run("--harness", "vim", "--target", install.t)
    install.check("bad harness exits 2", "2", install.status)
    install.run("--lang", "fr", "--target", install.t)
    install.check("bad lang exits 2", "2", install.status)
    install.run("--target")
    install.check("target without a value exits 2", "2", install.status)
    install.run("--target", "")
    install.check("empty target exits 2", "2", install.status)
    install.check("empty target is named on stderr", "yes", contains(install.stderr, "--target"))
    install.check("empty target leaves home empty", "", install.snapshot(install.home))
    install.check("rejected values leave the target empty", "", install.snapshot(install.t))


def test_t3_help_prints_usage(install):
    """T3 help prints usage"""
    install.run("--help")
    install.check("help exits 0", "0", install.status)
    install.check("help lists --uninstall", "yes", contains(install.stdout, "--uninstall"))


def test_t4_a_target_that_is_a_file_is_an_environment_error(install):
    """T4 a target that is a file is an environment error"""
    (install.tmp / "file").write_text("keep me\n", encoding="utf-8")
    install.run("--target", install.tmp / "file")
    install.check("file target exits 2", "2", install.status)
    install.check(
        "file target bytes unchanged",
        "keep me",
        command_output(text_of(install.tmp / "file")),
    )


def test_t5_every_agent_in_the_real_repo_is_flattened(install):
    """T5 every agent in the real repo is flattened"""
    install.script = ROOT / "scripts" / "install.sh"
    install.run("--target", install.t)
    missing = ""
    for agent in sorted(ROOT.glob("agents/*/*/AGENT.md")):
        name = agent.parent.name
        if readable(install.t / "agents" / name / "AGENT.md") == "no":
            missing = missing + " " + name
    install.check("every agent is readable under agents/<name>", "", missing.lstrip(" "))


def test_t6_a_clean_pi_install_produces_the_layout(install):
    """T6 a clean pi install produces the layout"""
    repo = install.repo_real
    install.run("--harness", "pi", "--target", install.t)
    install.check("clean install exits 0", "0", install.status)
    install.check(
        "clean install produces the pi link layout",
        install.expected_pi_link_layout(repo),
        drop_manifest(install.snapshot(install.t)),
    )


def test_t7_a_clean_install_reports_each_object(install):
    """T7 a clean install reports each object"""
    expected = "\n".join(
        [
            "create: AGENTS.md",
            "create: agents",
            "create: agents/demo-agent",
            "create: agents/other-agent",
            "create: mcp.json",
            "create: settings.json",
            "create: skills",
            "create: skills/demo-skill",
            "install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; "
            f"harness pi, mode link, lang en, target {install.t}",
        ]
    )
    install.run("--harness", "pi", "--target", install.t)
    install.check(
        "report lists each object and the summary", expected, command_output(install.stdout)
    )


def test_t8_the_manifest_records_what_was_created(install):
    """T8 the manifest records what was created"""
    repo = install.repo_real
    record = install.manifest_record
    expected = (
        "# agentic-toolkit manifest v1\n"
        + record("link", "AGENTS.md", f"{repo}/harness/PROMPT.md")
        + record("dir", "agents", "-")
        + record("link", "agents/demo-agent", f"{repo}/agents/demo/demo-agent")
        + record("link", "agents/other-agent", f"{repo}/agents/tools/other-agent")
        + record("file", "mcp.json", install.sha256_of(f"{repo}/harness/mcp.example.json"))
        + record("file", "settings.json", install.sha256_of(f"{repo}/harness/settings.example.json"))
        + record("dir", "skills", "-")
        + record("link", "skills/demo-skill", f"{repo}/skills/demo/demo-skill")
    )
    install.run("--harness", "pi", "--target", install.t)
    install.check(
        "manifest bytes match the created objects",
        "yes",
        bytes_equal(install.manifest(), expected.encode()),
    )


def test_t9_reinstall_changes_nothing(install):
    """T9 reinstall changes nothing"""
    install.run("--harness", "pi", "--target", install.t)
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t)
    install.check("reinstall exits 0", "0", install.status)
    install.check("reinstall leaves the snapshot identical", before, install.snapshot(install.t))


def test_t10_reinstall_reports_only_unchanged_objects(install):
    """T10 reinstall reports only unchanged objects"""
    expected = "\n".join(
        [
            "unchanged: AGENTS.md",
            "unchanged: agents",
            "unchanged: agents/demo-agent",
            "unchanged: agents/other-agent",
            "unchanged: mcp.json",
            "unchanged: settings.json",
            "unchanged: skills",
            "unchanged: skills/demo-skill",
            "install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; "
            f"harness pi, mode link, lang en, target {install.t}",
        ]
    )
    install.run("--harness", "pi", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t)
    install.check(
        "reinstall reports unchanged objects and the summary", expected, command_output(install.stdout)
    )


def test_t11_an_existing_settings_json_is_left_as_is(install):
    """T11 an existing settings.json is left as is"""
    (install.t / "settings.json").write_text("{}x", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    install.check("existing seed exits 0", "0", install.status)
    install.check(
        "existing seed bytes unchanged", "{}x", text_of(install.t / "settings.json")
    )
    install.check(
        "existing seed is reported present",
        "present: settings.json",
        first_line(install.stdout, "present: settings.json"),
    )
    install.check(
        "existing seed is not recorded",
        "0",
        count_lines(text_of(install.manifest()), "file\tsettings.json"),
    )


def test_t12_a_foreign_link_identical_to_the_plan_is_accepted(install):
    """T12 a foreign link identical to the plan is accepted"""
    repo = install.repo_real
    (install.t / "agents").mkdir()
    os.symlink(f"{repo}/agents/demo/demo-agent", install.t / "agents" / "demo-agent")
    install.run("--harness", "pi", "--target", install.t)
    install.check("identical foreign link exits 0", "0", install.status)
    install.check(
        "identical foreign link is reported present",
        "present: agents/demo-agent (not managed)",
        first_line(install.stdout, "present: agents/demo-agent"),
    )
    install.check(
        "identical foreign link is not recorded",
        "0",
        count_lines(text_of(install.manifest()), "link\tagents/demo-agent"),
    )
    install.check(
        "existing agents directory is not recorded",
        "0",
        count_lines(text_of(install.manifest()), "dir\tagents"),
    )


def test_t13_a_corrupt_manifest_stops_the_run_before_any_write(install):
    """T13 a corrupt manifest stops the run before any write"""
    for bad in (
        "garbage",
        "# agentic-toolkit manifest v1\nlink\tAGENTS.md",
        "# agentic-toolkit manifest v1\nfifo\tAGENTS.md\tx",
        "# agentic-toolkit manifest v1\nlink\t../escape\tx",
    ):
        shutil.rmtree(install.t)
        install.t.mkdir()
        install.manifest().write_text(bad + "\n", encoding="utf-8")
        before = install.snapshot(install.t)
        install.run("--harness", "pi", "--target", install.t)
        install.check("corrupt manifest exits 2", "2", install.status)
        install.check(
            "corrupt manifest leaves the target unchanged", before, install.snapshot(install.t)
        )


def test_t14_a_foreign_file_is_never_overwritten(install):
    """T14 a foreign file is never overwritten"""
    (install.t / "AGENTS.md").write_text("mine", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    install.check("foreign file exits 1", "1", install.status)
    install.check("foreign file bytes unchanged", "mine", text_of(install.t / "AGENTS.md"))
    install.check(
        "foreign file is reported skipped",
        "skip: AGENTS.md (not installed by this installer)",
        first_line(install.stdout, "skip: AGENTS.md"),
    )
    install.check(
        "foreign file is not recorded",
        "0",
        count_lines(text_of(install.manifest()), "link\tAGENTS.md"),
    )


def test_t14b_an_identical_foreign_file_is_present_not_managed(install):
    """T14b an identical foreign file is present, not managed"""
    shutil.copy(install.repo / "harness" / "PROMPT.md", install.t / "AGENTS.md")
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("identical foreign file exits 0", "0", install.status)
    install.check(
        "identical foreign file is reported present",
        "present: AGENTS.md (not managed)",
        first_line(install.stdout, "present: AGENTS.md"),
    )
    install.check(
        "identical foreign file is not recorded",
        "0",
        count_lines(text_of(install.manifest()), "file\tAGENTS.md"),
    )
    install.check(
        "summary counts the present file",
        "install: 12 create, 0 update, 0 unchanged, 1 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside the unmanaged file exits 0", "0", install.status)
    install.check(
        "uninstall leaves the identical file",
        f"F AGENTS.md {install.cksum(install.repo / 'harness' / 'PROMPT.md')}",
        install.snapshot(install.t),
    )


def test_t15_a_foreign_agent_directory_is_skipped_whole(install):
    """T15 a foreign agent directory is skipped whole"""
    (install.t / "agents" / "demo-agent").mkdir(parents=True)
    (install.t / "agents" / "demo-agent" / "AGENT.md").write_text("theirs", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    install.check("foreign agent directory exits 1", "1", install.status)
    install.check(
        "foreign agent file bytes unchanged",
        "theirs",
        text_of(install.t / "agents" / "demo-agent" / "AGENT.md"),
    )
    install.check(
        "foreign agent directory stays a real directory",
        "no",
        linked(install.t / "agents" / "demo-agent"),
    )
    install.check(
        "foreign agent directory is reported skipped",
        "skip: agents/demo-agent (not installed by this installer)",
        first_line(install.stdout, "skip: agents/demo-agent"),
    )
    install.check(
        "other agent is still linked", "yes", linked(install.t / "agents" / "other-agent")
    )


def test_t15b_the_manifest_stays_in_byte_order_after_a_reinstall_recreates_a_record(install):
    """T15b the manifest stays in byte order after a reinstall recreates a record"""
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "skills" / "demo-skill").unlink()
    (install.t / "agents" / "demo-agent").unlink()
    install.run("--harness", "pi", "--target", install.t)
    install.check("reinstall after removing a link exits 0", "0", install.status)
    fresh = install.tmp / "fresh"
    fresh.mkdir()
    install.run("--harness", "pi", "--target", fresh)
    install.check(
        "manifest bytes equal those of a fresh install",
        "yes",
        bytes_equal(install.manifest(fresh), install.manifest().read_bytes()),
    )


def test_t15c_a_missing_target_is_created_and_reported(install):
    """T15c a missing target is created and reported"""
    repo = install.repo_real
    new = install.tmp / "new-target"
    install.run("--harness", "pi", "--target", new)
    install.check("missing target exits 0", "0", install.status)
    install.check(
        "missing target gets the pi link layout",
        install.expected_pi_link_layout(repo),
        drop_manifest(install.snapshot(new)),
    )
    install.check(
        "summary reports the created target",
        "install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; "
        f"harness pi, mode link, lang en, target {new}; target created",
        tail_line(install.stdout),
    )
    install.check(
        "target itself is not recorded",
        "9",
        str(len(text_of(install.manifest(new)).splitlines())),
    )
    install.run("--harness", "pi", "--target", new)
    install.check(
        "reinstall does not report a created target",
        "install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; "
        f"harness pi, mode link, lang en, target {new}",
        tail_line(install.stdout),
    )


def test_t16_uninstall_restores_the_clean_target(install):
    """T16 uninstall restores the clean target"""
    install.run("--harness", "pi", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall exits 0", "0", install.status)
    install.check("uninstall leaves the target empty", "", install.snapshot(install.t))
    expected = "\n".join(
        [
            "remove: skills/demo-skill",
            "remove: skills",
            "remove: settings.json",
            "remove: mcp.json",
            "remove: agents/other-agent",
            "remove: agents/demo-agent",
            "remove: agents",
            "remove: AGENTS.md",
            f"uninstall: 8 remove, 0 absent, 0 keep; target {install.t}",
        ]
    )
    install.check(
        "uninstall reports each removal and the summary", expected, command_output(install.stdout)
    )


def test_t17_a_second_uninstall_is_a_no_op(install):
    """T17 a second uninstall is a no-op"""
    install.run("--harness", "pi", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("second uninstall exits 0", "0", install.status)
    install.check(
        "second uninstall reports nothing to uninstall",
        f"uninstall: nothing to uninstall; target {install.t}",
        command_output(install.stdout),
    )
    install.check("second uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t21_uninstall_tolerates_an_object_already_removed(install):
    """T21 uninstall tolerates an object already removed"""
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "skills" / "demo-skill").unlink()
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with an absent object exits 0", "0", install.status)
    install.check(
        "absent object is reported",
        "absent: skills/demo-skill",
        first_line(install.stdout, "absent: skills/demo-skill"),
    )
    install.check(
        "summary counts the absent object",
        f"uninstall: 7 remove, 1 absent, 0 keep; target {install.t}",
        tail_line(install.stdout),
    )
    install.check("uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t23_uninstall_keeps_a_link_the_user_repointed(install):
    """T23 uninstall keeps a link the user re-pointed"""
    (install.tmp / "other").write_text("other", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "AGENTS.md").unlink()
    os.symlink(install.tmp / "other", install.t / "AGENTS.md")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with a modified link exits 1", "1", install.status)
    install.check(
        "modified link is reported kept",
        "keep: AGENTS.md (modified since install)",
        first_line(install.stdout, "keep: AGENTS.md"),
    )
    install.check(
        "summary counts the kept object",
        f"uninstall: 7 remove, 0 absent, 1 keep; target {install.t}",
        tail_line(install.stdout),
    )
    install.check(
        "modified link is the only thing left",
        f"L AGENTS.md -> {install.tmp / 'other'}",
        install.snapshot(install.t),
    )


def test_t18_two_full_cycles_give_the_same_result(install):
    """T18 two full cycles give the same result"""
    install.run("--harness", "pi", "--target", install.t)
    install.check("first install exits 0", "0", install.status)
    first_install = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("first uninstall exits 0", "0", install.status)
    first_uninstall = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t)
    install.check("second install exits 0", "0", install.status)
    second_install = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("second uninstall exits 0", "0", install.status)
    second_uninstall = install.snapshot(install.t)
    install.check("both installs give the same snapshot", first_install, second_install)
    install.check("first uninstall leaves the target empty", "", first_uninstall)
    install.check("second uninstall leaves the target empty", "", second_uninstall)


def test_t19_uninstall_leaves_a_foreign_file(install):
    """T19 uninstall leaves a foreign file"""
    (install.t / "AGENTS.md").write_text("mine", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside a foreign file exits 0", "0", install.status)
    install.check("foreign file bytes unchanged", "mine", text_of(install.t / "AGENTS.md"))
    install.check(
        "foreign file is the only thing left",
        f"F AGENTS.md {install.cksum(install.t / 'AGENTS.md')}",
        install.snapshot(install.t),
    )


def test_t20_uninstall_leaves_an_unmanaged_identical_link(install):
    """T20 uninstall leaves an unmanaged identical link"""
    repo = install.repo_real
    (install.t / "agents").mkdir()
    os.symlink(f"{repo}/agents/demo/demo-agent", install.t / "agents" / "demo-agent")
    install.run("--harness", "pi", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside an unmanaged link exits 0", "0", install.status)
    install.check(
        "unmanaged link is the only thing left",
        "D agents\n" f"L agents/demo-agent -> {repo}/agents/demo/demo-agent",
        install.snapshot(install.t),
    )


def test_t22_the_real_repo_uninstalls_cleanly(install):
    """T22 the real repo uninstalls cleanly"""
    install.script = ROOT / "scripts" / "install.sh"
    install.run("--target", install.t)
    install.check("real repo install exits 0", "0", install.status)
    install.run("--target", install.t, "--uninstall")
    install.check("real repo uninstall exits 0", "0", install.status)
    install.check("real repo uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t23b_uninstall_keeps_a_seed_file_the_user_modified(install):
    """T23b uninstall keeps a seed file the user modified"""
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "settings.json").write_text("edited", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with a modified seed file exits 1", "1", install.status)
    install.check(
        "modified seed file is reported kept",
        "keep: settings.json (modified since install)",
        first_line(install.stdout, "keep: settings.json"),
    )
    install.check(
        "modified seed file bytes unchanged", "edited", text_of(install.t / "settings.json")
    )
    install.check(
        "modified seed file is the only thing left",
        f"F settings.json {install.cksum(install.t / 'settings.json')}",
        install.snapshot(install.t),
    )


def test_t23c_uninstall_keeps_a_directory_holding_a_foreign_file(install):
    """T23c uninstall keeps a directory holding a foreign file"""
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "agents" / "notes.txt").write_text("mine", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with a non-empty directory exits 0", "0", install.status)
    install.check(
        "non-empty directory is reported kept",
        "keep: agents (not empty)",
        first_line(install.stdout, "keep: agents"),
    )
    install.check(
        "summary counts the kept directory",
        f"uninstall: 7 remove, 0 absent, 1 keep; target {install.t}",
        tail_line(install.stdout),
    )
    install.check(
        "directory and foreign file are the only things left",
        "D agents\n" f"F agents/notes.txt {install.cksum(install.t / 'agents' / 'notes.txt')}",
        install.snapshot(install.t),
    )


def test_t23d_a_header_only_manifest_uninstalls_as_zero_records(install):
    """T23d a header-only manifest uninstalls as zero records"""
    install.manifest().write_text("# agentic-toolkit manifest v1\n", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("header-only uninstall exits 0", "0", install.status)
    install.check(
        "header-only uninstall reports zero records",
        f"uninstall: 0 remove, 0 absent, 0 keep; target {install.t}",
        command_output(install.stdout),
    )
    install.check("header-only uninstall deletes the manifest", "", install.snapshot(install.t))


def test_t24_a_dry_run_writes_nothing(install):
    """T24 dry run writes nothing"""
    install.run("--harness", "pi", "--target", install.t, "--dry-run")
    install.check("dry run exits 0", "0", install.status)
    install.check("dry run leaves the target empty", "", install.snapshot(install.t))


def test_t25_a_dry_run_prints_the_same_action_lines_as_the_real_run(install):
    """T25 dry run prints the same action lines as the real run"""
    real = install.tmp / "real"
    real.mkdir()
    install.run("--harness", "pi", "--target", install.t, "--dry-run")
    dry = drop_last_line(install.stdout)
    install.run("--harness", "pi", "--target", real)
    install.check(
        "dry run action lines equal the real run's", drop_last_line(install.stdout), dry
    )
    install.check("dry run prints eight action lines", "8", count_lines(dry, "create: "))
    install.run("--harness", "pi", "--target", install.t, "--dry-run")
    install.check(
        "dry run summary",
        "dry run install: 8 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written",
        tail_line(install.stdout),
    )


def test_t26_a_dry_run_exits_as_the_real_run_would(install):
    """T26 dry run exits as the real run would"""
    (install.t / "AGENTS.md").write_text("mine", encoding="utf-8")
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t, "--dry-run")
    install.check("dry run beside a foreign file exits 1", "1", install.status)
    install.check(
        "dry run beside a foreign file leaves the target unchanged", before, install.snapshot(install.t)
    )
    install.check(
        "dry run reports the foreign file skipped",
        "skip: AGENTS.md (not installed by this installer)",
        first_line(install.stdout, "skip: AGENTS.md"),
    )


def test_t27_a_dry_run_uninstall_removes_nothing(install):
    """T27 a dry-run uninstall removes nothing"""
    install.run("--harness", "pi", "--target", install.t)
    installed = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall", "--dry-run")
    install.check("dry-run uninstall exits 0", "0", install.status)
    install.check(
        "dry-run uninstall leaves the installed snapshot", installed, install.snapshot(install.t)
    )
    dry = command_output(install.stdout)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check(
        "dry-run uninstall action lines equal the real run's",
        drop_last_line(install.stdout),
        drop_last_line(dry),
    )
    install.check(
        "dry-run uninstall summary",
        "dry run uninstall: 8 remove, 0 absent, 0 keep; nothing written",
        tail_line(dry),
    )


def test_t28_lang_es_links_the_spanish_prompt(install):
    """T28 --lang es links the Spanish prompt"""
    repo = install.repo_real
    install.run("--lang", "es", "--target", install.t)
    install.check("lang es exits 0", "0", install.status)
    install.check(
        "lang es links the Spanish prompt",
        f"{repo}/harness/PROMPT.es.md",
        read_link(install.t / "AGENTS.md"),
    )


def test_t29_a_language_switch_updates_the_owned_link(install):
    """T29 a language switch updates the owned link"""
    repo = install.repo_real
    install.run("--target", install.t)
    install.run("--lang", "es", "--target", install.t)
    install.check("language switch exits 0", "0", install.status)
    install.check(
        "language switch links the Spanish prompt",
        f"{repo}/harness/PROMPT.es.md",
        read_link(install.t / "AGENTS.md"),
    )
    install.check(
        "language switch reports an update",
        "update: AGENTS.md",
        first_line(install.stdout, "update: AGENTS.md"),
    )
    install.check(
        "language switch summary",
        "install: 0 create, 1 update, 7 unchanged, 0 present, 0 skip; "
        f"harness pi, mode link, lang es, target {install.t}",
        tail_line(install.stdout),
    )
    recorded = next(
        (
            f"{fields[0]}\t{fields[2]}"
            for fields in manifest_fields(text_of(install.manifest()))
            if fields[1] == "AGENTS.md"
        ),
        "",
    )
    install.check(
        "manifest records the new link target", f"link\t{repo}/harness/PROMPT.es.md", recorded
    )
    install.run("--lang", "es", "--target", install.t)
    install.check(
        "repeating the language switch changes nothing",
        "install: 0 create, 0 update, 8 unchanged, 0 present, 0 skip; "
        f"harness pi, mode link, lang es, target {install.t}",
        tail_line(install.stdout),
    )


def test_t29b_a_dry_run_of_an_update_prints_the_line_and_writes_nothing(install):
    """T29b a dry run of an update prints the line and writes nothing"""
    install.run("--target", install.t)
    installed = install.snapshot(install.t)
    install.run("--lang", "es", "--target", install.t, "--dry-run")
    install.check("dry-run update exits 0", "0", install.status)
    install.check(
        "dry-run update leaves the installed snapshot", installed, install.snapshot(install.t)
    )
    install.check(
        "dry-run update reports the update",
        "update: AGENTS.md",
        first_line(install.stdout, "update: AGENTS.md"),
    )
    install.check(
        "dry-run update summary",
        "dry run install: 0 create, 1 update, 7 unchanged, 0 present, 0 skip; nothing written",
        tail_line(install.stdout),
    )
    dry = drop_last_line(install.stdout)
    install.run("--lang", "es", "--target", install.t)
    install.check(
        "dry-run update action lines equal the real run's", drop_last_line(install.stdout), dry
    )


def test_t30_the_claude_layout(install):
    """T30 the claude layout"""
    repo = install.repo_real
    install.run("--harness", "claude", "--target", install.t)
    install.check("claude install exits 0", "0", install.status)
    install.check(
        "claude install produces the claude link layout",
        install.expected_claude_link_layout(repo),
        drop_manifest(install.snapshot(install.t)),
    )
    install.check(
        "claude manifest lists no seed files",
        "0",
        count_matching(text_of(install.manifest()), ("settings.json", "mcp.json")),
    )


def test_t31_the_pi_target_comes_from_pi_coding_agent_dir(install):
    """T31 the pi target comes from PI_CODING_AGENT_DIR"""
    install.run_env("PI_CODING_AGENT_DIR", install.t, "--harness", "pi")
    install.check("env target install exits 0", "0", install.status)
    install.check(
        "agent is installed under PI_CODING_AGENT_DIR",
        "yes",
        readable(install.t / "agents" / "demo-agent" / "AGENT.md"),
    )
    install.check("home stays empty", "", install.snapshot(install.home))


def test_t32_pi_falls_back_to_home_pi_agent(install):
    """T32 pi falls back to HOME/.pi/agent"""
    home = install.home
    install.run("--harness", "pi")
    install.check("unset variable install exits 0", "0", install.status)
    install.check(
        "prompt lands under HOME/.pi/agent", "yes", linked(home / ".pi" / "agent" / "AGENTS.md")
    )
    shutil.rmtree(home / ".pi")
    install.run_env("PI_CODING_AGENT_DIR", "", "--harness", "pi")
    install.check("empty variable install exits 0", "0", install.status)
    install.check(
        "empty variable counts as unset", "yes", linked(home / ".pi" / "agent" / "AGENTS.md")
    )


def test_t33_the_claude_target_comes_from_claude_config_dir(install):
    """T33 the claude target comes from CLAUDE_CONFIG_DIR"""
    install.run_env("CLAUDE_CONFIG_DIR", install.t, "--harness", "claude")
    install.check("env target install exits 0", "0", install.status)
    install.check(
        "prompt is installed under CLAUDE_CONFIG_DIR", "yes", linked(install.t / "CLAUDE.md")
    )
    install.check("home stays empty", "", install.snapshot(install.home))


def test_t34_claude_falls_back_to_home_claude(install):
    """T34 claude falls back to HOME/.claude"""
    home = install.home
    install.run("--harness", "claude")
    install.check("unset variable install exits 0", "0", install.status)
    install.check(
        "prompt lands under HOME/.claude", "yes", linked(home / ".claude" / "CLAUDE.md")
    )
    install.check(
        "no seed file is written",
        "",
        listing(home / ".claude", ("settings.json", "mcp.json")),
    )
    shutil.rmtree(home / ".claude")
    install.run_env("CLAUDE_CONFIG_DIR", "", "--harness", "claude")
    install.check("empty variable install exits 0", "0", install.status)
    install.check(
        "empty variable counts as unset", "yes", linked(home / ".claude" / "CLAUDE.md")
    )


def test_t35_copy_mode_writes_real_files_with_the_source_bytes(install):
    """T35 copy mode writes real files with the source bytes"""
    repo = install.repo_real
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("copy install exits 0", "0", install.status)
    install.check(
        "copy install produces the pi copy layout",
        install.expected_pi_copy_layout(repo),
        drop_manifest(install.snapshot(install.t)),
    )
    install.check("copy install creates no link", "", symlinks_under(install.t))
    install.check(
        "copied agent equals its source",
        "",
        diff_output("-r", f"{repo}/agents/demo/demo-agent", install.t / "agents" / "demo-agent"),
    )
    install.check(
        "copy install summary",
        "install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )
    install.check(
        "copy manifest records directories and file hashes",
        "yes",
        bytes_equal(install.manifest(), install.expected_pi_copy_manifest(repo).encode()),
    )


def test_t36_a_copy_mode_reinstall_changes_nothing(install):
    """T36 a copy-mode reinstall changes nothing"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("copy reinstall exits 0", "0", install.status)
    install.check("copy reinstall leaves the snapshot identical", before, install.snapshot(install.t))
    install.check(
        "copy reinstall reports only unchanged objects", "13", count_lines(install.stdout, "unchanged: ")
    )
    install.check(
        "copy reinstall summary",
        "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )


def test_t37_a_copy_mode_uninstall_restores_the_clean_target(install):
    """T37 a copy-mode uninstall restores the clean target"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("copy uninstall exits 0", "0", install.status)
    install.check("copy uninstall leaves the target empty", "", install.snapshot(install.t))
    install.check(
        "copy uninstall summary",
        f"uninstall: 13 remove, 0 absent, 0 keep; target {install.t}",
        tail_line(install.stdout),
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check(
        "second copy uninstall is a no-op",
        f"uninstall: nothing to uninstall; target {install.t}",
        command_output(install.stdout),
    )


def test_t38_uninstall_keeps_a_modified_copy(install):
    """T38 uninstall keeps a modified copy"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    copy = install.t / "agents" / "demo-agent" / "AGENT.md"
    with open(copy, "a", encoding="utf-8") as handle:
        handle.write("local edit\n")
    edited = install.cksum(copy)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with a modified copy exits 1", "1", install.status)
    install.check(
        "modified copy is reported kept",
        "keep: agents/demo-agent/AGENT.md (modified since install)",
        first_line(install.stdout, "keep: agents/demo-agent/AGENT.md"),
    )
    install.check(
        "its directory is reported kept",
        "keep: agents/demo-agent (not empty)",
        first_line(install.stdout, "keep: agents/demo-agent "),
    )
    install.check("modified copy bytes unchanged", edited, install.cksum(copy))
    install.check(
        "only the modified copy and its ancestors are left",
        f"D agents\nD agents/demo-agent\nF agents/demo-agent/AGENT.md {edited}",
        install.snapshot(install.t),
    )


def test_t39_a_reinstall_refreshes_an_unmodified_copy_whose_source_changed(install):
    """T39 a reinstall refreshes an unmodified copy whose source changed"""
    repo = install.repo_real
    notes = "agents/demo-agent/references/notes.md"
    install.run("--harness", "pi", "--copy", "--target", install.t)
    source = f"{repo}/agents/demo/demo-agent/references/notes.md"
    with open(source, "a", encoding="utf-8") as handle:
        handle.write("new source line\n")
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("refresh exits 0", "0", install.status)
    install.check(
        "refresh reports an update", f"update: {notes}", first_line(install.stdout, f"update: {notes}")
    )
    install.check(
        "refreshed copy equals the new source",
        "",
        diff_output("-r", f"{repo}/agents/demo/demo-agent", install.t / "agents" / "demo-agent"),
    )
    install.check(
        "refresh summary",
        "install: 0 create, 1 update, 12 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )
    recorded = next(
        (
            fields[2]
            for fields in manifest_fields(text_of(install.manifest()))
            if fields[1] == notes
        ),
        "",
    )
    install.check("manifest records the new hash", install.sha256_of(source), recorded)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check(
        "repeating the refresh changes nothing",
        "install: 0 create, 0 update, 13 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )


def test_t40_a_reinstall_never_overwrites_a_modified_copy(install):
    """T40 a reinstall never overwrites a modified copy"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    with open(install.t / "agents" / "demo-agent" / "AGENT.md", "a", encoding="utf-8") as handle:
        handle.write("local edit\n")
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("reinstall beside a modified copy exits 1", "1", install.status)
    install.check(
        "modified copy is reported skipped",
        "skip: agents/demo-agent/AGENT.md (modified since install)",
        first_line(install.stdout, "skip: agents/demo-agent/AGENT.md"),
    )
    install.check("reinstall leaves the snapshot identical", before, install.snapshot(install.t))
    install.check(
        "summary counts the skipped copy",
        "install: 0 create, 0 update, 12 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )


def test_t41_a_mode_change_is_refused(install):
    """T41 a mode change is refused"""
    install.run("--harness", "pi", "--target", install.t)
    linked_snapshot = install.snapshot(install.t)
    reason = "installed in another mode; run --uninstall first"
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("mode change exits 1", "1", install.status)
    install.check(
        "mode change leaves the links untouched", linked_snapshot, install.snapshot(install.t)
    )
    expected = "\n".join(
        [
            f"skip: AGENTS.md ({reason})",
            "unchanged: agents",
            f"skip: agents/demo-agent ({reason})",
            f"skip: agents/other-agent ({reason})",
            "unchanged: mcp.json",
            "unchanged: settings.json",
            "unchanged: skills",
            f"skip: skills/demo-skill ({reason})",
            "install: 0 create, 0 update, 4 unchanged, 0 present, 4 skip; "
            f"harness pi, mode copy, lang en, target {install.t}",
        ]
    )
    install.check("mode change report", expected, command_output(install.stdout))
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.run("--harness", "pi", "--copy", "--target", install.t)
    linked_snapshot = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t)
    install.check("copy to link change exits 1", "1", install.status)
    install.check(
        "copy to link change leaves the copies untouched", linked_snapshot, install.snapshot(install.t)
    )
    refused = [
        line
        for line in install.stdout.splitlines()
        if line.startswith("skip: ") and line.endswith(f" ({reason})")
    ]
    install.check(
        "copy to link change is refused with the same reason", "4", str(len(refused))
    )


def test_t29c_a_reinstall_skips_a_link_the_user_repointed(install):
    """T29c a reinstall skips a link the user re-pointed"""
    (install.tmp / "other").write_text("other", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t)
    (install.t / "AGENTS.md").unlink()
    os.symlink(install.tmp / "other", install.t / "AGENTS.md")
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--target", install.t)
    install.check("reinstall beside a re-pointed link exits 1", "1", install.status)
    install.check(
        "re-pointed link is reported skipped",
        "skip: AGENTS.md (modified since install)",
        first_line(install.stdout, "skip: AGENTS.md"),
    )
    install.check("re-pointed link is untouched", before, install.snapshot(install.t))
    install.check(
        "summary counts the skipped link",
        "install: 0 create, 0 update, 7 unchanged, 0 present, 1 skip; "
        f"harness pi, mode link, lang en, target {install.t}",
        tail_line(install.stdout),
    )


def test_t36b_the_copy_manifest_stays_in_byte_order_after_a_reinstall_recreates_records(install):
    """T36b the copy manifest stays in byte order after a reinstall recreates records"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    shutil.rmtree(install.t / "skills" / "demo-skill")
    (install.t / "agents" / "demo-agent" / "AGENT.md").unlink()
    (install.t / "settings.json").unlink()
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("copy reinstall after removals exits 0", "0", install.status)
    install.check(
        "copy reinstall recreates the removed objects",
        "install: 4 create, 0 update, 9 unchanged, 0 present, 0 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )
    fresh = install.tmp / "fresh"
    fresh.mkdir()
    install.run("--harness", "pi", "--copy", "--target", fresh)
    install.check(
        "copy manifest bytes equal those of a fresh install",
        "yes",
        bytes_equal(install.manifest(fresh), install.manifest().read_bytes()),
    )


def test_t36c_a_dry_run_in_copy_mode_prints_the_real_lines_and_writes_nothing(install):
    """T36c a dry run in copy mode prints the real lines and writes nothing"""
    install.run("--harness", "pi", "--copy", "--target", install.t, "--dry-run")
    install.check("copy dry run exits 0", "0", install.status)
    install.check("copy dry run leaves the target empty", "", install.snapshot(install.t))
    install.check(
        "copy dry run summary",
        "dry run install: 13 create, 0 update, 0 unchanged, 0 present, 0 skip; nothing written",
        tail_line(install.stdout),
    )
    dry = drop_last_line(install.stdout)
    real = install.tmp / "real"
    real.mkdir()
    install.run("--harness", "pi", "--copy", "--target", real)
    install.check(
        "copy dry run action lines equal the real run's", drop_last_line(install.stdout), dry
    )
    install.run("--harness", "pi", "--copy", "--target", real)
    with open(real / "agents" / "demo-agent" / "AGENT.md", "a", encoding="utf-8") as handle:
        handle.write("local edit\n")
    with open(
        install.repo / "agents" / "demo" / "demo-agent" / "references" / "notes.md",
        "a",
        encoding="utf-8",
    ) as handle:
        handle.write("new source line\n")
    installed = install.snapshot(real)
    install.run("--harness", "pi", "--copy", "--target", real, "--dry-run")
    install.check("copy dry run beside a modified copy exits 1", "1", install.status)
    install.check(
        "copy dry run of an update leaves the target unchanged", installed, install.snapshot(real)
    )
    dry = drop_last_line(install.stdout)
    install.run("--harness", "pi", "--copy", "--target", real)
    install.check(
        "copy dry run lines equal the real run's with an update and a skip",
        drop_last_line(install.stdout),
        dry,
    )
    reported = [
        line
        for line in dry.splitlines()
        if line.startswith("update: ") or line.startswith("skip: ")
    ]
    install.check("the update and the skip are both reported", "2", str(len(reported)))


def test_t37b_a_claude_copy_round_trip_leaves_the_target_empty(install):
    """T37b a claude copy round trip leaves the target empty"""
    repo = install.repo_real
    install.run("--harness", "claude", "--copy", "--target", install.t)
    install.check("claude copy install exits 0", "0", install.status)
    install.check(
        "claude copy install has no link and no seed file",
        "",
        "\n".join(
            filter(
                None,
                (
                    symlinks_under(install.t),
                    listing(install.t, ("settings.json", "mcp.json")),
                ),
            )
        ),
    )
    install.check(
        "claude copy install writes CLAUDE.md with the prompt bytes",
        "",
        diff_output(f"{repo}/harness/PROMPT.md", install.t / "CLAUDE.md"),
    )
    install.check(
        "claude copy agent equals its source",
        "",
        diff_output("-r", f"{repo}/skills/demo/demo-skill", install.t / "skills" / "demo-skill"),
    )
    install.run("--harness", "claude", "--target", install.t, "--uninstall")
    install.check("claude copy uninstall exits 0", "0", install.status)
    install.check("claude copy uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t53_an_unreadable_manifest_exits_2_with_nothing_written(install):
    """T53 an unreadable manifest exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    install.run("--harness", "pi", "--target", install.t)
    install.check("seed install exits 0", "0", install.status)
    before = install.snapshot(install.t)
    os.chmod(install.manifest(), 0o000)
    install.run("--harness", "pi", "--target", install.t)
    install.check("install with an unreadable manifest exits 2", "2", install.status)
    install.check(
        "install with an unreadable manifest names the error",
        "yes",
        has_line(install.stderr, "install: error: "),
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall with an unreadable manifest exits 2", "2", install.status)
    install.check(
        "uninstall with an unreadable manifest names the error",
        "yes",
        has_line(install.stderr, "install: error: "),
    )
    os.chmod(install.manifest(), 0o644)
    install.check(
        "an unreadable manifest leaves the target unchanged", before, install.snapshot(install.t)
    )


def test_t53b_an_unreadable_source_directory_exits_2_with_nothing_written(install):
    """T53b an unreadable source directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    skills = install.repo / "skills"
    os.chmod(skills, 0o000)
    install.run("--harness", "pi", "--target", install.t)
    os.chmod(skills, 0o755)
    install.check("an unreadable source directory exits 2", "2", install.status)
    install.check(
        "an unreadable source directory names the error",
        "yes",
        has_line(install.stderr, "install: error: "),
    )
    install.check("an unreadable source directory writes nothing", "", install.snapshot(install.t))


def test_t54_manifest_dests_differing_only_by_case_are_distinct(install):
    """T54 manifest dests differing only by case are distinct"""
    install.manifest().write_text(
        "# agentic-toolkit manifest v1\ndir\tskills/Foo\t-\ndir\tskills/foo\t-\n",
        encoding="utf-8",
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall", "--dry-run")
    install.check("case-distinct dests exit 0", "0", install.status)
    install.check(
        "case-distinct dests are both reported",
        "absent: skills/Foo\nabsent: skills/foo",
        sorted_lines(install.stdout, "absent: "),
    )
    install.check(
        "case-distinct dests report two absents",
        "yes",
        contains(install.stdout, "0 remove, 2 absent, 0 keep"),
    )


def test_t55_nothing_is_followed_through_a_symlinked_directory(install):
    """T55 nothing is followed through a symlinked directory"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    moved = install.tmp / "moved"
    shutil.move(str(install.t / "agents" / "demo-agent"), str(moved))
    os.symlink(moved, install.t / "agents" / "demo-agent")
    moved_snapshot = install.snapshot(moved)
    sources = install.snapshot(install.repo)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside a symlinked directory exits 1", "1", install.status)
    install.check(
        "uninstall keeps the link and every record below it",
        "4",
        count_regex(install.stdout, r"^keep: agents/demo-agent.* \(modified since install\)$"),
    )
    install.check(
        "uninstall leaves the symlink in place",
        "yes",
        "yes" if os.path.islink(install.t / "agents" / "demo-agent") else "no",
    )
    install.check(
        "uninstall leaves the moved copy untouched", moved_snapshot, install.snapshot(moved)
    )
    install.check("uninstall leaves the sources untouched", sources, install.snapshot(install.repo))


def test_t55b_a_link_replacing_a_copied_directory_drops_the_records_below_it(install):
    """T55b a link replacing a copied directory drops the records below it"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    shutil.rmtree(install.t / "agents" / "demo-agent")
    sources = install.snapshot(install.repo)
    install.run("--harness", "pi", "--target", install.t)
    install.check("link install over a copy install exits 1", "1", install.status)
    install.check(
        "no record is left below the new link",
        "0",
        count_regex(text_of(install.manifest()), r"^[a-z]*.agents/demo-agent/"),
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall exits 0", "0", install.status)
    install.check("uninstall leaves the sources untouched", sources, install.snapshot(install.repo))
    install.check("uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t55c_install_never_writes_through_a_symlinked_container(install):
    """T55c install never writes through a symlinked container"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    shutil.rmtree(install.t / "agents")
    foreign = install.tmp / "foreign"
    foreign.mkdir()
    os.symlink(foreign, install.t / "agents")
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check(
        "install beside a recorded container replaced by a symlink exits 1", "1", install.status
    )
    install.check(
        "the replaced container is reported skipped",
        "skip: agents (modified since install)",
        sorted_lines(install.stdout, "skip: "),
    )
    install.check("nothing is written through the symlink", "", install.snapshot(foreign))
    install.check(
        "summary counts the skipped container",
        "install: 0 create, 0 update, 6 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )


def test_t55d_a_file_replacing_a_copied_directory_drops_the_records_below_it(install):
    """T55d a file replacing a copied directory drops the records below it"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    shutil.rmtree(install.t / "agents" / "demo-agent" / "references")
    source = install.repo / "agents" / "demo" / "demo-agent" / "references"
    shutil.rmtree(source)
    source.write_text("now a file\n", encoding="utf-8")
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("reinstall with a file where a directory was exits 0", "0", install.status)
    install.check(
        "the new file is recorded",
        "1",
        count_regex(text_of(install.manifest()), r"^file.agents/demo-agent/references."),
    )
    install.check(
        "no record is left below the new file",
        "0",
        count_regex(text_of(install.manifest()), r"^[a-z]*.agents/demo-agent/references/"),
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall exits 0", "0", install.status)
    install.check("uninstall leaves no absent record", "0", count_lines(install.stdout, "absent: "))
    install.check("uninstall leaves the target empty", "", install.snapshot(install.t))


def test_t56_a_directory_replaced_by_a_file_is_skipped_with_its_children(install):
    """T56 a directory replaced by a file is skipped with its children"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    references = install.t / "agents" / "demo-agent" / "references"
    shutil.rmtree(references)
    references.write_text("mine", encoding="utf-8")
    before = install.snapshot(install.t)
    install.run("--harness", "pi", "--copy", "--target", install.t, "--dry-run")
    install.check("dry run beside a replaced directory exits 1", "1", install.status)
    dry = drop_last_line(install.stdout)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("install beside a replaced directory exits 1", "1", install.status)
    install.check("dry run action lines equal the real run's", drop_last_line(install.stdout), dry)
    install.check(
        "the replaced directory is reported skipped",
        "yes",
        has_exact_line(install.stdout, "skip: agents/demo-agent/references (modified since install)"),
    )
    install.check(
        "children of the skipped directory print no line",
        "0",
        count_regex(install.stdout, r"^[a-z]*: agents/demo-agent/references/"),
    )
    install.check(
        "summary counts one skip",
        "install: 0 create, 0 update, 11 unchanged, 0 present, 1 skip; "
        f"harness pi, mode copy, lang en, target {install.t}",
        tail_line(install.stdout),
    )
    install.check(
        "install writes nothing beyond the user's file", before, install.snapshot(install.t)
    )
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside a replaced directory exits 1", "1", install.status)
    install.check("uninstall keeps the user's file", "mine", text_of(references))
    install.check(
        "uninstall reports the user's file kept",
        "yes",
        has_exact_line(
            install.stdout, "keep: agents/demo-agent/references (modified since install)"
        ),
    )


def test_t56b_a_directory_replaced_by_a_symlink_is_skipped_with_its_children(install):
    """T56b a directory replaced by a symlink is skipped with its children"""
    install.run("--harness", "pi", "--copy", "--target", install.t)
    moved = install.tmp / "moved"
    shutil.move(str(install.t / "agents" / "demo-agent"), str(moved))
    os.symlink(moved, install.t / "agents" / "demo-agent")
    moved_snapshot = install.snapshot(moved)
    install.run("--harness", "pi", "--copy", "--target", install.t, "--dry-run")
    install.check("dry run beside a symlinked directory exits 1", "1", install.status)
    dry = drop_last_line(install.stdout)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("install beside a symlinked directory exits 1", "1", install.status)
    install.check("dry run action lines equal the real run's", drop_last_line(install.stdout), dry)
    install.check(
        "the symlinked directory is reported skipped",
        "yes",
        has_exact_line(install.stdout, "skip: agents/demo-agent (modified since install)"),
    )
    install.check(
        "children of the skipped directory print no line",
        "1",
        count_regex(install.stdout, r"^[a-z]*: agents/demo-agent"),
    )
    install.check(
        "install leaves the moved copy untouched", moved_snapshot, install.snapshot(moved)
    )


def test_t57_a_clone_path_with_glob_characters_installs_like_a_plain_path(install):
    """T57 a clone path with glob characters installs like a plain path"""
    bracket = install.tmp / "repo[1]"
    shutil.copytree(install.repo, bracket, symlinks=True)
    plain_repo = install.repo_real
    bracket_repo = os.path.realpath(bracket)
    for mode in ("copy", "link"):
        copy_flag = ["--copy"] if mode == "copy" else []
        plain_t = install.tmp / f"plain-{mode}"
        bracket_t = install.tmp / f"bracket-{mode}"
        plain_t.mkdir()
        bracket_t.mkdir()
        install.script = install.repo / "scripts" / "install.sh"
        install.run("--harness", "pi", *copy_flag, "--target", plain_t)
        plain_snapshot = drop_manifest(install.snapshot(plain_t)).replace(plain_repo, "<repo>")
        plain_manifest = text_of(install.manifest(plain_t)).replace(plain_repo, "<repo>")
        plain_report = install.normalize_report(plain_t, install.stdout)
        install.script = bracket / "scripts" / "install.sh"
        install.run("--harness", "pi", *copy_flag, "--target", bracket_t)
        install.check(f"{mode} install from a bracketed clone exits 0", "0", install.status)
        install.check(
            f"{mode} install from a bracketed clone leaves the plain snapshot",
            plain_snapshot,
            drop_manifest(install.snapshot(bracket_t)).replace(bracket_repo, "<repo>"),
        )
        install.check(
            f"{mode} install from a bracketed clone writes the plain manifest",
            plain_manifest,
            text_of(install.manifest(bracket_t)).replace(bracket_repo, "<repo>"),
        )
        install.check(
            f"{mode} install from a bracketed clone reports the plain lines",
            plain_report,
            install.normalize_report(bracket_t, install.stdout),
        )
        install.check(
            f"{mode} install from a bracketed clone installs something",
            "yes",
            "yes" if plain_snapshot else "no",
        )


def test_t58_an_unreadable_artifact_directory_exits_2_with_nothing_written(install):
    """T58 an unreadable artifact directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install, "directory", "agents/tools/other-agent")


def test_t59_an_unreadable_nested_source_file_exits_2_with_nothing_written(install):
    """T59 an unreadable nested source file exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install, "file", "agents/demo/demo-agent/references/notes.md")


def test_t60_an_unreadable_nested_source_directory_exits_2_with_nothing_written(install):
    """T60 an unreadable nested source directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install, "directory", "agents/demo/demo-agent/references")


def test_t61_an_unrecorded_symlinked_container_is_installed_through(install):
    """T61 an unrecorded symlinked container is installed through"""
    other = install.tmp / "other"
    for copy_flag in ("--copy", ""):
        shutil.rmtree(install.t, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)
        install.t.mkdir()
        other.mkdir()
        os.symlink(other, install.t / "agents")
        before_target = install.snapshot(install.t)
        flag = [copy_flag] if copy_flag else []
        install.run("--harness", "pi", *flag, "--target", install.t)
        install.check(
            f"[{copy_flag}] install beside an unrecorded symlinked container exits 0",
            "0",
            install.status,
        )
        install.check(
            f"[{copy_flag}] the symlinked container is reported present",
            "present: agents",
            first_line(install.stdout, "present: agents"),
        )
        install.check(
            f"[{copy_flag}] both entries are created through the symlink",
            "yes",
            "yes"
            if (other / "demo-agent").exists() and (other / "other-agent").exists()
            else "no",
        )
        install.check(
            f"[{copy_flag}] the container itself is not recorded",
            "0",
            count_regex(text_of(install.manifest()), r"^dir.agents.-$"),
        )
        install.check(
            f"[{copy_flag}] no entry is skipped", "0", count_lines(install.stdout, "skip: ")
        )
        before_other = install.snapshot(other)
        install.run("--harness", "pi", *flag, "--target", install.t)
        install.check(f"[{copy_flag}] reinstall exits 0", "0", install.status)
        install.check(
            f"[{copy_flag}] reinstall creates nothing",
            "0",
            count_lines(install.stdout, "create: "),
        )
        install.check(
            f"[{copy_flag}] reinstall leaves the symlinked directory unchanged",
            before_other,
            install.snapshot(other),
        )
        install.run("--harness", "pi", "--target", install.t, "--uninstall")
        install.check(f"[{copy_flag}] uninstall exits 0", "0", install.status)
        install.check(
            f"[{copy_flag}] uninstall keeps the container symlink",
            "yes",
            "yes" if os.path.islink(install.t / "agents") else "no",
        )
        install.check(
            f"[{copy_flag}] uninstall leaves the symlinked directory empty",
            "",
            install.snapshot(other),
        )
        install.check(
            f"[{copy_flag}] uninstall restores the target",
            before_target,
            install.snapshot(install.t),
        )


def test_t62_a_signal_between_create_and_record_leaves_no_unrecorded_object(install):
    """T62 a signal between create and record leaves no unrecorded object"""
    shim = install.tmp / "shim"
    shim.mkdir()
    cp = shim / "cp"
    cp.write_text(
        "#!/bin/sh\n"
        'case "$2" in */demo-agent/AGENT.md) kill -TERM "$PPID" ;; esac\n'
        f'exec {shutil.which("cp")} "$@"\n',
        encoding="utf-8",
    )
    os.chmod(cp, 0o755)
    install.run(
        "--harness",
        "pi",
        "--copy",
        "--target",
        install.t,
        env={"PATH": f"{shim}:{os.environ['PATH']}"},
    )
    install.check("an interrupted install exits 2", "2", install.status)
    install.check(
        "an interrupted install says so",
        "install: error: interrupted",
        command_output(install.stderr),
    )
    install.check(
        "the object copied when the signal arrived exists",
        "yes",
        "yes" if (install.t / "agents" / "demo-agent" / "AGENT.md").is_file() else "no",
    )
    install.check(
        "the loop stopped before the next entry",
        "no",
        "yes" if (install.t / "agents" / "other-agent").exists() else "no",
    )
    install.check(
        "the manifest lists every object on disk",
        disk_dests(install.t),
        manifest_dests(install, install.t),
    )
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("a rerun after the interruption exits 0", "0", install.status)
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall after the interruption exits 0", "0", install.status)
    install.check(
        "uninstall after the interruption leaves the target empty", "", install.snapshot(install.t)
    )


def test_t63_an_unreadable_category_directory_exits_2_with_nothing_written(install):
    """T63 an unreadable category directory exits 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install, "directory", "agents/demo")
    check_unreadable_source(install, "directory", "skills/demo")


def test_t64_unreadable_skill_sources_exit_2_with_nothing_written(install):
    """T64 unreadable skill sources exit 2 with nothing written"""
    if os.geteuid() == 0:
        return
    check_unreadable_source(install, "directory", "skills/demo/demo-skill")
    check_unreadable_source(install, "file", "skills/demo/demo-skill/SKILL.md")


def test_t65_hidden_categories_are_neither_planned_nor_checked(install):
    """T65 hidden categories are neither planned nor checked"""
    if os.geteuid() == 0:
        return
    for container in ("agents", "skills"):
        artifact = install.repo / container / ".hidden" / "hid-artifact"
        artifact.mkdir(parents=True)
        (artifact / "AGENT.md").write_text("x\n", encoding="utf-8")
        (artifact / "SKILL.md").write_text("x\n", encoding="utf-8")
        os.chmod(install.repo / container / ".hidden", 0o000)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    for container in ("agents", "skills"):
        hidden = install.repo / container / ".hidden"
        os.chmod(hidden, os.stat(hidden).st_mode | 0o700)
    install.check("an unreadable hidden category does not fail the install", "0", install.status)
    install.check(
        "nothing from a hidden category is installed",
        "0",
        count_matching(install.snapshot(install.t), ("hid-artifact",)),
    )
    install.check(
        "the visible artifacts are installed",
        "yes",
        "yes"
        if (install.t / "agents" / "demo-agent" / "AGENT.md").is_file()
        and (install.t / "skills" / "demo-skill" / "SKILL.md").is_file()
        else "no",
    )


def test_t66_an_unset_home_without_a_target_exits_2(install):
    """T66 an unset home without a target exits 2"""
    for harness in ("pi", "claude"):
        install.run_no_home("--harness", harness)
        install.check(f"[{harness}] no home and no target exits 2", "2", install.status)
        install.check(
            f"[{harness}] no home and no target names the cause",
            "install: error: HOME is not set; pass --target DIR",
            command_output(install.stderr),
        )
        install.check(
            f"[{harness}] no home and no target prints no report line",
            "",
            command_output(install.stdout),
        )
        install.check(
            f"[{harness}] no home and no target creates nothing in the working directory",
            "",
            install.snapshot(install.tmp / "cwd"),
        )
        install.run_no_home("--harness", harness, "--dry-run")
        install.check(f"[{harness}] the dry run exits 2 as well", "2", install.status)
    install.run_no_home("--target", install.t)
    install.check("an explicit target needs no home", "0", install.status)
    install.check(
        "an explicit target installs the prompt",
        "yes",
        "yes" if (install.t / "AGENTS.md").exists() else "no",
    )


def test_t67_backslashes_in_names_are_reported_and_handled_verbatim(install):
    """T67 backslashes in names are reported and handled verbatim"""
    rel = "agents/demo-agent/references"
    (install.repo / "agents" / "demo" / "demo-agent" / "references" / "note\\tfile.md").write_text(
        "x\n", encoding="utf-8"
    )
    install.run("--harness", "pi", "--copy", "--target", install.t)
    install.check("install of a source named with a backslash exits 0", "0", install.status)
    install.check(
        "the report names the backslash file verbatim",
        "yes",
        has_exact_line(install.stdout, f"create: {rel}/note\\tfile.md"),
    )
    install.check(
        "the manifest names the backslash file verbatim",
        "1",
        str(
            sum(
                1
                for fields in manifest_fields(text_of(install.manifest()))
                if fields[1] == f"{rel}/note\\tfile.md"
            )
        ),
    )
    (install.t / rel / "\\cnote.md").write_text("mine", encoding="utf-8")
    install.run("--harness", "pi", "--target", install.t, "--uninstall")
    install.check("uninstall beside a foreign backslash file exits 0", "0", install.status)
    install.check(
        "the directory holding the foreign backslash file is kept as not empty",
        "yes",
        has_exact_line(install.stdout, f"keep: {rel} (not empty)"),
    )
    install.check(
        "the backslash source file is removed verbatim",
        "yes",
        has_exact_line(install.stdout, f"remove: {rel}/note\\tfile.md"),
    )
    install.check(
        "the foreign backslash file survives",
        "mine",
        text_of(install.t / rel / "\\cnote.md"),
    )


def test_t68_a_tab_in_the_clone_path_exits_2_before_the_target_is_created(install):
    """T68 a tab in the clone path exits 2 before the target is created"""
    tab_repo = install.tmp / "re\tpo"
    fresh = install.tmp / "fresh-target"
    shutil.copytree(install.repo, tab_repo, symlinks=True)
    install.script = tab_repo / "scripts" / "install.sh"
    for dry_flag in ("", "--dry-run"):
        shutil.rmtree(fresh, ignore_errors=True)
        flag = [dry_flag] if dry_flag else []
        install.run("--harness", "pi", *flag, "--target", fresh)
        install.check(f"[{dry_flag}] a tab in the clone path exits 2", "2", install.status)
        install.check(
            f"[{dry_flag}] a tab in the clone path names the error",
            "1",
            count_lines(install.stderr, "install: error: path contains a tab or newline: "),
        )
        install.check(
            f"[{dry_flag}] a tab in the clone path prints no report line",
            "",
            command_output(install.stdout),
        )
        install.check(
            f"[{dry_flag}] the target is not created", "no", "yes" if fresh.exists() else "no"
        )
    install.run("--harness", "pi", "--target", fresh)
    install.check(
        "the error names the offending source path",
        "1",
        count_matching(install.stderr, ("re\tpo/harness/PROMPT.md",)),
    )


def test_t69_a_dangling_symlink_target_exits_2_in_every_run(install):
    """T69 a dangling symlink target exits 2 in every run"""
    dangling = install.tmp / "dangling"
    nowhere = install.tmp / "nowhere"
    os.symlink(nowhere, dangling)
    for flag_name in ("", "--dry-run", "--uninstall"):
        flag = [flag_name] if flag_name else []
        install.run("--harness", "pi", *flag, "--target", dangling)
        install.check(f"[{flag_name}] a dangling symlink target exits 2", "2", install.status)
        install.check(
            f"[{flag_name}] a dangling symlink target names the error",
            f"install: error: target is not a directory: {dangling}",
            command_output(install.stderr),
        )
        install.check(
            f"[{flag_name}] a dangling symlink target prints no report line",
            "",
            command_output(install.stdout),
        )
        install.check(
            f"[{flag_name}] the symlink is left dangling",
            "yes",
            "yes" if os.path.islink(dangling) and not nowhere.exists() else "no",
        )


def test_t70_a_manifest_write_failure_exits_2_and_names_the_cause(install):
    """T70 a manifest write failure exits 2 and names the cause"""
    if os.geteuid() == 0:
        return
    shutil.copy(install.repo / "harness" / "PROMPT.md", install.t / "AGENTS.md")
    (install.t / "settings.json").write_text("{}\n", encoding="utf-8")
    (install.t / "mcp.json").write_text("{}\n", encoding="utf-8")
    (install.t / "agents").mkdir()
    (install.t / "skills").mkdir()
    os.chmod(install.t, 0o555)
    install.run("--harness", "pi", "--copy", "--target", install.t)
    os.chmod(install.t, 0o755)
    install.check("an unwritable manifest exits 2", "2", install.status)
    install.check(
        "an unwritable manifest is named on stderr",
        "1",
        count_lines(install.stderr, "install: error: cannot write the manifest"),
    )
    install.check(
        "no manifest is left behind",
        "no",
        "yes" if install.manifest().exists() else "no",
    )


def test_t71_a_manifest_with_a_utf8_bom_is_rejected(install):
    """T71 a manifest with a UTF-8 BOM is rejected"""
    install.manifest().write_bytes(
        "\ufeff# agentic-toolkit manifest v1\ndir\tagents\t-\n".encode("utf-8")
    )
    before = install.snapshot(install.t)
    for flag_name in ("", "--dry-run", "--uninstall"):
        flag = [flag_name] if flag_name else []
        install.run("--harness", "pi", "--copy", *flag, "--target", install.t)
        install.check(f"[{flag_name}] a manifest with a BOM exits 2", "2", install.status)
        install.check(
            f"[{flag_name}] a manifest with a BOM is reported malformed",
            "1",
            count_lines(install.stderr, "install: error: unreadable or malformed manifest: "),
        )
        install.check(
            f"[{flag_name}] a manifest with a BOM leaves the target unchanged",
            before,
            install.snapshot(install.t),
        )


def test_t72_the_script_run_through_a_symlink_resolves_the_clone(install):
    """T72 the script run through a symlink resolves the clone"""
    repo_real = install.repo_real
    bin1 = install.tmp / "bin"
    bin2 = install.tmp / "bin2"
    bin1.mkdir()
    bin2.mkdir()
    os.symlink(install.repo / "scripts" / "install.sh", bin1 / "agentic-install")
    os.symlink("../repo/scripts/install.sh", bin2 / "agentic-install")
    os.symlink(bin2 / "agentic-install", bin1 / "chained")
    for link in ("bin/agentic-install", "bin2/agentic-install", "bin/chained"):
        shutil.rmtree(install.t)
        install.t.mkdir()
        install.script = install.tmp / link
        install.run("--harness", "pi", "--target", install.t)
        install.check(f"[{link}] install through a symlink exits 0", "0", install.status)
        install.check(
            f"[{link}] the prompt link points into the clone",
            f"{repo_real}/harness/PROMPT.md",
            read_link(install.t / "AGENTS.md"),
        )
        install.check(
            f"[{link}] the agents are linked from the clone",
            f"{repo_real}/agents/demo/demo-agent",
            read_link(install.t / "agents" / "demo-agent"),
        )
        install.run("--harness", "pi", "--target", install.t, "--uninstall")
        install.check(f"[{link}] uninstall through a symlink exits 0", "0", install.status)
        install.check(
            f"[{link}] uninstall through a symlink leaves the target empty",
            "",
            install.snapshot(install.t),
        )
