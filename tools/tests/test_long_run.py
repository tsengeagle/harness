#!/usr/bin/env python3
"""long_run.py 的測試：判斷的部分用假的狀態；跑、等、停用真的程序（很快跑完的、比預期慢的、不動的、會留下子程序的）。"""
import argparse
import os
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import long_run  # noqa: E402

PY = sys.executable


def state(**changes):
    values = {"name": "tests", "runner": os.getpid(), "started": 1000.0, "expect": 600.0, "finished": False,
              "lines": 9, "last_line": "........ [ 84%]", "last_output": 1000.0, "busy_at": 1000.0, "cpu_seen": True}
    values.update(changes)
    return values


class TextTest(unittest.TestCase):
    def test_durations(self):
        self.assertEqual("45 秒", long_run.minutes(45))
        self.assertEqual("1 分 30 秒", long_run.minutes(90))
        self.assertEqual("2 分鐘", long_run.minutes(120))
        self.assertEqual("27 分鐘", long_run.minutes(1598))
        self.assertEqual("26 分 38 秒", long_run.exact(1598))
        self.assertEqual("9 秒", long_run.exact(9))

    def test_names_are_plain(self):
        self.assertEqual("harness-tests", long_run.name_type("harness-tests"))
        for bad in ("../x", "a b", "", "-x"):
            with self.assertRaises(argparse.ArgumentTypeError):
                long_run.name_type(bad)


class OverdueTest(unittest.TestCase):
    def test_threshold_is_one_and_a_half_times_and_at_least_a_minute_more(self):
        self.assertEqual(900, long_run.overdue_after(600, 0))       # 1.5 倍
        self.assertEqual(70, long_run.overdue_after(10, 0))         # 至少多 60 秒
        self.assertIsNone(long_run.overdue_after(None, 0))

    def test_reported_again_after_each_further_expected_time(self):
        self.assertEqual(1500, long_run.overdue_after(600, 1))
        self.assertEqual(2100, long_run.overdue_after(600, 2))

    def test_not_overdue_before_the_threshold(self):
        waited = {}
        self.assertEqual((None, None), long_run.check(state(last_output=1890.0), waited, 1899.0))
        self.assertEqual({}, waited)

    def test_overdue_is_reported_once_per_threshold(self):
        waited = {}
        code, lines = long_run.check(state(last_output=1890.0), waited, 1910.0)
        self.assertEqual(long_run.OVERDUE, code)
        self.assertEqual("超過預期：tests 已經跑 15 分 10 秒（預期約 10 分鐘）", lines[0])
        self.assertEqual("  還在跑。", lines[1])
        self.assertEqual("  輸出到第 9 行，最後一行：........ [ 84%]", lines[2])
        self.assertIn("最近一次有輸出：20 秒前。", lines[3])
        self.assertEqual({"overdue": 1}, waited)
        self.assertEqual((None, None), long_run.check(state(last_output=1950.0), waited, 1960.0))
        code, _ = long_run.check(state(last_output=2500.0), waited, 2501.0)
        self.assertEqual(long_run.OVERDUE, code)
        self.assertEqual(2, waited["overdue"])

    def test_without_an_expected_time_only_stalls_are_reported(self):
        self.assertEqual((None, None), long_run.check(state(expect=None, last_output=99990.0, busy_at=99990.0), {}, 99999.0))


class StallTest(unittest.TestCase):
    def test_no_output_and_no_cpu_for_five_minutes(self):
        waited = {}
        code, lines = long_run.check(state(started=1000.0, last_output=1100.0, busy_at=1100.0), waited, 1401.0)
        self.assertEqual(long_run.STALLED, code)
        self.assertEqual("看起來卡住：tests 已經 5 分 01 秒沒有輸出，也幾乎沒用 CPU", lines[0])
        self.assertEqual("  已經跑 6 分 41 秒（預期約 10 分鐘）。最後一行：........ [ 84%]", lines[1])

    def test_using_cpu_is_not_a_stall(self):
        self.assertEqual((None, None), long_run.check(state(last_output=1100.0, busy_at=1390.0), {}, 1401.0))

    def test_the_same_stall_is_reported_once(self):
        waited = {}
        stuck = state(last_output=1100.0, busy_at=1100.0)
        self.assertEqual(long_run.STALLED, long_run.check(stuck, waited, 1401.0)[0])
        self.assertEqual((None, None), long_run.check(stuck, waited, 1450.0))
        # 又有輸出之後再卡住，是另一次
        again = state(last_output=1460.0, busy_at=1460.0)
        self.assertEqual(long_run.STALLED, long_run.check(again, waited, 1800.0)[0])

    def test_without_psutil_only_output_counts_and_the_report_says_so(self):
        code, lines = long_run.check(state(last_output=1100.0, busy_at=1399.0, cpu_seen=False), {}, 1401.0)
        self.assertEqual(long_run.STALLED, code)
        self.assertIn("看不到 CPU（沒有安裝 psutil），只看輸出", lines[0])

    def test_no_output_at_all_counts_from_the_start(self):
        code, lines = long_run.check(state(last_output=None, busy_at=1000.0, last_line=""), {}, 1301.0)
        self.assertEqual(long_run.STALLED, code)
        self.assertIn("最後一行：（還沒有輸出）", lines[1])


class FinishedTest(unittest.TestCase):
    def test_finished_reports_the_result(self):
        done = state(finished=True, returncode=0, seconds=1598.0)
        self.assertEqual((long_run.DONE_OK, None), long_run.check(done, {}, 5000.0))
        self.assertEqual((long_run.DONE_FAILED, None), long_run.check(dict(done, returncode=1), {}, 5000.0))
        lines = long_run.describe(done, {"log": "x.log"}, 5000.0)
        self.assertEqual("跑完：tests 花了 26 分 38 秒（預期約 10 分鐘），結束代碼 0", lines[0])
        self.assertEqual("  輸出：x.log", lines[1])

    def test_a_runner_that_disappeared_is_not_a_result(self):
        gone = state(runner=2 ** 22 + 12345)
        self.assertEqual((long_run.NO_RECORD, None), long_run.check(gone, {}, 1300.0))
        self.assertIn("執行的程序不見了", long_run.describe(gone, {"log": "x.log"}, 1300.0)[0])


class RealProcessTest(unittest.TestCase):
    """用真的程序。把間隔調短，測試才不會慢。"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = (long_run.TICK, long_run.OVERDUE_AT_LEAST)
        long_run.TICK, long_run.OVERDUE_AT_LEAST = 0.1, 0.3
        self.printed = []

    def tearDown(self):
        long_run.TICK, long_run.OVERDUE_AT_LEAST = self.saved
        self.folder.cleanup()

    def args(self, **values):
        base = {"name": "job", "repo": self.folder.name, "expect": None, "stall": 300, "stop_on_stall": False}
        base.update(values)
        return argparse.Namespace(**base)

    def out(self, line):
        self.printed.append(line)

    def start(self, code, **values):
        """在背景執行 run，回傳 (執行緒, 放結果的清單)。"""
        result = []
        thread = threading.Thread(target=lambda: result.append(
            long_run.run(self.args(command=[PY, "-c", code], **values), out=self.out)))
        thread.start()
        files = long_run.paths(long_run.state_folder(self.folder.name), "job")
        for _ in range(100):
            if (long_run.read_json(files["state"]) or {}).get("pid"):
                break
            time.sleep(0.05)
        return thread, result

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def files(self):
        return long_run.paths(long_run.state_folder(self.folder.name), "job")

    def test_a_quick_command_passes_its_result_and_is_remembered(self):
        code = long_run.run(self.args(command=[PY, "-c", "print('one'); print('two')"]), out=self.out)
        self.assertEqual(0, code)
        self.assertIn("開始：job（沒有預期時間，只看有沒有卡住）", self.printed[0])
        self.assertTrue(self.printed[-2].startswith("跑完：job 花了 "), self.printed)
        saved = long_run.read_json(self.files()["state"])
        self.assertEqual((2, "two", True), (saved["lines"], saved["last_line"], saved["finished"]))
        with open(self.files()["log"], encoding="utf-8") as f:
            self.assertEqual(["one", "two"], f.read().split())
        self.assertGreater(long_run.read_json(self.files()["history"])["seconds"], 0)
        # 第二次：預期時間是上一次成功的時間
        self.printed = []
        long_run.run(self.args(command=[PY, "-c", "print('again')"]), out=self.out)
        self.assertIn("依上一次成功的時間", self.printed[0])

    def test_a_failing_command_keeps_its_exit_code_and_is_not_remembered(self):
        code = long_run.run(self.args(command=[PY, "-c", "import sys; print('bad'); sys.exit(7)"]), out=self.out)
        self.assertEqual(7, code)
        self.assertIsNone(long_run.read_json(self.files()["history"]))
        self.assertEqual(long_run.DONE_FAILED, long_run.wait(self.args(), out=self.out))

    def test_the_given_expectation_is_used_when_there_is_no_history(self):
        long_run.run(self.args(command=[PY, "-c", "pass"], expect=120.0), out=self.out)
        self.assertIn("開始：job（預期約 2 分鐘，你給的）", self.printed[0])

    def test_the_given_expectation_wins_over_the_last_time(self):
        """同一個名稱這一次跑的東西不一樣：上一次幾秒就結束，不能蓋過這一次給的"""
        os.makedirs(long_run.state_folder(self.folder.name), exist_ok=True)
        long_run.write_json(self.files()["history"], {"seconds": 12.0, "at": 0})
        long_run.run(self.args(command=[PY, "-c", "pass"], expect=840.0), out=self.out)
        self.assertIn("開始：job（預期約 14 分鐘，你給的）", self.printed[0])
        self.assertEqual(840.0, long_run.read_json(self.files()["state"])["expect"])

    def test_the_last_time_is_used_when_nothing_is_given(self):
        os.makedirs(long_run.state_folder(self.folder.name), exist_ok=True)
        long_run.write_json(self.files()["history"], {"seconds": 120.0, "at": 0})
        long_run.run(self.args(command=[PY, "-c", "pass"]), out=self.out)
        self.assertIn("開始：job（預期約 2 分鐘，依上一次成功的時間）", self.printed[0])

    def test_waiting_ends_early_when_overdue_and_the_command_still_finishes(self):
        os.makedirs(long_run.state_folder(self.folder.name), exist_ok=True)
        long_run.write_json(self.files()["history"], {"seconds": 0.2, "at": 0})
        thread, result = self.start("import time\nfor n in range(15):\n    print(n, flush=True)\n    time.sleep(0.1)\n")
        self.printed = []
        code = long_run.wait(self.args(), out=self.out)
        self.assertEqual(long_run.OVERDUE, code)
        self.assertTrue(self.printed[0].startswith("超過預期：job 已經跑 "), self.printed)
        self.assertTrue(thread.is_alive(), "超過預期時不可以停掉指令")
        # 再等一次：這次等到跑完
        while True:
            code = long_run.wait(self.args(), out=self.out)
            if code != long_run.OVERDUE:
                break
        thread.join(timeout=20)
        self.assertEqual(long_run.DONE_OK, code)
        self.assertEqual([0], result)
        self.assertEqual("14", long_run.read_json(self.files()["state"])["last_line"])

    def test_a_silent_command_is_reported_but_not_stopped(self):
        thread, result = self.start("import time; time.sleep(4)")
        self.printed = []
        code = long_run.wait(self.args(stall=0.8), out=self.out)
        self.assertEqual(long_run.STALLED, code)
        self.assertTrue(self.printed[0].startswith("看起來卡住：job 已經 "), self.printed)
        self.assertIn("沒有停掉它。要停：python tools/long_run.py stop --name job", self.printed[-1])
        self.assertTrue(thread.is_alive())
        thread.join(timeout=20)
        self.assertEqual([0], result)

    def test_stopping_on_a_stall_also_stops_what_the_command_started(self):
        marker = os.path.join(self.folder.name, "child.pid")
        child = "import time; time.sleep(60)"
        parent = ("import subprocess, sys, time\n"
                  "p = subprocess.Popen([sys.executable, '-c', %r])\n"
                  "open(%r, 'w').write(str(p.pid))\n"
                  "time.sleep(60)\n" % (child, marker))
        thread, result = self.start(parent)
        for _ in range(100):
            if os.path.exists(marker) and self.read(marker):
                break
            time.sleep(0.05)
        child_pid = int(self.read(marker))
        self.assertTrue(long_run.alive(child_pid))
        code = long_run.wait(self.args(stall=0.8, stop_on_stall=True), out=self.out)
        self.assertEqual(long_run.STALLED, code)
        self.assertIn("已經停掉它（--stop-on-stall）。", self.printed[-1])
        thread.join(timeout=20)
        self.assertFalse(thread.is_alive())
        self.assertNotEqual([0], result)
        for _ in range(100):
            if not long_run.alive(child_pid):
                break
            time.sleep(0.05)
        self.assertFalse(long_run.alive(child_pid), "指令啟動的程序還留著")

    def test_stop_ends_a_running_command(self):
        thread, result = self.start("import time; time.sleep(60)")
        self.assertEqual(0, long_run.stop(self.args(), out=self.out))
        thread.join(timeout=20)
        self.assertFalse(thread.is_alive())
        self.assertEqual(long_run.NO_RECORD, long_run.stop(self.args(), out=self.out))

    def test_the_same_name_cannot_run_twice_at_once(self):
        thread, result = self.start("import time; time.sleep(3)")
        self.printed = []
        code = long_run.run(self.args(command=[PY, "-c", "pass"]), out=self.out)
        self.assertEqual(long_run.NO_RECORD, code)
        self.assertIn("job 已經在跑", self.printed[0])
        thread.join(timeout=20)
        self.assertEqual([0], result)

    def test_waiting_for_an_unknown_name_says_so(self):
        self.assertEqual(long_run.NO_RECORD, long_run.wait(self.args(name="nothing"), out=self.out))
        self.assertIn("沒有 nothing 的紀錄", self.printed[0])
        self.assertEqual(long_run.NO_RECORD, long_run.status(self.args(name="nothing"), out=self.out))

    def test_status_of_a_running_command(self):
        thread, result = self.start("import time; print('working', flush=True); time.sleep(2)")
        time.sleep(0.5)
        self.printed = []
        self.assertEqual(0, long_run.status(self.args(), out=self.out))
        self.assertTrue(self.printed[0].startswith("還在跑：job 已經跑 "), self.printed)
        self.assertIn("最後一行：working", self.printed[1])
        thread.join(timeout=20)


if __name__ == "__main__":
    unittest.main()
