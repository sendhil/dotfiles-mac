"""make setup-rex against a throwaway home, a copy of the package and a stand-in rex."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAKE_REX = """#!/bin/sh
echo "$*" >> "$HOME/rex.log"
case "$*" in
  "config check") exit ${FAKE_CHECK:-0} ;;
  *reload*) [ -z "$FAKE_STOPPED" ] || exit 4; [ -z "$FAKE_RELOAD" ] || { echo "$FAKE_RELOAD" >&2; exit 1; } ;;
esac
"""


@unittest.skipUnless(shutil.which("stow"), "stow is not installed")
class SetupRexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        # A space in the path, and resolved because macOS temp folders are behind a link.
        self.home = Path(temp.name).resolve() / "a home"
        self.repo = self.home / "src/personal-repos/dotfiles-mac"
        (self.repo / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "Makefile", self.repo)
        shutil.copy(ROOT / "scripts/setup-rex.sh", self.repo / "scripts")
        shutil.copytree(ROOT / "rex", self.repo / "rex")
        cache = self.repo / "rex/.pytest_cache"  # what running the tests leaves behind
        cache.mkdir(exist_ok=True)
        (cache / "README.md").write_text("package")
        (self.home / ".pytest_cache").mkdir()
        (self.home / ".pytest_cache/README.md").write_text("home")
        self.source = self.repo / "rex/.config/rex"
        self.config = self.home / ".config/rex"
        (self.home / ".local/bin").mkdir(parents=True)
        fake = self.home / "fake"
        fake.mkdir()
        (fake / "rex").write_text(FAKE_REX)
        (fake / "rex").chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": f"{fake}:{os.environ['PATH']}"}

    def run_setup(self, **env):
        return subprocess.run(["make", "-C", str(self.repo), "setup-rex"], env=self.env | env, capture_output=True, text=True)

    def calls(self):
        log = self.home / "rex.log"
        return log.read_text().splitlines() if log.exists() else []

    def assert_linked(self):
        for name in ("init.lua", "mcinspectorkeys.lua"):
            self.assertTrue((self.config / name).samefile(self.source / name), name)
        self.assertTrue((self.home / ".local/bin/rex-jump").samefile(self.repo / "rex/.local/bin/rex-jump"))

    def test_adds_a_new_file_beside_an_existing_link_and_reloads(self):
        self.config.mkdir(parents=True)
        (self.config / "init.lua").symlink_to(os.path.relpath(self.source / "init.lua", self.config))
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_linked()
        self.assertFalse((self.config / "tests").exists())
        self.assertEqual((self.home / ".pytest_cache/README.md").read_text(), "home")
        self.assertEqual(self.calls(), ["config check", "config reload --autostart=false"])

    def test_fresh_machine_and_second_run(self):
        for _ in range(2):
            result = self.run_setup()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assert_linked()

    def test_accepts_links_made_by_hand_with_full_paths(self):
        self.config.mkdir(parents=True)
        for name in ("init.lua", "mcinspectorkeys.lua"):
            (self.config / name).symlink_to(self.source / name)
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_linked()

    def test_whole_folder_linked_by_hand(self):
        self.config.parent.mkdir(parents=True)
        self.config.symlink_to(self.source)
        result = self.run_setup()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_linked()

    def test_keeps_a_config_that_is_not_ours(self):
        self.config.mkdir(parents=True)
        (self.config / "init.lua").write_text("-- mine")
        link = self.config / "mcinspectorkeys.lua"
        link.symlink_to(self.source / "mcinspectorkeys.lua")
        result = self.run_setup()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.config / "init.lua").read_text(), "-- mine")
        self.assertTrue(link.samefile(self.source / "mcinspectorkeys.lua"))
        self.assertIn("init.lua", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_config_with_errors_is_not_loaded(self):
        self.assertNotEqual(self.run_setup(FAKE_CHECK="1").returncode, 0)
        self.assertEqual(self.calls(), ["config check"])

    def test_a_failed_reload_is_reported(self):
        result = self.run_setup(FAKE_RELOAD="boom")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("boom", result.stderr)

    def test_rex_not_running_is_fine(self):
        result = self.run_setup(FAKE_STOPPED="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not running", result.stdout)

    def test_plain_stow_works_too(self):
        result = subprocess.run(["make", "-C", str(self.repo), "stow-rex"], env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_linked()


if __name__ == "__main__":
    unittest.main()
