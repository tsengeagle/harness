import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import mutate  # noqa: E402
import mutate_watch  # noqa: E402

PY = '"%s"' % sys.executable
TOOL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mutate.py")
CODE = "def can_borrow(open_loan):\n    if open_loan:\n        return False\n    return True\n"
TEST = ("import app\nassert app.can_borrow(False)\nassert not app.can_borrow(True), 'borrowed twice'\n"
        "print('2 checks')\nprint('ok')\n")
FAST = {"interval": 0.2, "min_free_memory_mb": 0, "min_free_disk_mb": 0}     # 測試用：看得很勤，不管這台電腦剩多少
HANG = "import time; time.sleep(120)\ndef can_borrow(open_loan):"


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        outside = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(outside.cleanup)
        self.outside = outside.name
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.write("app.py", CODE)
        self.write("check.py", TEST)
        self.write(".gitignore", "deps/\n")
        self.kept = []

    def tearDown(self):
        import shutil
        for folder in self.kept:
            shutil.rmtree(folder, ignore_errors=True)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def plan_file(self, *mutations, watch=None, **plan):
        plan = {"test": PY + " check.py", "mutations": list(mutations), "watch": dict(FAST, **(watch or {})), **plan}
        self.write("deps/plan.json", json.dumps(plan))
        return os.path.join(self.repo, "deps", "plan.json")

    def run_plan(self, *mutations, timeout=60, jobs=2, resume=None, **plan):
        said = []
        code = mutate.experiment(self.repo, mutate.load(self.plan_file(*mutations, **plan)), jobs, timeout, said.append, resume=resume)
        text = "\n".join(said)
        found = re.search(r"--resume (\S+)", text)
        if found:
            self.kept.append(found.group(1))
        return code, text

    def state_folder(self, text):
        return re.search(r"--resume (\S+)", text).group(1)

    def item(self, old="if open_loan:", new="if False:", name="m", **more):
        return {"name": name, "file": "app.py", "old": old, "new": new, **more}

    def hang(self, name="卡住", **more):
        return self.item("def can_borrow(open_loan):", HANG, name=name, **more)


class ResultTest(Case):
    def test_caught_when_the_test_notices(self):
        code, said = self.run_plan(self.item())
        self.assertEqual(0, code, said)
        self.assertRegex(said, r"\[1/1\] 抓到　  m  \d+ 秒")
        self.assertIn("弄壞 1 處：抓到 1、沒抓到 0、沒跑成 0", said)
        self.assertIn("結果：全部抓到", said)

    def test_a_survivor_is_reported(self):
        code, said = self.run_plan(self.item("    return True", "    return 1", name="活下來"), self.item())
        self.assertEqual(1, code)
        self.assertIn("沒抓到  活下來：測試沒有變紅", said)
        self.assertIn("沒抓到：活下來", said)
        self.assertIn("結果：有沒抓到的", said)

    def test_the_wrong_failure_is_not_a_catch(self):
        self.assertEqual(0, self.run_plan(self.item(expect="borrowed twice"))[0])
        code, said = self.run_plan(self.item("if open_loan:", "if open_loan", expect="borrowed twice"))
        self.assertEqual(1, code)
        self.assertIn("輸出沒有「borrowed twice」", said)

    def test_each_result_is_printed_with_its_place(self):
        _, said = self.run_plan(self.item(name="a"), self.item("    return True", "    return 1", name="b"), jobs=1)
        self.assertRegex(said, r"\[1/2\] 抓到　  a")
        self.assertRegex(said, r"\[2/2\] 沒抓到  b")
        self.assertRegex(said, r"對照組  .*check\.py  \d+ 秒，最長 \d+ 秒沒有輸出")

    def test_a_test_that_is_already_red_stops_the_experiment(self):
        self.write("check.py", "assert False\n")
        with self.assertRaisesRegex(mutate.CannotRun, "還沒改壞"):
            self.run_plan(self.item())

    def test_the_old_text_must_appear_exactly_once(self):
        for old in ("nothing", "return"):
            with self.assertRaisesRegex(mutate.CannotRun, "要剛好一次"):
                self.run_plan(self.item(old))

    def test_the_working_tree_is_not_touched_and_line_ends_are_kept(self):
        self.write("app.py", CODE.replace("\n", "\r\n"))
        self.assertEqual(0, self.run_plan(self.item("if open_loan:\n        return False", "if open_loan:\n        return True"))[0])
        with open(os.path.join(self.repo, "app.py"), newline="") as f:
            self.assertEqual(CODE.replace("\n", "\r\n"), f.read())

    def test_linked_folders_are_used_and_survive(self):
        self.write("deps/lib.py", "x = 1\n")
        self.write("check.py", "import sys\nsys.path.insert(0, 'deps')\nimport lib\n" + TEST)
        self.assertEqual(0, self.run_plan(self.item(expect="borrowed twice"), link=["deps"])[0])
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "deps", "lib.py")))

    def test_misspelled_fields_are_refused(self):
        with self.assertRaisesRegex(mutate.CannotRun, "不認得"):
            self.run_plan(self.item(expected="x"))
        with self.assertRaisesRegex(mutate.CannotRun, "watch 不認得的欄位：quiet"):
            self.run_plan(self.item(), watch={"quiet": 3})
        with self.assertRaisesRegex(mutate.CannotRun, "count"):
            self.run_plan(self.item(), count="no group")

    def test_what_was_not_checked_is_said(self):
        _, said = self.run_plan(self.item())
        self.assertIn("沒有檢查的：測試總數（實驗檔沒有寫 count）", said)
        _, said = self.run_plan(self.item(), count=r"(\d+) checks")
        self.assertNotIn("測試總數（", said)
        self.assertRegex(said, r"對照組  .*測試 2 個")


class CountTest(Case):
    """測試總數和對照組不同：沒有 expect 可以證明原因時是沒跑成。"""
    CRASH = ("def can_borrow(open_loan):", "raise SystemExit('broke before the tests')\ndef can_borrow(open_loan):")

    def test_no_total_and_no_expect_is_not_run(self):
        code, said = self.run_plan(self.item(*self.CRASH), count=r"(\d+) checks")
        self.assertEqual(2, code)
        self.assertIn("沒跑成  m：讀不到測試總數，也沒有寫 expect，分不出是不是對的原因", said)
        self.assertIn("結果：有沒跑成的，不算完成", said)

    def test_no_total_but_the_expected_failure_is_a_catch(self):
        code, said = self.run_plan(self.item(*self.CRASH, expect="broke before the tests"), count=r"(\d+) checks")
        self.assertEqual(0, code, said)
        self.assertIn("抓到　  m：讀不到測試總數；輸出有「broke before the tests」", said)

    def test_another_total_is_told(self):
        self.write("check.py", "import app\nok = app.can_borrow(False)\nprint('%d checks' % (2 if ok else 1))\nassert ok\nassert not app.can_borrow(True)\n")
        code, said = self.run_plan(self.item("    return True", "    return False"), count=r"(\d+) checks")
        self.assertEqual(2, code)
        self.assertIn("測試總數 1，和對照組的 2 不同", said)

    def test_the_last_total_in_the_output_counts(self):
        self.assertEqual(7, mutate.test_count(r"TOTAL: (\d+)|Executed (\d+) of", "Executed 3 of 9\nExecuted 7 of 9\n"))
        self.assertIsNone(mutate.test_count(r"TOTAL: (\d+)", "nothing"))
        self.assertIsNone(mutate.test_count(None, "TOTAL: 3"))


class WatchTest(Case):
    def test_a_silent_hang_is_stopped_and_says_where(self):
        started = time.time()
        code, said = self.run_plan(self.hang(), watch={"quiet_seconds": 1.5}, jobs=1)
        self.assertLess(time.time() - started, 60)
        self.assertEqual(2, code)
        self.assertRegex(said, r"沒跑成  卡住：\d+ 秒沒有輸出.*停在「執行測試」")
        self.assertIn("重跑    卡住（一次只跑一處）", said)
        self.assertIn("沒跑成：卡住", said)

    def test_a_slow_one_that_keeps_printing_is_stopped_by_time(self):
        noisy = "import time\nfor n in range(600):\n    print(n, flush=True)\n    time.sleep(0.2)\ndef can_borrow(open_loan):"
        code, said = self.run_plan(self.item("def can_borrow(open_loan):", noisy, name="很慢"),
                                   watch={"slow_factor": 1, "slow_extra_seconds": 2, "quiet_seconds": 100}, jobs=1)
        self.assertEqual(2, code)
        self.assertRegex(said, r"沒跑成  很慢：花了 \d+ 秒，超過門檻 \d+ 秒（對照組 \d+ 秒），停在「執行測試」")

    def test_the_timeout_is_still_a_backstop(self):
        code, said = self.run_plan(self.hang(), watch={"quiet_seconds": 100, "slow_extra_seconds": 100}, timeout=3, jobs=1)
        self.assertEqual(2, code)
        self.assertIn("沒跑成  卡住：超過 3 秒（--timeout）", said)

    def test_one_problem_does_not_stop_the_rest_and_is_rerun_alone(self):
        marker = os.path.join(self.outside, "busy").replace("\\", "/")
        open(marker, "w").close()
        once = "import os, time\nif os.path.exists(%r):\n    os.remove(%r)\n    time.sleep(120)\ndef can_borrow(open_loan):\n    return True\ndef unused(open_loan):" % (marker, marker)
        code, said = self.run_plan(self.item("def can_borrow(open_loan):", once, name="第一次卡住"), self.item(name="正常"),
                                   watch={"quiet_seconds": 1.5}, jobs=1)
        self.assertEqual(0, code, said)
        self.assertIn("沒跑成  第一次卡住", said)
        self.assertRegex(said, r"\[2/2\] 抓到　  正常")
        self.assertRegex(said, r"\[1/2\] 抓到　  第一次卡住：重跑後")
        self.assertIn("抓到 2、沒抓到 0、沒跑成 0", said)

    def test_two_in_a_row_stop_everything_and_the_rest_can_be_resumed(self):
        marker = os.path.join(self.outside, "busy").replace("\\", "/")
        open(marker, "w").close()
        stuck = "import os, time\nif os.path.exists(%r):\n    time.sleep(120)\ndef can_borrow(open_loan):\n    return True\ndef unused(open_loan):" % marker
        items = [self.item(name="一"), self.item("def can_borrow(open_loan):", stuck, name="二"),
                 self.item("def can_borrow(open_loan):", stuck + " ", name="三"), self.item("    return True", "    return 1", name="四")]
        code, said = self.run_plan(*items, watch={"quiet_seconds": 1.5}, jobs=1)
        self.assertEqual(2, code)
        self.assertIn("全部停：連續 2 處沒跑成，先停下來看原因", said)
        self.assertIn("抓到 1、沒抓到 0、沒跑成 2、還沒跑 1", said)
        self.assertNotIn("四", said.split("全部停")[0].split("弄壞")[0])
        self.assertNotIn("重跑", said)
        os.remove(marker)
        code, said = self.run_plan(*items, watch={"quiet_seconds": 1.5}, jobs=1, resume=self.state_folder(said))
        self.assertIn("接續    已經有結果的 1 處不重跑", said)
        self.assertNotRegex(said, r"\] 抓到　  一")
        self.assertIn("抓到 3、沒抓到 1、沒跑成 0", said)
        self.assertEqual(1, code)

    def test_changed_code_cannot_be_resumed(self):
        code, said = self.run_plan(self.hang(), watch={"quiet_seconds": 1.5}, jobs=1)
        folder = self.state_folder(said)
        self.write("check.py", TEST + "print('changed')\n")
        with self.assertRaisesRegex(mutate.CannotRun, "實驗檔或程式改過，不能接續"):
            self.run_plan(self.hang(), watch={"quiet_seconds": 1.5}, jobs=1, resume=folder)
        with self.assertRaisesRegex(mutate.CannotRun, "沒有 state.json"):
            self.run_plan(self.item(), resume=self.outside)

    def test_a_baseline_that_hangs_is_stopped_and_says_what_is_in_the_way(self):
        self.write("check.py", "import time\nprint('starting', flush=True)\ntime.sleep(120)\n")
        self.write("deps/.lock", str(os.getpid()))      # 主人還在，開始前不擋；卡住時要提到它
        started = time.time()
        with self.assertRaisesRegex(mutate.CannotRun, r"對照組沒有跑完（還沒改壞就卡住）.*\n\d+ 秒沒有輸出.*停在「對照組」；鎖定檔 deps/\.lock 存在"):
            self.run_plan(self.item(), watch={"baseline_quiet_seconds": 1.5, "locks": ["deps/.lock"]}, timeout=15)
        self.assertLess(time.time() - started, 15)

    def test_a_baseline_past_the_timeout_says_so(self):
        self.write("check.py", "import time\nfor n in range(600):\n    print(n, flush=True)\n    time.sleep(0.2)\n")
        self.write("deps/.lock", str(os.getpid()))
        with self.assertRaisesRegex(mutate.CannotRun, r"對照組超過 2 秒（--timeout）沒有跑完.*\n現在擋著的：鎖定檔 deps/\.lock 存在"):
            self.run_plan(self.item(), timeout=2, watch={"locks": ["deps/.lock"]})

    def test_a_red_baseline_also_says_what_is_in_the_way(self):
        self.write("check.py", "assert False\n")
        self.write("deps/.lock", str(os.getpid()))
        with self.assertRaisesRegex(mutate.CannotRun, r"還沒改壞，測試就沒有通過.*\n現在擋著的：鎖定檔 deps/\.lock 存在"):
            self.run_plan(self.item(), watch={"locks": ["deps/.lock"]})

    def test_too_little_memory_stops_everything(self):
        if mutate_watch.free_memory_mb() is None:
            self.skipTest("這個系統量不到記憶體")
        code, said = self.run_plan(self.hang(), watch={"min_free_memory_mb": 10 ** 9, "quiet_seconds": 100}, jobs=1)
        self.assertEqual(2, code)
        self.assertRegex(said, r"全部停：可用的記憶體 [\d.]+ GB，低於")
        self.assertIn("結果：無法執行", said)

    def test_too_little_disk_stops_everything(self):
        code, said = self.run_plan(self.hang(), watch={"min_free_disk_mb": 10 ** 12, "quiet_seconds": 100}, jobs=1)
        self.assertEqual(2, code)
        self.assertRegex(said, r"全部停：磁碟的可用空間 [\d.]+ GB，低於")

    def test_a_project_file_changed_during_the_experiment_stops_everything(self):
        target = os.path.join(self.repo, "check.py").replace("\\", "/")
        edit = "import time\nopen(%r, 'a').write('# touched\\n')\ntime.sleep(120)\ndef can_borrow(open_loan):" % target
        code, said = self.run_plan(self.item("def can_borrow(open_loan):", edit), watch={"quiet_seconds": 100}, jobs=1)
        self.assertEqual(2, code)
        self.assertIn("全部停：實驗中專案的檔案被改過", said)

    def test_a_lock_whose_owner_is_gone_and_a_busy_port_block_the_start(self):
        self.write("deps/.lock", "999999999")
        with self.assertRaisesRegex(mutate.CannotRun, r"被擋住：鎖定檔 deps/\.lock 的主人（程序 999999999）已經不在"):
            self.run_plan(self.item(), watch={"locks": ["deps/.lock"]})
        self.write("deps/.lock", str(os.getpid()))
        self.assertEqual(0, self.run_plan(self.item(), watch={"locks": ["deps/.lock"]})[0], "主人還在的鎖不擋")
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            with self.assertRaisesRegex(mutate.CannotRun, "被擋住：連接埠 %d 被占用" % server.getsockname()[1]):
                self.run_plan(self.item(), watch={"ports": [server.getsockname()[1]]})


class TwoProcessTest(Case):
    """執行者與觀察者互相看著。這裡真的啟動工具。"""

    def start(self, link=(), **watch):
        plan = self.plan_file(self.hang(), watch=dict({"quiet_seconds": 100, "slow_extra_seconds": 100}, **watch), link=list(link))
        tool = subprocess.Popen([sys.executable, TOOL, plan, "--repo", self.repo, "--jobs", "1"], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=dict(os.environ, PYTHONUTF8="1"))
        self.addCleanup(mutate_watch.kill_tree, tool.pid)
        found = []

        def read():     # 另外一條線讀：進度沒有馬上印出來時，這裡會一直等，測試要自己判定失敗
            for raw in iter(tool.stdout.readline, b""):
                if "觀察者  已啟動" in raw.decode("utf-8"):
                    found.append(raw.decode("utf-8"))
                    return

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(30)
        self.assertTrue(found, "30 秒內沒有看到工具印出進度")
        folder = found[0].strip().split("狀態在 ")[1]
        self.kept.append(folder)
        return tool, folder

    def wait_for(self, what, seconds=60):
        deadline = time.time() + seconds
        while time.time() < deadline:
            found = what()
            if found:
                return found
            time.sleep(0.1)
        self.fail("等不到")

    def running_test(self, folder):
        state = mutate_watch.read_json(os.path.join(folder, "state.json")) or {}
        entries = [entry for entry in (state.get("slots") or {}).values() if entry.get("index", -1) >= 0 and entry.get("pid")]
        return entries[0]["pid"] if entries else None

    def test_when_the_executor_is_gone_the_watcher_cleans_up_and_reports(self):
        self.write("deps/lib.py", "x = 1\n")
        tool, folder = self.start(link=["deps"])
        child = self.wait_for(lambda: self.running_test(folder))
        top = mutate_watch.read_json(os.path.join(folder, "state.json"))["top"]
        self.assertTrue(os.path.isfile(os.path.join(top, "0", "deps", "lib.py")), "副本裡有連過去的目錄")
        tool.kill()         # 只停執行者，它啟動的測試還在
        tool.wait()
        self.assertTrue(mutate_watch.alive(child))
        report = self.wait_for(lambda: os.path.exists(os.path.join(folder, "report.txt")))
        self.assertTrue(report)
        self.wait_for(lambda: not mutate_watch.alive(child))
        with open(os.path.join(folder, "report.txt"), encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"執行者（程序 \d+）不見了，實驗還沒做完")   # 編號不一定是 tool.pid：venv 的 python 會再啟動一個
        self.assertIn("卡住（程序 %d）" % child, text)
        self.assertIn("暫存的副本：已刪除", text)
        self.assertFalse(os.path.exists(top), "留下的副本裡有改壞的檔案，要清掉")
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "deps", "lib.py")), "連過去的目錄不能被刪到")

    def test_when_the_watcher_is_gone_the_executor_stops(self):
        tool, folder = self.start()
        child = self.wait_for(lambda: self.running_test(folder))
        watcher = mutate_watch.read_json(os.path.join(folder, "watcher.json"))["pid"]
        mutate_watch.kill_tree(watcher)
        out, _ = tool.communicate(timeout=90)
        self.assertEqual(2, tool.returncode)
        self.assertIn("全部停：觀察者不見了，沒有人看著，不繼續跑", out.decode("utf-8"))
        self.assertFalse(mutate_watch.alive(child))

    def test_the_exit_code_of_the_tool(self):
        done = subprocess.run([sys.executable, TOOL, self.plan_file(self.item()), "--repo", self.repo], capture_output=True)
        self.assertEqual(0, done.returncode, done.stdout.decode("utf-8", "replace"))
        done = subprocess.run([sys.executable, TOOL, self.plan_file(self.item("nothing")), "--repo", self.repo], capture_output=True)
        self.assertEqual(2, done.returncode)
        self.assertIn("無法執行", done.stdout.decode("utf-8"))


class ProbeTest(unittest.TestCase):
    def test_alive(self):
        self.assertTrue(mutate_watch.alive(os.getpid()))
        self.assertFalse(mutate_watch.alive(999999999))
        self.assertFalse(mutate_watch.alive(None))

    def test_kill_tree_stops_the_children_too(self):
        script = "import subprocess, sys, time\nchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\nprint(child.pid, flush=True)\ntime.sleep(120)\n"
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        parent = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, **options)
        child = int(parent.stdout.readline())
        self.assertTrue(mutate_watch.alive(child))
        mutate_watch.kill_tree(parent.pid)
        parent.wait()
        deadline = time.time() + 10
        while mutate_watch.alive(child) and time.time() < deadline:
            time.sleep(0.1)
        self.assertFalse(mutate_watch.alive(child))

    def test_sweep_removes_copies_whose_executor_is_gone_but_not_what_they_link_to(self):
        with tempfile.TemporaryDirectory() as temp:
            real = os.path.join(temp, "real-deps")
            os.makedirs(real)
            open(os.path.join(real, "lib.py"), "w").close()

            def left_behind(name, executor):
                top = os.path.join(temp, "mutate-" + name)
                os.makedirs(os.path.join(top, "0"))
                open(os.path.join(top, "0", "app.py"), "w").close()
                link = os.path.join(top, "0", "deps")
                mutate.link(real, link)
                state = os.path.join(temp, "mutate-state-" + name)
                os.makedirs(state)
                mutate_watch.write_json(os.path.join(state, "state.json"),
                                        {"executor_pid": executor, "top": top, "linked": [link], "results": {"0": {"result": "抓到"}}})
                return top, state

            gone, gone_state = left_behind("gone", 999999999)
            mine, _ = left_behind("mine", os.getpid())
            os.makedirs(os.path.join(temp, "mutate-state-empty"))
            cleaned = mutate_watch.sweep(temp)
            self.assertEqual(1, len(cleaned), cleaned)
            self.assertIn("執行者 999999999 已經不在", cleaned[0])
            self.assertFalse(os.path.exists(gone))
            self.assertTrue(os.path.isfile(os.path.join(gone_state, "state.json")), "結果留著，可以接續")
            self.assertTrue(os.path.isdir(mine), "執行者還在的不動")
            self.assertTrue(os.path.isfile(os.path.join(real, "lib.py")), "連過去的目錄不能被刪到")
            mutate_watch.unlink(os.path.join(mine, "0", "deps"))
            self.assertEqual([], mutate_watch.sweep(temp))

    def test_links_are_taken_away_before_the_copies_are_deleted(self):
        """不能靠刪目錄的函式自己認得連結：舊版的 Python 會沿著連結刪進去。"""
        with tempfile.TemporaryDirectory() as temp:
            real, top = os.path.join(temp, "real-deps"), os.path.join(temp, "copies")
            os.makedirs(real)
            os.makedirs(os.path.join(top, "0"))
            link = os.path.join(top, "0", "deps")
            mutate.link(real, link)
            seen = []
            original = mutate_watch.shutil.rmtree

            def rmtree(path, **options):
                seen.append(os.path.lexists(link))
                original(path, **options)

            mutate_watch.shutil.rmtree = rmtree
            try:
                self.assertIsNone(mutate_watch.remove_copies(top, [link]))
            finally:
                mutate_watch.shutil.rmtree = original
            self.assertEqual([False], seen, "開始刪目錄時，連結要已經拿掉")
            self.assertTrue(os.path.isdir(real))

    def test_json_is_replaced_whole(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            self.assertEqual("x", mutate_watch.read_json(path, "x"))
            mutate_watch.write_json(path, {"a": "中"})
            self.assertEqual({"a": "中"}, mutate_watch.read_json(path))
            self.assertEqual(["s.json"], os.listdir(folder))


if __name__ == "__main__":
    unittest.main()
