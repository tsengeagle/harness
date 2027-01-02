"""pytest_gate：在暫時的目錄用真的 pytest 執行。CI 上沒有 pytest 算失敗，不是略過。"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

CORE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HAS_PYTEST = importlib.util.find_spec("pytest") is not None
GUARDS = """
import pytest

def test_module():
    from app import not_built

def test_value():
    assert 1 == 2

@pytest.mark.parametrize("n", [1, 2])
def test_each(n):
    assert n == 1

def test_typo():
    nmae

def test_shared(client):
    pass
"""
OWN = "import pytest\n@pytest.fixture\ndef client(): pass\ndef test_own(client): pass\n"
BUILT = ["test_module", "test_value", "test_each[2]"]
NO_TYPO = ("--deselect", "tests/test_a.py::test_typo")


class NeedsPytestTest(unittest.TestCase):
    def test_pytest_is_installed_on_ci(self):
        if os.environ.get("CI"):
            self.assertTrue(HAS_PYTEST, "CI 要安裝 pytest，否則下面的測試都被略過")


@unittest.skipUnless(HAS_PYTEST, "沒有安裝 pytest")
class PytestGateTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.write("pytest.ini", "[pytest]\nharness_excluded_fixtures = client\n")
        self.write("ci/unit-excluded.txt", "tests/test_out.py  # 連真的服務\n")
        self.write("tests/conftest.py", "import pytest\n@pytest.fixture\ndef client(): pass\n")
        self.write("tests/test_a.py", GUARDS)
        self.write("tests/test_own.py", OWN)
        for name in ("test_b.py", "test_out.py"):
            self.write("tests/" + name, "def test_ok(): pass\n")

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def run_pytest(self, known, *args):
        if known is not None:
            lines = ["# 說明"] + [line if "  " in line else "tests/test_a.py::%s  D-046" % line for line in known]
            self.write("ci/known-failures.txt", "\n".join(lines) + "\n")
        env = {**os.environ, "PYTHONPATH": CORE, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-m", "pytest", "-p", "pytest_gate", "-p", "no:cacheprovider", "-q", "-rA", *args],
                              cwd=self.root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
        return done.returncode, done.stdout + done.stderr

    def test_registered_failures_are_expected(self):
        code, out = self.run_pytest(BUILT, *NO_TYPO)
        self.assertEqual(0, code, out)
        self.assertIn("3 passed, 2 deselected, 3 xfailed", out)

    def test_failures_split_by_ruling_are_read_too(self):
        """0.26.0：ci/known-failures.d/D-<編號>.txt 和舊檔一起算。"""
        self.write("ci/known-failures.d/D-070.txt", "# 這一筆登記的\ntests/test_a.py::%s  D-070\n" % BUILT[-1])
        code, out = self.run_pytest(BUILT[:-1], *NO_TYPO)
        self.assertEqual(0, code, out)
        self.assertIn("3 passed, 2 deselected, 3 xfailed", out)
        self.write("ci/known-failures.d/D-070.txt", "tests/test_a.py::test_value  沒有裁決\n")
        code, out = self.run_pytest(BUILT[:-1], *NO_TYPO)
        self.assertNotEqual(0, code)
        self.assertIn("要寫成", out)

    def test_a_registered_test_that_passes_is_a_failure(self):
        code, out = self.run_pytest(BUILT + ["test_each[1]"], *NO_TYPO)
        self.assertEqual(1, code)
        self.assertIn("XPASS(strict)", out)

    def test_an_unregistered_failure_is_a_failure(self):
        code, out = self.run_pytest(BUILT[:2], *NO_TYPO)
        self.assertEqual(1, code)
        self.assertIn("FAILED tests/test_a.py::test_each[2]", out)

    def test_a_mistake_in_the_test_is_not_hidden(self):
        code, out = self.run_pytest(BUILT + ["test_typo"])
        self.assertEqual(1, code)
        self.assertIn("NameError", out)

    def test_registering_a_test_that_ci_does_not_run_is_an_error(self):
        for line in ("test_gone", "test_each", "test_shared", "tests/test_gone.py::test_x  D-046", "tests/test_out.py::test_ok  D-046"):
            with self.subTest(line):
                code, out = self.run_pytest(BUILT + [line], *NO_TYPO)
                self.assertNotEqual(0, code)
                self.assertIn("列了不存在、或 CI 不跑的測試", out)

    def test_a_malformed_line_or_a_missing_list_is_an_error(self):
        code, out = self.run_pytest(["tests/test_a.py::test_value  沒有裁決"])
        self.assertNotEqual(0, code)
        self.assertIn("要寫成", out)
        os.remove(os.path.join(self.root, "ci/known-failures.txt"))
        code, out = self.run_pytest(None)
        self.assertNotEqual(0, code)
        self.assertIn("沒有 ci/known-failures.txt", out)

    def test_running_a_part_does_not_complain_about_the_rest(self):
        for part in ("tests/test_b.py", "tests/test_a.py::test_value"):
            with self.subTest(part):
                code, out = self.run_pytest(BUILT, part)
                self.assertEqual(0, code, out)

    def test_what_is_left_out_is_written_down(self):
        code, out = self.run_pytest(BUILT, *NO_TYPO)
        self.assertIn("CI 範圍：略過 1 個檔案、1 個用到共用 fixture 的測試，清單見 ci-excluded.txt", out)
        with open(os.path.join(self.root, "ci-excluded.txt"), encoding="utf-8") as f:
            report = f.read()
        self.assertIn("tests/test_out.py\n", report)
        self.assertIn("tests/test_a.py::test_shared\n", report)
        self.assertNotIn("test_own", report)

    def test_an_excluded_file_that_does_not_exist_is_an_error(self):
        self.write("ci/unit-excluded.txt", "tests/test_gone.py\n")
        code, out = self.run_pytest(BUILT, *NO_TYPO)
        self.assertNotEqual(0, code)
        self.assertIn("列了不存在的檔案", out)

    def test_without_any_exclusion_everything_runs(self):
        os.remove(os.path.join(self.root, "ci/unit-excluded.txt"))
        self.write("pytest.ini", "[pytest]\n")
        code, out = self.run_pytest(BUILT, *NO_TYPO)
        self.assertEqual(0, code, out)
        self.assertIn("5 passed, 1 deselected, 3 xfailed", out)
        self.assertFalse(os.path.exists(os.path.join(self.root, "ci-excluded.txt")))

    def test_the_lists_can_be_somewhere_else(self):
        self.write("pytest.ini", "[pytest]\nharness_known_failures = law/kf.txt\nharness_excluded_fixtures = client\n")
        self.write("law/kf.txt", "".join("tests/test_a.py::%s  D-001\n" % name for name in BUILT))
        code, out = self.run_pytest(None, *NO_TYPO)
        self.assertEqual(0, code, out)


if __name__ == "__main__":
    unittest.main()
