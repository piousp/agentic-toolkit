"""Cases for repo_cache.py in skills/coding/pablo-code-review/scripts."""

import subprocess
from pathlib import Path

import pytest

from code_review.helpers import git
from support.trees import write_files

CLASSIFY = (
    ("fatal: No space left on device", "disk"),
    ("remote: Disk quota exceeded", "disk"),
    ("fatal: could not read Username: terminal prompts disabled", "auth"),
    ("error: Authentication failed for remote", "auth"),
    ("fatal: repository not found", "not_found"),
    ("fatal: the requested ref does not exist", "not_found"),
    ("fatal: 'nope.git' does not appear to be a git repository", "not_found"),
    ("fatal: couldn't find remote ref refs/pull/9/head", "not_found"),
    ("fatal: no such ref", "not_found"),
    ("fatal: unable to access remote: Could not resolve host", "network"),
    ("fatal: Connection reset by peer", "network"),
    ("fatal: TRANSPORT ERROR: SSL certificate problem", "network"),
    ("fatal: something else went wrong", "other"),
)
UNSAFE = ("..", "", "acme/widget", ".git")


@pytest.fixture
def cache(cr_scripts):
    """The repo_cache module of the skill, imported with its scripts directory on sys.path."""
    import repo_cache

    return repo_cache


@pytest.fixture(scope="module")
def remote(tmp_path_factory):
    """A bare remote whose refs/pull/1/head names the first commit, and the id of the second one."""
    root = tmp_path_factory.mktemp("repo-cache-remote")
    source = root / "source"
    bare = root / "remote.git"
    source.mkdir()
    git(source, "init", "-q")
    write_files(source, {"a.txt": "one\n"})
    git(source, "add", "-A")
    git(source, "commit", "-q", "-m", "one")
    sha = git(source, "rev-parse", "HEAD").strip()
    git(root, "clone", "-q", "--bare", str(source), str(bare))
    git(bare, "update-ref", "refs/pull/1/head", sha)
    write_files(source, {"b.txt": "two\n"})
    git(source, "add", "-A")
    git(source, "commit", "-q", "-m", "two")
    moved = git(source, "rev-parse", "HEAD").strip()
    return {"root": root, "url": f"file://{bare}", "sha": sha, "moved": moved}


def staging_dirs(path):
    """The staging directories a clone of `path` left beside it."""
    return [entry.name for entry in path.parent.iterdir() if entry.name.startswith(".staging-")]


def head_of(path):
    """The commit id HEAD names in the clone at `path`."""
    return git(path, "rev-parse", "HEAD").strip()


def test_repo_dir_maps_host_org_and_repo_under_the_root(cache):
    """pablo-code-review repo_cache: repo_dir maps host, org and repo under the root and rejects an unsafe segment"""
    path = cache.repo_dir("github.com", "acme", "widget", Path("cache"))

    assert str(path) == "cache/repos/github.com/acme/widget", f"got {path}, want cache/repos/github.com/acme/widget"


@pytest.mark.parametrize("segment", UNSAFE)
def test_repo_dir_rejects_an_unsafe_segment(cache, segment):
    """pablo-code-review repo_cache: repo_dir maps host, org and repo under the root and rejects an unsafe segment"""
    with pytest.raises(cache.RepoError) as raised:
        cache.repo_dir("github.com", segment, "widget", Path("cache"))

    message = str(raised.value)
    assert message == f"invalid path segment: {segment!r}", f"{segment!r} -> {message}"


@pytest.mark.parametrize("stderr,category", CLASSIFY)
def test_classify_reads_one_category_from_a_canonical_stderr_line(cache, stderr, category):
    """pablo-code-review repo_cache: classify reads one category from each canonical stderr line"""
    read = cache.classify(stderr)

    assert read == category, f"{stderr} -> {read}, want {category}"


def test_ensure_head_clones_the_remote_at_the_fetched_head(cache, tmp_path, remote):
    """pablo-code-review repo_cache: ensure_head clones, verifies the fetched head, reuses the clone and refuses a moved PR"""
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["sha"])

    assert path.name == "widget", f"path={path.name}, want widget"
    assert head_of(path) == remote["sha"], f"head={head_of(path)}, want {remote['sha']}"
    assert staging_dirs(path) == [], f"staging={staging_dirs(path)}, want none"


def test_ensure_head_leaves_the_clone_detached(cache, tmp_path, remote):
    """pablo-code-review repo_cache: ensure_head clones, verifies the fetched head, reuses the clone and refuses a moved PR"""
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["sha"])
    symbolic = subprocess.run(["git", "-C", str(path), "symbolic-ref", "-q", "HEAD"], capture_output=True)

    assert symbolic.returncode != 0, f"detached=0; symbolic-ref said {symbolic.stdout.decode()!r}"


def test_ensure_head_reuses_the_clone_it_finds(cache, tmp_path, remote):
    """pablo-code-review repo_cache: ensure_head clones, verifies the fetched head, reuses the clone and refuses a moved PR"""
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["sha"])
    (path / "witness").write_text("kept\n", encoding="utf-8")
    cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["sha"])

    assert (path / "witness").is_file(), "kept=0; the second call replaced the clone"
    assert staging_dirs(path) == [], f"staging={staging_dirs(path)}, want none"


def test_ensure_head_refuses_a_moved_pr(cache, tmp_path, remote):
    """pablo-code-review repo_cache: ensure_head clones, verifies the fetched head, reuses the clone and refuses a moved PR"""
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["sha"])
    with pytest.raises(cache.RepoError) as raised:
        cache.ensure_head(remote["url"], path, "refs/pull/1/head", remote["moved"])

    message = str(raised.value)
    assert "moved" in message and remote["sha"] in message and remote["moved"] in message, message


def test_a_failed_fetch_names_the_remote_and_the_ref(cache, tmp_path, remote, monkeypatch):
    """pablo-code-review repo_cache: a failed fetch names the remote in the cured phrase and names the ref, never the raw stderr"""
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    with pytest.raises(cache.RepoError) as raised:
        cache.ensure_head(remote["url"], path, "refs/pull/99/head", "0" * 40)

    message = str(raised.value)
    assert message == f"the remote or the ref does not exist: {remote['url']} (ref refs/pull/99/head)", message
    assert "fatal:" not in message, message


def test_a_failed_clone_names_the_remote_and_the_gh_action(cache, tmp_path, remote, monkeypatch):
    """pablo-code-review repo_cache: a failed clone names the remote and, for a credential failure, the gh action"""
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    path = cache.repo_dir("local", "acme", "widget", tmp_path / "cache")
    missing = f"file://{remote['root']}/nope.git"
    with pytest.raises(cache.RepoError) as raised:
        cache.ensure_head(missing, path, "refs/pull/1/head", "0" * 40)

    message = str(raised.value)
    cure = "git could not authenticate against the remote: {remote} (check gh auth status and gh auth setup-git)"
    assert message == cure.format(remote=missing), message
    assert "fatal:" not in message, message


def test_a_failed_clone_reads_the_same_class_under_the_caller_locale(cache, tmp_path, remote, monkeypatch):
    """pablo-code-review repo_cache: a failed clone reads the same stderr class under the caller locale and under the C locale"""
    missing = f"file://{remote['root']}/nope.git"

    def clone_message(directory):
        """The message of the RepoError a clone of a remote that does not exist raises."""
        with pytest.raises(cache.RepoError) as raised:
            cache.ensure_head(
                missing,
                cache.repo_dir("local", "acme", "widget", Path(directory)),
                "refs/pull/1/head",
                "0" * 40,
            )
        return str(raised.value)

    monkeypatch.setenv("LC_ALL", "es_AR.utf8")
    monkeypatch.setenv("LANG", "es_AR.utf8")
    spanish = clone_message(tmp_path / "cache-locale-es")
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("LANG", "C")
    latin = clone_message(tmp_path / "cache-locale-c")

    assert spanish == latin, f"spanish={spanish!r} latin={latin!r}"
    cure = "git could not authenticate against the remote: {remote} (check gh auth status and gh auth setup-git)"
    assert spanish == cure.format(remote=missing), spanish
