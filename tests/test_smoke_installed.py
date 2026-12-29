"""Focused checks for explicitly located platform launchers."""
import tempfile
import unittest
from pathlib import Path

from scripts.smoke_installed import installed_command


class InstalledLauncherTests(unittest.TestCase):
    def test_posix_launcher(self):
        with tempfile.TemporaryDirectory(prefix="agentguard launcher ") as root:
            scripts = Path(root)
            expected = scripts / "agentguard"
            expected.touch()
            self.assertEqual(installed_command(scripts, "agentguard", windows=False), str(expected))

    def test_windows_launcher(self):
        with tempfile.TemporaryDirectory(prefix="agentguard launcher ") as root:
            scripts = Path(root)
            (scripts / "agentguard").touch()
            expected = scripts / "agentguard.exe"
            expected.touch()
            self.assertEqual(installed_command(scripts, "agentguard", windows=True), str(expected))

    def test_missing_platform_launcher_does_not_fall_back(self):
        with tempfile.TemporaryDirectory(prefix="agentguard launcher ") as root:
            scripts = Path(root)
            (scripts / "agentguard").touch()
            with self.assertRaises(FileNotFoundError):
                installed_command(scripts, "agentguard", windows=True)
