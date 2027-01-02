#!/usr/bin/env python3
"""time_travel.py 與 clock_shift.py 的測試。假時鐘會換掉整個行程的時間，所以都在另一個行程裡試。"""
import argparse
import datetime
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..")
sys.path.insert(0, TOOLS)
import time_travel  # noqa: E402

PY = sys.executable
TARGET = "2031-03-15T10:00:00+08:00"


def python(code, target=TARGET, folder=None):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [TOOLS, folder])), PYTHONIOENCODING="utf-8")
    env.pop("CLOCK_TARGET", None)
    if target:
        env["CLOCK_TARGET"] = target
    return subprocess.run([PY, "-c", textwrap.dedent(code)], env=env, capture_output=True, text=True, encoding="utf-8")


class ClockShiftTest(unittest.TestCase):
    def check(self, code, expected, **options):
        done = python(code, **options)
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(expected, done.stdout.split())
        return done

    def test_every_way_of_asking_for_now_is_moved(self):
        done = self.check("""
            import clock_shift, datetime, time
            from datetime import datetime as D, date
            print(D.now().year, D.utcnow().year, D.today().year, date.today().year, D.now(datetime.timezone.utc).year,
                  D.fromtimestamp(time.time()).year, time.gmtime().tm_year, time.localtime().tm_year,
                  D.fromtimestamp(time.time_ns() / 1e9).year)
        """, ["2031"] * 9)
        self.assertIn("CLOCK-SHIFT 假裝現在是 2031-03-15T", done.stderr)

    def test_today_is_not_moved_twice(self):
        self.check("""
            import clock_shift
            from datetime import datetime, date
            print(datetime.today().date() == date.today(), date.today().isoformat()[:7])
        """, ["True", "2031-03"])

    def test_objects_are_still_the_real_classes(self):
        self.check("""
            import clock_shift
            from datetime import datetime, date, timedelta
            made = [datetime(2026, 1, 2), datetime.fromisoformat('2026-01-02'), datetime.strptime('2026', '%Y'),
                    datetime.now(), datetime.now() + timedelta(days=1), datetime.combine(date.today(), datetime.min.time())]
            print(all(type(each) is clock_shift._real_dt for each in made), all(isinstance(each, datetime) for each in made),
                  type(date(2026, 1, 2)) is clock_shift._real_date, isinstance(date.today(), date),
                  isinstance(datetime.now(), date), isinstance('x', datetime), issubclass(clock_shift._real_dt, datetime))
        """, ["True", "True", "True", "True", "True", "False", "True"])

    def test_a_given_time_is_not_moved(self):
        self.check("""
            import clock_shift, time
            from datetime import datetime
            print(datetime.fromtimestamp(0).year in (1969, 1970), time.gmtime(0).tm_year, datetime(2026, 5, 6).isoformat())
        """, ["True", "1970", "2026-05-06T00:00:00"])

    def test_the_clock_keeps_running(self):
        self.check("""
            import clock_shift, time
            from datetime import datetime
            first = datetime.now(); time.sleep(0.05)
            print(datetime.now() > first)
        """, ["True"])

    def test_modules_imported_earlier_and_imports_inside_functions_are_moved_too(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "early.py"), "w", encoding="utf-8") as handle:
                handle.write("from datetime import datetime, date\nimport datetime as whole\n"
                             "def later():\n    from datetime import datetime as inside\n    return inside.now().year\n")
            self.check("""
                import early, clock_shift
                print(early.datetime.now().year, early.date.today().year, early.whole.datetime.now().year, early.later())
            """, ["2031"] * 4, folder=folder)

    def test_a_module_that_freezes_its_own_clock_keeps_the_real_class(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "spec_runner.py"), "w", encoding="utf-8") as handle:
                handle.write("from datetime import datetime\n"
                             "class _Type(type):\n    pass\n"
                             "def frozen():\n"
                             "    class Frozen(datetime, metaclass=_Type):\n"
                             "        @classmethod\n        def now(cls, tz=None):\n            return datetime(2026, 12, 18)\n"
                             "    return Frozen\n")
            self.check("""
                import clock_shift, spec_runner
                clock_shift.rebind()
                print(spec_runner.frozen().now().year)
            """, ["2026"], folder=folder)

    def test_nothing_changes_without_a_target(self):
        done = self.check("""
            import datetime, time
            before = (datetime.datetime, datetime.date, time.time)
            import clock_shift
            print(before == (datetime.datetime, datetime.date, time.time), clock_shift.OFFSET)
        """, ["True", "0.0"], target=None)
        self.assertNotIn("CLOCK-SHIFT", done.stderr)


class FailingTest(unittest.TestCase):
    def test_pytest_summary_lines(self):
        text = "....F\nFAILED tests/test_a.py::test_one - assert 1 == 2\nERROR tests/test_b.py::test_two[x]\nFAILED tests/test_a.py::test_one\n1 failed\n"
        self.assertEqual(["tests/test_a.py::test_one", "tests/test_b.py::test_two[x]"], time_travel.failing(text))

    def test_karma_lines_with_colour_codes(self):
        text = ("Chrome Headless 159.0.0.0 (Windows 10) Panel review date fills the date \x1b[31mFAILED\x1b[39m\n"
                "\tExpected spy update to have been called.\n"
                "Chrome Headless 159.0.0.0 (Windows 10): Executed 2808 of 2808 (1 FAILED) (1 min)\n")
        self.assertEqual(["Panel review date fills the date"], time_travel.failing(text))

    def test_other_output_names_nothing(self):
        self.assertEqual([], time_travel.failing("FAILED\nnot ok 3 - something\n3 passed\n"))


class TargetsTest(unittest.TestCase):
    def args(self, **values):
        return argparse.Namespace(**dict({"dates": None, "days": None}, **values))

    def test_default_days_count_from_today_at_ten(self):
        found = time_travel.targets(self.args(), datetime.date(2027, 1, 1))
        self.assertEqual(["2027-01-17", "2027-02-01", "2027-04-03", "2027-07-20", "2028-02-29", "2030-03-16"],
                         [each.strftime("%Y-%m-%d") for each in found])
        self.assertEqual({10}, {each.hour for each in found})
        self.assertTrue(all(each.tzinfo is not None for each in found))

    def test_given_days(self):
        found = time_travel.targets(self.args(days="1,365"), datetime.date(2027, 1, 1))
        self.assertEqual(["2027-01-02", "2028-01-01"], [each.strftime("%Y-%m-%d") for each in found])

    def test_given_dates_with_and_without_a_time(self):
        found = time_travel.targets(self.args(dates="2027-01-18, 2030-03-15T23:30:00+08:00"), datetime.date(2027, 1, 1))
        self.assertEqual("2027-01-18 10:00", found[0].strftime("%Y-%m-%d %H:%M"))
        self.assertEqual("2030-03-15T23:30:00+08:00", found[1].isoformat())


class ShimTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, "entry.js")

    def write(self, text):
        with open(self.path, "wb") as handle:
            handle.write(text.encode("utf-8"))

    def read(self):
        with open(self.path, "rb") as handle:
            return handle.read().decode("utf-8")

    def test_removing_gives_back_exactly_the_same_file(self):
        for original in ("import 'a';\nconsole.log(1);\n", "import 'a';\r\nconsole.log(1);\r\n", "no newline at the end", ""):
            self.write(original)
            time_travel.apply_shim(self.path, TARGET)
            changed = self.read()
            self.assertTrue(changed.startswith(time_travel.BEGIN) and changed.endswith(original), original)
            self.assertEqual("\r\n" in original, "\r\n" in changed.replace(original, ""))
            self.assertTrue(time_travel.remove_shim(self.path))
            self.assertEqual(original, self.read())

    def test_applying_twice_is_refused(self):
        self.write("x\n")
        time_travel.apply_shim(self.path, TARGET)
        with self.assertRaises(SystemExit) as refused:
            time_travel.apply_shim(self.path, TARGET)
        self.assertIn("restore", str(refused.exception))

    def test_removing_from_a_clean_file_does_nothing(self):
        self.write("x\n")
        self.assertFalse(time_travel.remove_shim(self.path))
        self.assertEqual("x\n", self.read())

    @unittest.skipUnless(shutil.which("node"), "要 node")
    def test_the_shim_moves_now_in_javascript(self):
        self.write("const spied = () => 5;\n"
                   "console.log(new Date().getFullYear(), new Date(Date.now()).getFullYear(), Date().includes('2031'),\n"
                   "  new Date('2026-01-02T00:00:00Z').toISOString(), new Date(2026, 0, 2).getFullYear(), new Date() instanceof Date,\n"
                   "  Date.UTC(2026, 0, 1), typeof Date.parse('2026-01-01'));\n"
                   "const real = Date.now; Date.now = spied; console.log(Date.now(), new Date().getTime()); Date.now = real;\n"
                   "console.log(new Date().getFullYear());\n")
        time_travel.apply_shim(self.path, TARGET)
        done = subprocess.run(["node", self.path], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(0, done.returncode, done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("CLOCK-SHIFT 假裝現在是 2031-03-15T02:00:0"), lines)
        self.assertEqual("2031 2031 true 2026-01-02T00:00:00.000Z 2026 true 1767225600000 number", lines[1])
        self.assertEqual("5 5", lines[2])          # 測試自己換掉 Date.now 時，用它換的
        self.assertEqual("2031", lines[3])


TESTS = """
from datetime import datetime

EXPIRES = datetime(2031, 1, 1)
STARTED = datetime.now()          # 匯入時就取的時間也要是假的


def test_not_expired_yet():
    assert datetime.now() < EXPIRES


def test_started_and_now_agree():
    assert abs((datetime.now() - STARTED).total_seconds()) < 3600


def test_always():
    assert True
"""


@unittest.skipUnless(importlib.util.find_spec("pytest"), "要 pytest")
class TravelTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        with open(os.path.join(self.folder.name, "test_expiry.py"), "w", encoding="utf-8") as handle:
            handle.write(TESTS)
        self.printed = []

    def travel(self, *options, command=None):
        command = command or [PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
        return time_travel.main(["--repo", self.folder.name, *options, "--", *command], out=self.printed.append)

    def test_the_test_that_expires_is_named_with_the_first_date_it_fails(self):
        code = self.travel("--dates", "2030-06-01,2032-06-01,2040-01-01")
        self.assertEqual(1, code, self.printed)
        self.assertIn("[通過] 真實時間", self.printed)
        self.assertIn("[通過] 假裝 2030-06-01", self.printed)
        self.assertIn("[未通過] 假裝 2032-06-01：1 個測試失敗。輸出：2032-06-01.log", self.printed)
        self.assertIn("  2032-06-01  test_expiry.py::test_not_expired_yet", self.printed)
        self.assertEqual(1, sum("test_not_expired_yet" in line for line in self.printed), "每個測試只列一次")
        self.assertFalse(any("test_started_and_now_agree" in line or "test_always" in line for line in self.printed))
        self.assertTrue(os.path.exists(os.path.join(self.folder.name, "harness-time-travel", "2040-01-01.log")))

    def test_all_dates_passing(self):
        self.assertEqual(0, self.travel("--dates", "2029-01-01,2030-06-01"), self.printed)
        self.assertEqual("這幾個日期都通過。", self.printed[-1])

    def test_failing_in_real_time_stops_before_any_date(self):
        with open(os.path.join(self.folder.name, "test_broken.py"), "w", encoding="utf-8") as handle:
            handle.write("def test_broken():\n    assert False\n")
        self.assertEqual(2, self.travel("--dates", "2030-06-01"))
        self.assertTrue(self.printed[-1].startswith("[未通過] 真實時間"), self.printed)
        self.assertFalse(any("假裝" in line for line in self.printed))

    def test_a_run_where_the_clock_was_not_moved_does_not_count_as_passing(self):
        code = self.travel("--dates", "2030-06-01", command=[PY, "-c", "print('3 passed')"])
        self.assertEqual(2, code)
        self.assertTrue(any(line.startswith("[沒有生效] 2030-06-01") for line in self.printed), self.printed)

    def test_a_failure_without_test_names_still_fails(self):
        script = "import clock_shift, datetime, sys; sys.exit(3 if datetime.datetime.now().year > 2030 else 0)"
        code = self.travel("--dates", "2032-06-01", command=[PY, "-c", script])
        self.assertEqual(1, code, self.printed)
        self.assertIn("[未通過] 假裝 2032-06-01：結束代碼 3，認不出是哪些測試。輸出：2032-06-01.log", self.printed)

    def test_the_frontend_entry_is_put_back_even_when_the_command_fails(self):
        entry = os.path.join(self.folder.name, "entry.ts")
        with open(entry, "wb") as handle:
            handle.write(b"import 'zone';\r\nrun();\r\n")
        seen = os.path.join(self.folder.name, "seen.txt")
        script = "import shutil, sys; shutil.copy(%r, %r); sys.exit(1)" % (entry, seen)
        self.travel("--no-baseline", "--dates", "2030-06-01", "--js-entry", "entry.ts", command=[PY, "-c", script])
        with open(seen, encoding="utf-8") as handle:
            self.assertIn("2030-06-01T10:00:00", handle.read(), "跑的時候進入點裡要有假時鐘")
        with open(entry, "rb") as handle:
            self.assertEqual(b"import 'zone';\r\nrun();\r\n", handle.read())

    def test_restore_puts_an_interrupted_entry_back(self):
        entry = os.path.join(self.folder.name, "entry.ts")
        with open(entry, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("run();\n")
        time_travel.apply_shim(entry, TARGET)
        self.assertEqual(0, time_travel.main(["restore", "--repo", self.folder.name, "--js-entry", "entry.ts"], out=self.printed.append))
        with open(entry, encoding="utf-8") as handle:
            self.assertEqual("run();\n", handle.read())
        self.assertTrue(self.printed[-1].startswith("已還原："))

    def test_a_command_is_required(self):
        self.assertEqual(2, time_travel.main(["--repo", self.folder.name], out=self.printed.append))


if __name__ == "__main__":
    unittest.main()
