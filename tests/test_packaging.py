import os
import sys
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import hdrosd


class PackagingTests(unittest.TestCase):
    def test_launcher_points_to_packaged_script_without_bytecode_cache(self):
        with open(os.path.join(ROOT, "启动.vbs"), encoding="utf-8") as f:
            launcher = f.read()
        self.assertIn('pythonw.exe -B', launcher)
        self.assertIn(r'\app\hdrosd.py', launcher)
        self.assertTrue(os.path.isfile(hdrosd.JAR))
        self.assertEqual(os.path.dirname(hdrosd.JAR), hdrosd.HERE)

    def test_autostart_uses_current_script_and_disables_bytecode(self):
        with patch.object(hdrosd.sys, "executable", r"C:\Python\pythonw.exe"):
            command = hdrosd._startup_command()
        self.assertIn(' -B ', command)
        self.assertIn(os.path.abspath(hdrosd.__file__), command)


if __name__ == "__main__":
    unittest.main()
