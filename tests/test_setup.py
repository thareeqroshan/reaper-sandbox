import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from reaper_sandbox import backend, setup_env

ROOT = Path(__file__).resolve().parents[1]


class InstalledVersionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        reaper_dir = self.tmp / backend.REAPER_PATH
        patches = [
            mock.patch.object(setup_env, "REAPER_DIR", reaper_dir),
            mock.patch.object(setup_env, "VERSION_FILE", reaper_dir.parent / ".reaper-version"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.reaper_dir = reaper_dir

    def test_nothing_installed(self):
        self.assertIsNone(setup_env.installed_version())

    def test_cache_without_marker_is_unknown(self):
        self.reaper_dir.mkdir(parents=True)
        (self.reaper_dir / backend.EXE).touch()
        self.assertEqual(setup_env.installed_version(), "unknown")

    def test_marker_is_read(self):
        self.reaper_dir.mkdir(parents=True)
        (self.reaper_dir / backend.EXE).touch()
        setup_env.VERSION_FILE.write_text("731\n")
        self.assertEqual(setup_env.installed_version(), "731")


class ActionArgsTest(unittest.TestCase):
    """action.yml's `run` input must be split into arguments, never evaluated by a shell."""

    def run_args(self, value: str) -> list[str]:
        if os.name == "nt":
            # The action's Unix executable fixture cannot run on Windows. Check the same argv at execvp.
            with mock.patch.dict(os.environ, RUN_ARGS=value), mock.patch("os.execvp") as execvp:
                runpy.run_path(str(ROOT / "tools" / "run_args.py"))
            execvp.assert_called_once()
            return execvp.call_args.args[1][1:]
        bindir = Path(tempfile.mkdtemp())
        fake = bindir / "reaper-sandbox"
        fake.write_text("#!/usr/bin/env python3\nimport json, sys\nprint(json.dumps(sys.argv[1:]))\n")
        fake.chmod(0o755)
        env = {**os.environ, "RUN_ARGS": value, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
        out = subprocess.run([sys.executable, str(ROOT / "tools" / "run_args.py")], env=env,
                             capture_output=True, text=True, check=True).stdout
        import json
        return json.loads(out)

    def test_quotes_split_like_a_shell(self):
        self.assertEqual(self.run_args('test "my tests" -j 2'), ["test", "my tests", "-j", "2"])

    def test_shell_syntax_is_not_run(self):
        self.assertEqual(self.run_args("doctor; echo pwned $(id) $HOME"),
                         ["doctor;", "echo", "pwned", "$(id)", "$HOME"])


class OfflineSetupTest(unittest.TestCase):
    """`setup --from` installs an official archive fetched elsewhere; a blocked host exits 3 with a hint."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        cache = self.tmp / "setup cache"
        reaper_dir = cache / backend.REAPER_PATH
        patches = [
            mock.patch.object(setup_env, "CACHE", cache),
            mock.patch.object(setup_env, "REAPER_DIR", reaper_dir),
            mock.patch.object(setup_env, "VERSION_FILE", reaper_dir.parent / ".reaper-version"),
            mock.patch.object(setup_env, "EXTENSIONS", {}),
            mock.patch.object(setup_env, "missing_tools", return_value=[]),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.reaper_dir = reaper_dir
        src = self.tmp / "src" / "reaper_linux_x86_64" / "REAPER"
        src.mkdir(parents=True)
        (src / "reaper").write_text("binary")
        self.archive = self.tmp / "reaper.tar.xz"
        import tarfile
        with tarfile.open(self.archive, "w:xz") as tar:
            tar.add(src.parent, arcname="reaper_linux_x86_64")

    def cli(self, *args) -> tuple[int, str]:
        import contextlib
        import io

        from reaper_sandbox import cli

        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            return cli.main(["setup", *args]), err.getvalue()

    @unittest.skipIf(os.name == "nt", "Linux tarball")
    def test_from_archive_with_matching_checksum(self):
        sha = setup_env.sha256_file(self.archive)
        with mock.patch.object(setup_env, "REAPER_SHA256", sha), mock.patch.object(setup_env, "fetch") as fetch:
            code, _ = self.cli("--from", str(self.archive), "--sha256", sha)
        self.assertEqual(code, 0)
        fetch.assert_not_called()
        self.assertTrue((self.reaper_dir / "reaper").exists())
        self.assertTrue(self.archive.exists(), "the user's archive is left in place")

    @unittest.skipUnless(os.name == "nt", "Windows installer")
    def test_verified_installer_is_portable_even_with_spaces(self):
        installer = self.tmp / "official \u97f3 installer.exe"
        installer.write_bytes(b"test")

        def install(executable, command, block, *, show, detach):
            self.assertFalse(show or detach)
            self.assertTrue(str(executable).isascii())
            self.assertEqual(executable.read_bytes(), installer.read_bytes())
            prefix = f'"{executable}" /S /PORTABLE /D='
            self.assertTrue(command.startswith(prefix))
            dest = Path(command.removeprefix(prefix))
            self.assertEqual(dest.parent, executable.parent)
            dest.mkdir()
            (dest / "reaper.exe").touch()
            proc = mock.Mock()
            proc.poll.return_value = 0
            return proc, "private"

        with mock.patch.object(setup_env, "REAPER_SHA256", setup_env.sha256_file(installer)), \
                mock.patch.object(backend, "_spawn", side_effect=install) as run, \
                mock.patch.object(backend, "_exited", return_value=True), mock.patch.object(backend, "close"):
            self.assertEqual(self.cli("--from", str(installer), "--apt"), (0, ""))
            self.assertEqual(setup_env.installed_version(), setup_env.REAPER_VERSION)
            self.assertEqual(self.cli(), (0, ""))
            run.assert_called_once()
        self.assertTrue(installer.exists())

    def test_from_archive_with_wrong_checksum_is_refused(self):
        with mock.patch.object(backend, "install") as install:
            code, err = self.cli("--from", str(self.archive))
            install.assert_not_called()
        self.assertEqual(code, 2)
        self.assertIn("checksum mismatch", err)
        self.assertFalse((self.reaper_dir / backend.EXE).exists())

    def test_from_missing_file(self):
        code, err = self.cli("--from", str(self.tmp / "nope.tar.xz"))
        self.assertEqual(code, 2)
        self.assertIn("file not found", err)

    def test_blocked_host_exits_3_with_hosts_and_no_mirrors(self):
        url = setup_env.reaper_url(setup_env.REAPER_VERSION)
        with mock.patch.object(setup_env, "fetch", side_effect=setup_env.DownloadError(url, "403 Forbidden")):
            code, err = self.cli()
        self.assertEqual(code, 3)
        self.assertIn("www.reaper.fm could not be reached", err)
        self.assertIn("github.com", err)
        self.assertIn("--from FILE", err)
        self.assertIn("mirrors", err)

    def test_fetch_raises_download_error_on_network_failure(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("Name or service not known")):
            with self.assertRaises(setup_env.DownloadError) as ctx:
                setup_env.fetch("https://www.reaper.fm/x.tar.xz", self.tmp / "x", retries=1)
        self.assertEqual(ctx.exception.host, "www.reaper.fm")


if __name__ == "__main__":
    unittest.main()
