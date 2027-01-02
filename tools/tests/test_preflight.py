"""結束前的檢查：計數、訊息相同、狀態、設定檔。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import preflight  # noqa: E402

PY = '"%s"' % sys.executable.replace("\\", "/")
OK = PY + ' -c "print(1)"'


def failing(message):
    return PY + ' -c "import sys; print(\'[未通過] %s\'); sys.exit(1)"' % message


def from_file(name):
    """讀工作目錄裡不進版控的檔案來決定通過與否，測試可以中途改它。"""
    return PY + ' -c "import sys; t=open(\'.git/%s\').read().strip(); print(t); sys.exit(1 if t else 0)"' % name


class PreflightTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.remote = os.path.join(folder.name, "remote.git")
        self.repo = os.path.join(folder.name, "work")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        subprocess.run(["git", "clone", "-q", self.remote, self.repo], check=True, capture_output=True)
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("config", "commit.gpgsign", "false")
        self.write("README.md", "x\n")
        self.commit("first")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("fetch", "-q")
        self.git("switch", "-q", "-c", "feat/x")
        self.requests = []
        original = preflight.read_merge_requests
        preflight.read_merge_requests = lambda repo, branch: self.requests
        self.addCleanup(setattr, preflight, "read_merge_requests", original)
        self.open_requests, self.asked = [], []
        original_open = preflight.read_open_requests
        preflight.read_open_requests = lambda repo, related: self.asked.append(related) or self.open_requests
        self.addCleanup(setattr, preflight, "read_open_requests", original_open)
        self.minute = 0

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True).stdout.decode().strip()

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def config(self, checks, extra=""):
        lines = ["base: origin/main", "checks:"]
        for name, command in checks:
            lines.append("  - id: %s" % name)
            if command:
                lines.append("    run: '%s'" % command.replace("'", "''"))
        self.write("law/preflight.yaml", "\n".join(lines) + "\n" + extra)
        self.commit("config")
        self.git("push", "-q", "-u", "origin", "feat/x")

    def check(self, **kwargs):
        printed = []
        self.minute += 1
        try:
            code = preflight.run(self.repo, now="2026-12-30 10:%02d" % self.minute, out=printed.append, **kwargs)
        except preflight.CannotCheck as error:
            return 2, str(error)
        return code, "\n".join(printed)

    def set_message(self, text, name="state"):
        with open(os.path.join(self.repo, ".git", name), "w", encoding="utf-8") as f:
            f.write(text)

    # 檢查的結果

    def test_all_passing(self):
        self.config([("a", OK), ("b", OK)])
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("[通過] a", out)
        self.assertIn("本機的規定 2 項：通過 2。", out)
        self.assertTrue(out.endswith("結果：通過"))

    def test_one_failing(self):
        self.config([("a", OK), ("b", failing("R-06 app/x.py:12"))])
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("[未通過] b            [未通過] R-06 app/x.py:12（第 1 次）", out)
        self.assertIn("通過 1、未通過 1", out)
        self.assertTrue(out.endswith("結果：未通過"))

    def test_slow_checks_are_skipped_only_with_fast(self):
        self.config([("a", OK), ("slow-one", failing("慢"))], "")
        self.write("law/preflight.yaml", "base: origin/main\nchecks:\n  - id: a\n    run: '%s'\n  - id: slow-one\n    run: '%s'\n    slow: true\n"
                   % (OK.replace("'", "''"), failing("慢").replace("'", "''")))
        code, out = self.check(fast=True)
        self.assertEqual(code, 0, out)
        self.assertIn("[沒有跑] slow-one", out)
        self.assertIn("沒有跑 1（slow-one：--fast 不跑慢的）", out)
        self.assertEqual(self.check()[0], 1)

    def test_a_check_that_cannot_run_or_times_out_fails(self):
        self.write("law/preflight.yaml", "base: origin/main\nchecks:\n  - id: a\n    run: no-such-program-xyz\n  - id: b\n    run: '%s'\n    timeout: 1\n"
                   % (PY + ' -c "import time; time.sleep(5)"').replace("'", "''"))
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("[未通過] a", out)
        self.assertIn("超過 1 秒", out)

    def test_the_line_with_a_file_and_line_number_is_shown_first(self):
        self.config([("a", PY + ' -c "import sys; print(\'[未通過] 標題\'); print(\'    app/x.py:12: print\'); sys.exit(1)"')])
        code, out = self.check()
        self.assertIn("app/x.py:12: print；另外 1 行", out)

    def test_exit_code_two_is_reported_as_cannot_check(self):
        self.config([("a", PY + ' -c "import sys; print(\'壞了\'); sys.exit(2)"')])
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("無法檢查：壞了", out)

    # 修不好就停

    def test_three_identical_failures_stop(self):
        self.config([("rules", failing("R-06 app/x.py:12"))])
        self.assertEqual(self.check()[0], 1)
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("（第 2 次，訊息相同）", out)
        code, out = self.check()
        self.assertEqual(code, 3, out)
        self.assertIn("停下來回報：rules 連續 3 次沒有進展。", out)
        self.assertIn("第 1 次 2026-12-30 10:01", out)
        self.assertIn("第 3 次 2026-12-30 10:03　同上", out)
        self.assertIn("不要再改", out)
        self.assertTrue(out.endswith("結果：停下來回報"))

    def test_a_changed_message_restarts_the_count(self):
        self.config([("rules", from_file("state"))])
        self.set_message("[未通過] 5 處")
        self.check()
        self.check()
        self.set_message("[未通過] 3 處")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertNotIn("訊息相同", out)
        self.assertEqual(self.check()[0], 1)
        self.assertEqual(self.check()[0], 3)

    def test_times_and_durations_do_not_count_as_a_change(self):
        self.assertEqual(preflight.fingerprint(["FAILED x in 1.23s 10:02:11"]), preflight.fingerprint(["FAILED x in 9.5s 11:40:00"]))
        self.assertNotEqual(preflight.fingerprint(["R-06 a.py:12"]), preflight.fingerprint(["R-06 a.py:13"]))

    def test_total_failures_stop_even_when_the_message_keeps_changing(self):
        self.config([("rules", from_file("state"))], "stall: { same: 3, total: 4 }\n")
        for number in range(3):
            self.set_message("[未通過] 第 %d 種" % number)
            self.assertEqual(self.check()[0], 1)
        self.set_message("[未通過] 又一種")
        code, out = self.check()
        self.assertEqual(code, 3, out)
        self.assertIn("停下來回報：rules 累計 4 次未通過。", out)

    def test_passing_resets_the_count(self):
        self.config([("rules", from_file("state"))])
        self.set_message("[未通過] 壞")
        self.check()
        self.check()
        self.set_message("")
        self.assertEqual(self.check()[0], 0)
        self.set_message("[未通過] 壞")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("（第 1 次）", out)

    def test_clear_needs_a_reason_and_is_recorded(self):
        self.config([("rules", failing("壞"))])
        for _ in range(3):
            self.check()
        self.assertEqual(self.check()[0], 3)
        self.assertEqual(self.check(clear="  ")[0], 2)
        code, out = self.check(clear="負責人 2026-12-30 說可以繼續")
        self.assertEqual(code, 0)
        self.assertIn("負責人 2026-12-30 說可以繼續", out)
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("（第 1 次）", out)
        with open(os.path.join(self.repo, ".git", preflight.RECORD), encoding="utf-8") as f:
            record = json.load(f)
        self.assertEqual(record["feat/x"]["cleared"][0]["reason"], "負責人 2026-12-30 說可以繼續")

    def test_counts_are_per_branch(self):
        self.config([("rules", failing("壞"))])
        self.check()
        self.check()
        self.git("switch", "-q", "-c", "feat/y")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("（第 1 次）", out)

    def test_the_record_is_not_in_the_work_tree(self):
        self.config([("rules", failing("壞"))])
        self.check()
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_broken_record_cannot_be_checked(self):
        self.config([("a", OK)])
        self.set_message("{壞", preflight.RECORD)
        self.assertEqual(self.check()[0], 2)

    # 只差簽章

    def test_law_check_waiting_only_for_the_signature_passes_and_is_not_counted(self):
        self.config([("law-check", None)])
        self.write("harness-core/law_check.py",
                   "import sys\nprint('  [通過] 甲')\nprint('  [未通過] 有 1 個有效的核准簽章 — 有效 0 個')\nsys.exit(1)\n")
        for _ in range(4):
            code, out = self.check()
            self.assertEqual(code, 0, out)
        self.assertIn("只差核准簽章", out)
        self.assertIn("等簽章 1", out)
        self.assertTrue(out.endswith("結果：通過（等簽章）"))

    def test_law_check_failing_on_something_else_too_fails(self):
        self.config([("law-check", None)])
        self.write("harness-core/law_check.py",
                   "import sys\nprint('  [未通過] 問題側的修改都在涵蓋清單內')\nprint('  [未通過] 有 1 個有效的核准簽章')\nsys.exit(1)\n")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("另外 1 行", out)

    def test_builtin_checks_without_their_folder_are_not_run(self):
        self.config([("rules", None), ("principles", None), ("spec-lint", None), ("law-check", None)])
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("[沒有跑] rules        沒有 law/rules", out)
        self.assertIn("沒有跑 4", out)

    def test_builtin_commands(self):
        for name in ("law/rules", "law/principles", "specs"):
            os.makedirs(os.path.join(self.repo, name))
        for name in ("law_check.py", "rule_check.py", "principle_check.py", "spec_lint.py"):
            self.write("harness-core/" + name, "")
        for name, script in (("law-check", "law_check.py"), ("rules", "rule_check.py"),
                             ("principles", "principle_check.py"), ("spec-lint", "spec_lint.py")):
            command, reason = preflight.builtin_command(name, self.repo, "origin/main")
            self.assertIsNone(reason)
            self.assertTrue(command[2].endswith(script), command)
        command, _ = preflight.builtin_command("ruling-id", self.repo, "origin/main")
        self.assertEqual(command[2:], ["check", "--repo", self.repo, "--base", "origin/main"])

    # 狀態

    def test_state_clean_pushed_open(self):
        self.config([("a", OK)])
        self.requests = [{"iid": 7, "state": "opened"}]
        code, out = self.check()
        self.assertEqual(code, 0)
        self.assertIn("沒有還沒提交的修改", out)
        self.assertIn("已經推上去，和遠端相同", out)
        self.assertIn("!7 開著，還沒合併", out)
        self.assertIn("沒有新的提交", out)
        self.assertRegex(out, r"簽章\s+還沒有")
        self.assertIn("MR：!7 開著，還沒合併。", out)

    def test_state_other_amendments_touching_the_same_files(self):
        self.config([("a", OK)])
        self.assertRegex(self.check()[1], r"別的修法\s+沒有跑：origin/main 沒有 law/manifest.txt")
        # 目標分支有清冊與裁決
        self.git("switch", "-q", "-c", "base", "origin/main")
        self.write("law/manifest.txt", "@decision-log law/decision-log.md\n@decision-dir law/decisions/\n")
        self.write("law/decision-log.md", "## D-001 甲\n")
        self.write("ci.yml", "a\n")
        self.commit("law")
        self.git("push", "-q", "origin", "HEAD:main")
        # 別人的修法：簽章了，也改 ci.yml
        self.git("switch", "-q", "-c", "law/other")
        self.write("law/decisions/D-002.md", "## D-002 別人的\n")
        self.write("ci.yml", "b\n")
        self.commit("law: D-002")
        self.git("commit", "-q", "--allow-empty", "-m", "approve: x @ 1")
        self.git("push", "-q", "origin", "law/other")
        # 我的修法
        self.git("switch", "-q", "-c", "law/mine", "origin/main")
        self.config([("a", OK)])
        self.write("law/decisions/D-003.md", "## D-003 我的\n")
        self.commit("law: D-003")
        self.assertRegex(self.check()[1], r"別的修法\s+沒有別的修法和你改到相同的檔案")
        self.write("ci.yml", "c\n")
        self.commit("ci")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"別的修法\s+D-002（已簽章）也改到 ci.yml：它先合併時，改到同一個位置（有衝突）這一張才要接上去重簽；沒有衝突不用。先告訴負責人")

    def test_the_failing_line_is_shown_not_the_first_line(self):
        """ruling_id.py 用的是 [不通過]：要顯示擋下來的那一行，不是它前面那一行說明。"""
        lines = preflight.failing_lines("這個分支新增的裁決：D-066\n  [不通過] D-066 也被別的分支用了（origin/law/x）：別人的\n結果：不通過，不要推送\n")
        self.assertEqual(["[不通過] D-066 也被別的分支用了（origin/law/x）：別人的"], lines)

    def test_state_lists_every_open_request_of_the_account(self):
        """「等負責人處理」的清單以這一行為準：整個帳號開著的 MR，不只這個分支的。"""
        self.config([("a", OK)])
        code, out = self.check()
        self.assertRegex(out, r"開著的 MR\s+這個帳號沒有開著的 MR")
        self.assertEqual([[]], self.asked)
        self.git("remote", "set-url", "origin", "https://git.example.com/team/web.git")
        self.open_requests = [
            {"project": "team/api", "iid": 211, "title": "law: D-076 排除清單", "conflicts": False},
            {"project": "team/web", "iid": 12, "title": "build: " + "很長的標題" * 10, "conflicts": True},
            {"project": "team/web", "iid": 9, "title": "law: D-066", "conflicts": False},
        ]
        line = preflight.open_requests_line(self.repo, ["team/api"])
        self.assertEqual("這個帳號有 3 張還沒合併：!9 law: D-066；!12 build: %s…（有衝突）；api !211 law: D-076 排除清單"
                         % ("很長的標題" * 10)[:33], line)
        self.open_requests = None
        self.assertIn("沒有跑：glab 沒有登入或讀不到", preflight.open_requests_line(self.repo, []))

    def test_related_projects_come_from_the_config(self):
        self.config([("a", OK)], extra="related: [team/api, group/sub/other]\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertEqual([["team/api", "group/sub/other"]], self.asked)
        self.config([("a", OK)], extra="related: team/api\n")
        code, out = self.check()
        self.assertEqual(code, 2, out)
        self.assertIn("related 是專案路徑的清單", out)

    def test_remote_project_reads_the_usual_url_forms(self):
        for url in ("https://git.example.com/team/web.git", "git@git.example.com:team/web.git",
                    "ssh://git@git.example.com:2222/team/web", "https://user@git.example.com/team/web/"):
            self.git("remote", "set-url", "origin", url)
            self.assertEqual(("git.example.com", "team/web"), preflight.remote_project(self.repo), url)

    def test_state_dirty_and_unpushed(self):
        self.config([("a", OK)])
        self.write("new.txt", "x\n")
        code, out = self.check()
        self.assertEqual(code, 0)
        self.assertIn("有 1 個還沒提交的修改", out)
        self.commit("more")
        self.assertIn("有 1 個提交還沒有推上去", self.check()[1])
        self.git("switch", "-q", "-c", "feat/new")
        self.assertIn("還沒有推上去", self.check()[1])

    def test_state_merged_with_commits_left_behind(self):
        self.config([("a", OK)])
        self.requests = [{"iid": 16, "state": "merged", "merged_at": "2026-12-30T08:41:00"}]
        self.git("push", "-q", "origin", "feat/x:main")
        self.git("fetch", "-q")
        out = self.check()[1]
        self.assertIn("!16 已經合併（2026-12-30 08:41）\n", out)
        self.assertIn("MR 已經合併，不用看", out)
        self.assertNotIn("簽章：", out)
        self.write("tool.py", "x\n")
        self.commit("tool")
        code, out = self.check()
        self.assertIn("!16 已經合併（2026-12-30 08:41）。這個分支有 1 個提交不在目標分支裡：", out)

    def test_state_latest_merge_request_wins_and_none(self):
        self.config([("a", OK)])
        self.requests = [{"iid": 3, "state": "closed"}, {"iid": 9, "state": "opened"}]
        self.assertIn("!9 開著", self.check()[1])
        self.requests = []
        self.assertIn("這個分支沒有 MR", self.check()[1])
        self.requests = None
        self.assertIn("沒有跑：glab 沒有登入或讀不到", self.check()[1])

    def test_state_base_moved_and_signed(self):
        self.config([("a", OK)])
        other = self.repo + "-other"
        subprocess.run(["git", "clone", "-q", self.remote, other], check=True, capture_output=True)
        for args in (["config", "user.email", "o@example.com"], ["config", "user.name", "o"],
                     ["commit", "-q", "--allow-empty", "-m", "base moves"], ["push", "-q", "origin", "HEAD:main"],
                     ["switch", "-q", "feat/x"], ["commit", "-q", "--allow-empty", "-m", "approve: 2026-12-30-x @ abc"],
                     ["push", "-q", "origin", "feat/x"]):
            subprocess.run(["git", "-C", other, *args], check=True, capture_output=True)
        self.git("fetch", "-q")
        code, out = self.check()
        self.assertIn("有 1 個這個分支沒有的提交", out)
        self.assertIn("已經簽章（approve: 2026-12-30-x @ abc）。不要再推這個分支", out)
        self.assertIn("遠端有 1 個你沒有的提交", out)
        self.assertIn("簽章：已經簽章。", out)

    def test_state_can_be_limited(self):
        self.config([("a", OK)], "state: [worktree]\n")
        out = self.check()[1]
        self.assertIn("工作目錄", out)
        self.assertNotIn("MR", out)

    # 設定檔

    def test_without_a_config_the_defaults_are_used_and_base_is_required(self):
        code, out = self.check()
        self.assertEqual(code, 2)
        self.assertIn("不知道目標分支", out)
        code, out = self.check(base="origin/main")
        self.assertIn("沒有 law/preflight.yaml，用預設", out)
        self.assertIn("[沒有跑] rules", out)

    def test_bad_configs_cannot_be_checked(self):
        for text, expected in (
            ("base: origin/main\nchecks: []\n", "至少要有一項"),
            ("base: origin/main\nchecks:\n  - id: mine\n", "不是內建的檢查，要寫 run"),
            ("base: origin/main\nchecks:\n  - id: rules\n  - id: rules\n", "重複了"),
            ("base: origin/main\nchecks:\n  - id: rules\n    skip: true\n", "可以加 run、slow、timeout"),
            ("base: origin/main\nchecks:\n  - id: rules\n    slow: 是\n", "slow 是 true 或 false"),
            ("base: origin/main\nstate: [mr]\n", "state 只能是"),
            ("base: origin/main\nstall: { same: 0, total: 8 }\n", "stall 要有"),
            ("base: origin/main\nextra: 1\n", "只能有 base"),
            ("checks:\n  - id: rules\n", "不知道目標分支"),
            ("base: [\n", "讀不懂"),
        ):
            with self.subTest(text=text):
                self.write("law/preflight.yaml", text)
                code, out = self.check()
                self.assertEqual(code, 2, out)
                self.assertIn(expected, out)

    def test_an_unknown_base_cannot_be_checked(self):
        self.assertEqual(self.check(base="origin/nope")[0], 2)

    # 每一步的時間
    def timed(self, *seconds):
        """假的時鐘：每一步開始與結束各問一次，照給的秒數前進。"""
        ticks = []
        total = 0.0
        for value in seconds:
            ticks += [total, total + value]
            total += value
        return lambda: ticks.pop(0)

    def test_a_quick_step_shows_no_time(self):
        self.config([("a", OK)])
        self.assertRegex(self.check(clock=self.timed(1.0))[1], r"\[通過\] a\s*\n")

    def test_a_long_step_shows_how_long_it_took_and_is_expected_next_time(self):
        self.config([("a", OK), ("b", OK)])
        first = self.check(clock=self.timed(700.0, 1.0))[1]
        self.assertRegex(first, r"\[通過\] a\s+11 分 40 秒\n")
        self.assertNotIn("開始，預期", first)
        second = self.check(clock=self.timed(842.0, 1.0))[1]
        self.assertIn("  … a 開始，預期約 12 分鐘\n", second)
        self.assertRegex(second, r"\[通過\] a\s+14 分 02 秒（預期約 12 分鐘）\n")
        self.assertRegex(second, r"\[通過\] b\s*\n")

    def test_a_step_much_slower_than_expected_says_so(self):
        self.config([("a", OK)])
        self.check(clock=self.timed(600.0))
        self.assertRegex(self.check(clock=self.timed(1300.0))[1], r"\[通過\] a\s+21 分 40 秒（預期約 10 分鐘），比預期慢\n")

    def test_a_failing_step_shows_its_time_but_does_not_change_the_expectation(self):
        self.config([("a", from_file("state"))])
        self.set_message("")
        self.check(clock=self.timed(600.0))
        self.set_message("[未通過] broken")
        self.assertRegex(self.check(clock=self.timed(30.0))[1], r"\[未通過\] a\s+.*broken.*　30 秒（預期約 10 分鐘）")
        self.set_message("")
        self.assertIn("預期約 10 分鐘", self.check(clock=self.timed(610.0))[1])

    def test_step_times_are_shared_between_branches(self):
        self.config([("a", OK)])
        self.check(clock=self.timed(600.0))
        self.git("checkout", "-q", "-b", "feat/y")
        self.git("push", "-q", "-u", "origin", "feat/y")
        self.assertIn("… a 開始，預期約 10 分鐘", self.check(clock=self.timed(600.0))[1])

    def test_command_line(self):
        self.config([("a", OK)])
        done = subprocess.run([sys.executable, os.path.join(HERE, "..", "preflight.py"), "--repo", self.repo, "--fast"],
                              capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout.decode("utf-8", "replace"))
        self.assertIn("結果：通過", done.stdout.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
