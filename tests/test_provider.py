# Copyright FuseSoC contributors
# Licensed under the 2-Clause BSD License, see LICENSE for details.
# SPDX-License-Identifier: BSD-2-Clause

import os
import shutil
import subprocess
import tempfile

import pytest
from test_common import tests_dir

from fusesoc.capi2.coreparser import Core2Parser
from fusesoc.core import Core

cores_root = os.path.join(tests_dir, "cores")


@pytest.mark.network
def test_git_provider():
    cache_root = tempfile.mkdtemp("git_")
    core = Core(
        Core2Parser(), os.path.join(cores_root, "misc", "gitcore.core"), cache_root
    )

    core.setup()

    for f in [
        "LICENSE",
        "README.md",
        "wb_common.core",
        "wb_common.v",
        "wb_common_params.v",
    ]:
        assert os.path.isfile(os.path.join(core.files_root, f))


@pytest.mark.network
def test_github_provider():
    cache_root = tempfile.mkdtemp("github_")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "vlog_tb_utils", "vlog_tb_utils-1.1.core"),
        cache_root,
    )

    core.setup()

    for f in [
        "LICENSE",
        "vlog_functions.v",
        "vlog_tap_generator.v",
        "vlog_tb_utils.core",
        "vlog_tb_utils.v",
    ]:
        assert os.path.isfile(os.path.join(core.files_root, f))
        ref_dir = os.path.join(os.path.dirname(__file__), __name__)
        f = "vlog_functions.v"
    with (
        open(os.path.join(ref_dir, f)) as fref,
        open(os.path.join(core.files_root, f)) as fgen,
    ):
        assert fref.read() == fgen.read(), f


@pytest.mark.skipif(shutil.which("svn") is None, reason="Subversion not installed")
def test_svn_provider():
    cache_root = tempfile.mkdtemp("svn_")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "misc", "svn.core"),
        cache_root,
    )

    core.setup()
    assert os.path.isfile(os.path.join(core.files_root, "gtkwave.desktop"))


@pytest.mark.skip(reason="Problems connecting to OpenCores SVN")
def test_opencores_provider():
    cache_root = tempfile.mkdtemp("opencores_")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "misc", "opencorescore.core"),
        cache_root,
    )

    core.setup()

    assert os.path.isfile(os.path.join(core.files_root, "tap_defines.v"))
    assert os.path.isfile(os.path.join(core.files_root, "tap_top.v"))


@pytest.mark.network
def test_url_provider():
    cores_root = os.path.join(tests_dir, "capi2_cores", "providers")

    for corename in ["url_simple", "url_simple_with_user_agent", "url_tar", "url_zip"]:
        cache_root = tempfile.mkdtemp(prefix="url_")
        core = Core(
            Core2Parser(), os.path.join(cores_root, corename + ".core"), cache_root
        )
        core.setup()
        assert os.path.isfile(os.path.join(core.files_root, "file.v"))


def test_url_provider_user_agent(monkeypatch, tmp_path):
    from fusesoc.provider.url import Url

    cores_root = os.path.join(tests_dir, "capi2_cores", "providers")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "url_simple_with_user_agent.core"),
        str(tmp_path),
    )
    calls = []
    monkeypatch.setattr(Url, "_download", lambda *args: calls.append(args))
    core.provider._checkout(str(tmp_path / "out"))
    assert calls[0][3] == "FuseSoC"


def test_url_provider_no_verify_cert(monkeypatch, tmp_path):
    import ssl
    import urllib.request

    from fusesoc.provider.url import Url

    cores_root = os.path.join(tests_dir, "capi2_cores", "providers")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "url_simple_no_verify_cert.core"),
        str(tmp_path),
    )
    # Saved before the checkout: neither it nor the download may replace it
    default_context = ssl._create_default_https_context
    calls = []
    with monkeypatch.context() as m:
        m.setattr(Url, "_download", lambda *args: calls.append(args))
        core.provider._checkout(str(tmp_path / "out"))
    assert calls[0][4] is False

    # Record the request and context of each download
    urlopen = urllib.request.urlopen
    opened = []

    def recording_urlopen(request, context):
        opened.append((request, context))
        return urlopen(request, context=context)

    monkeypatch.setattr(urllib.request, "urlopen", recording_urlopen)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    os.mkdir(tmp_path / "tmp")
    url = "file://" + os.path.join(tests_dir, "test_provider", "file.v")
    Url._download(url, str(tmp_path / "simple"), "simple", "FuseSoC", False)
    Url._download(url, str(tmp_path / "verified"), "simple", "FuseSoC", True)
    assert os.path.isfile(tmp_path / "simple" / "file.v")
    # Only the download with verify_cert false skips certificate checks
    (request, unverified), (_, verified) = opened
    assert unverified.verify_mode == ssl.CERT_NONE
    assert verified is None
    assert request.get_header("User-agent") == "FuseSoC"
    assert ssl._create_default_https_context is default_context
    # The downloaded copy is gone once it is in place
    assert os.listdir(tmp_path / "tmp") == []


def test_url_download_truncated(monkeypatch, tmp_path):
    import io
    import urllib.request

    from fusesoc.provider.url import Url

    # A response whose connection closed after 3 of 10 bytes
    response = io.BytesIO(b"abc")
    response.headers = {"Content-Length": "10"}

    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kw: response)
    with pytest.raises(RuntimeError, match="Got 3 of 10 bytes"):
        Url._download("http://x/file.v", str(tmp_path / "out"), "simple")
    assert not os.path.exists(tmp_path / "out")

    # A malformed Content-Length is a download error too, not a ValueError
    response = io.BytesIO(b"abc")
    response.headers = {"Content-Length": "3, 3"}
    with pytest.raises(RuntimeError, match="Failed to download"):
        Url._download("http://x/file.v", str(tmp_path / "out"), "simple")


def test_uncachable():
    cores_root = os.path.join(tests_dir, "capi2_cores", "misc")
    cache_root = tempfile.mkdtemp("uncachable_")
    core = Core(Core2Parser(), os.path.join(cores_root, "uncachable.core"), cache_root)
    assert core.cache_status() == "outofdate"


@pytest.mark.skip(reason="Problems connecting to OpenCores SVN")
def test_cachable():
    cache_root = tempfile.mkdtemp("opencores_")
    core = Core(
        Core2Parser(),
        os.path.join(cores_root, "misc", "opencorescore.core"),
        cache_root,
    )
    assert core.cache_status() == "empty"
    core.setup()
    assert core.cache_status() == "downloaded"


# The hash of `tests/test_provider/file.tar.gz`.
FILE_TAR_SHA256 = "ad12e833bedfc2833e7e57315c1a68ba282ddcbe157c8f84ecb68dc3d69fc063"


def _url_core(tmp_path, sha256):
    """A `url` core downloading `file.tar.gz` over file://, with the given hash."""
    url = "file://" + os.path.join(tests_dir, "test_provider", "file.tar.gz")
    core_file = tmp_path / "url_sha.core"
    core_file.write_text(
        "CAPI=2:\nname: ::url_sha:0\n"
        f"provider: {{name: url, filetype: tar, url: '{url}', sha256: '{sha256}'}}\n"
    )
    return Core(Core2Parser(), str(core_file), str(tmp_path / "cache"))


def test_url_provider_sha256_matches(tmp_path):
    # The hash is case-insensitive.
    core = _url_core(tmp_path, FILE_TAR_SHA256.upper())
    core.setup()
    assert os.path.isfile(os.path.join(core.files_root, "file.v"))


def test_url_provider_sha256_mismatch(tmp_path):
    wrong = "0" * 64
    core = _url_core(tmp_path, wrong)
    with pytest.raises(RuntimeError) as excinfo:
        core.setup()
    msg = str(excinfo.value)
    assert "file.tar.gz" in msg and wrong in msg and FILE_TAR_SHA256 in msg
    # Nothing was unpacked.
    assert not os.path.exists(os.path.join(core.files_root, "file.v"))


def test_url_provider_sha256_must_be_hex(tmp_path):
    # The schema rejects the provider section; the message does not name sha256.
    with pytest.raises(SyntaxError, match="provider cannot be validated"):
        _url_core(tmp_path, "abc")


def _git(repo, *args):
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.com"]
    subprocess.run(["git", "-C", str(repo), *identity, *args], check=True)


@pytest.fixture
def git_core(tmp_path):
    """Return a function creating a `git` core for a repo with tags v1 and v2.

    `file.v` holds the name of the tag. The cores share one cache.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for tag in ("v1", "v2"):
        (repo / "file.v").write_text(tag + "\n")
        _git(repo, "add", "file.v")
        _git(repo, "commit", "-q", "-m", tag)
        _git(repo, "tag", tag)

    def make(version, extra=""):
        core_file = tmp_path / "git_core.core"
        core_file.write_text(
            "CAPI=2:\nname: ::git_core:0\n"
            f"provider: {{name: git, repo: 'file://{repo}', version: {version}{extra}}}\n"
        )
        return Core(Core2Parser(), str(core_file), str(tmp_path / "cache"))

    return make


def _fetched(core):
    core.setup()
    with open(os.path.join(core.files_root, "file.v")) as f:
        return f.read().strip()


def test_provider_version_change_is_fetched(git_core):
    v1 = git_core("v1")
    assert _fetched(v1) == "v1"
    assert _fetched(git_core("v2")) == "v2"
    # Both versions stay in the cache
    assert v1.cache_status() == "downloaded"
    assert _fetched(git_core("v1")) == "v1"
    # cachable does not change what is fetched
    assert git_core("v1", ", cachable: true").files_root == v1.files_root


def test_provider_patch_change_is_fetched(git_core, tmp_path):
    patch = "--- a/file.v\n+++ b/file.v\n@@ -1 +1 @@\n-v1\n+{}\n"
    for content in ("first", "second"):
        (tmp_path / "p.patch").write_text(patch.format(content))
        assert _fetched(git_core("v1", ", patches: [p.patch]")) == content


@pytest.mark.parametrize(
    "version, extra", [("missing", ""), ("v1", ", patches: [bad.patch]")]
)
def test_provider_failed_fetch_is_not_cached(git_core, tmp_path, version, extra):
    (tmp_path / "bad.patch").write_text("not a patch\n")
    core = git_core(version, extra)
    with pytest.raises(RuntimeError):
        core.setup()
    assert core.cache_status() == "empty"
    # Nothing is left behind
    assert os.listdir(tmp_path / "cache") == []


def test_provider_parallel_fetch(git_core, monkeypatch):
    first, second = git_core("v1"), git_core("v1")
    checkout = second.provider._checkout

    # The first build completes its fetch while the second one is fetching
    def late_checkout(local_dir):
        assert _fetched(first) == "v1"
        checkout(local_dir)

    monkeypatch.setattr(second.provider, "_checkout", late_checkout)
    assert _fetched(second) == "v1"
    assert _fetched(first) == "v1"


def test_local_provider(tmp_path):
    core_file = tmp_path / "local.core"
    core_file.write_text("CAPI=2:\nname: ::local:0\nprovider: {name: local}\n")
    core = Core(Core2Parser(), str(core_file), str(tmp_path / "cache"))
    core.setup()
    assert core.cache_status() == "empty"


def test_uncachable_provider_is_refetched(git_core):
    core = git_core("v1", ", cachable: false")
    assert _fetched(core) == "v1"
    stale = os.path.join(core.files_root, "stale")
    open(stale, "w").close()
    assert _fetched(core) == "v1"
    assert not os.path.exists(stale)
