"""用暫時的 git repo 測。執行：python -m unittest discover -s tools/tests"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import ruling_id  # noqa: E402

LOG = "law/decision-log.md"


class RulingIdTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.origin, self.repo, self.other = (os.path.join(folder.name, n) for n in ("origin.git", "me", "other"))
        self.run_git(folder.name, "init", "-q", "--bare", "-b", "main", self.origin)
        self.clone(self.repo)
        self.commit(self.repo, "init", ["D-001 甲", "D-002 乙"], manifest="@decision-log %s\n" % LOG)
        self.run_git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.clone(self.other)

    def run_git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True).stdout.decode().strip()

    def clone(self, path):
        self.run_git(os.path.dirname(path), "clone", "-q", self.origin, path)
        for key, val in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.run_git(path, "config", key, val)

    def commit(self, repo, message, titles, manifest=None):
        os.makedirs(os.path.join(repo, "law"), exist_ok=True)
        if manifest:
            with open(os.path.join(repo, "law/manifest.txt"), "w", encoding="utf-8") as file:
                file.write(manifest)
        with open(os.path.join(repo, LOG), "w", encoding="utf-8") as file:
            file.write("# 裁決\n\n" + "".join("## %s\n\n### D-900 是內文的小標題\n\n" % title for title in titles))
        self.run_git(repo, "add", "-A")
        self.run_git(repo, "commit", "-q", "-m", message)

    def branch(self, repo, name, titles, push=True):
        self.run_git(repo, "switch", "-q", "-c", name)
        self.commit(repo, "law: x", titles)
        if push:
            self.run_git(repo, "push", "-q", "origin", name)

    def tool(self, command, repo=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ruling_id.main([command, "--repo", repo or self.repo, "--base", "origin/main"])
        return code, out.getvalue()

    def assert_blocked(self, text):
        code, out = self.tool("check")
        self.assertEqual(1, code, out)
        self.assertIn(text, out)
        self.assertEqual(1, out.count("[不通過]"), out)

    def test_next_follows_the_target_branch(self):
        self.assertEqual((0, "D-003\n"), self.tool("next"))

    def test_next_skips_numbers_on_unmerged_branches(self):
        self.branch(self.other, "law/x", ["D-001 甲", "D-002 乙", "D-003 丙"])
        code, out = self.tool("next")
        self.assertEqual("D-004", out.splitlines()[0])
        self.assertIn("origin/law/x", out)

    def test_single_branch_clone_cannot_check(self):
        """只抓一個分支的副本看不到別人用掉的編號，不能給號。"""
        self.branch(self.other, "law/x", ["D-001 甲", "D-002 乙", "D-003 丙"])
        partial = self.repo + "-partial"
        self.run_git(os.path.dirname(partial), "clone", "-q", "--single-branch", "-b", "main", self.origin, partial)
        for command in ("next", "check"):
            code, out = self.tool(command, repo=partial)
            self.assertEqual(2, code, out)
            self.assertIn("origin/law/x", out)
        self.run_git(partial, "remote", "set-branches", "origin", "*")
        code, out = self.tool("next", repo=partial)
        self.assertEqual("D-004", out.splitlines()[0])

    def test_next_ignores_branches_deleted_on_the_remote(self):
        self.branch(self.other, "law/x", ["D-001 甲", "D-002 乙", "D-003 丙"])
        self.run_git(self.repo, "fetch", "-q")
        self.run_git(self.other, "push", "-q", "origin", "--delete", "law/x")
        self.assertEqual((0, "D-003\n"), self.tool("next"))

    def test_next_sees_local_branches_not_pushed_yet(self):
        self.branch(self.repo, "law/local", ["D-001 甲", "D-002 乙", "D-003 丙"], push=False)
        self.run_git(self.repo, "switch", "-q", "main")
        self.assertEqual("D-004", self.tool("next")[1].splitlines()[0])

    def test_check_passes_for_a_free_number(self):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"])
        code, out = self.tool("check")
        self.assertEqual(0, code, out)
        self.assertIn("D-003", out)

    def test_check_passes_after_retitling_my_own_pushed_branch(self):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"])
        self.commit(self.repo, "law: 改標題", ["D-001 甲", "D-002 乙", "D-003 我的新標題"])
        self.assertEqual(0, self.tool("check")[0])

    def test_check_blocks_a_number_taken_by_another_branch(self):
        self.branch(self.other, "law/x", ["D-001 甲", "D-002 乙", "D-003 別人的"])
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"], push=False)
        self.assert_blocked("D-003 也被別的分支用了（origin/law/x）：別人的")

    def test_check_blocks_a_number_already_merged(self):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"], push=False)
        self.commit(self.other, "x", ["D-001 甲", "D-002 乙", "D-003 別人的"])
        self.run_git(self.other, "push", "-q", "origin", "HEAD:main")
        code, out = self.tool("check")
        self.assertEqual(1, code)
        self.assertIn("D-003 已經被 origin/main 用掉：別人的", out)
        self.assertIn("1 個你還沒有的提交", out)

    def test_check_blocks_when_the_target_moved(self):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"], push=False)
        self.run_git(self.other, "commit", "-q", "--allow-empty", "-m", "x")
        self.run_git(self.other, "push", "-q", "origin", "HEAD:main")
        self.assert_blocked("origin/main 有 1 個你還沒有的提交")

    def test_check_blocks_the_same_number_twice(self):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的", "D-003 另一個"])
        self.assert_blocked("D-003 在裁決紀錄裡出現 2 次")

    def remote_commit_on_my_branch(self, message):
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"])
        self.run_git(self.other, "fetch", "-q")
        self.run_git(self.other, "switch", "-q", "law/mine")
        self.run_git(self.other, "commit", "-q", "--allow-empty", "-m", message)
        self.run_git(self.other, "push", "-q", "origin", "law/mine")

    def test_check_blocks_after_the_owner_signed(self):
        self.remote_commit_on_my_branch("approve: x @ 123")
        self.assert_blocked("已經有核准簽章")

    def test_check_blocks_when_my_remote_branch_moved(self):
        self.remote_commit_on_my_branch("fix: x")
        self.assert_blocked("有 1 個你沒有的提交")

    # ---- 一筆裁決一個檔案、佔位、看開著的修法----
    def use_folder(self):
        """清冊加上 @decision-dir，合併進目標分支。"""
        self.write(self.repo, "law/manifest.txt", "@decision-log %s\n@decision-dir law/decisions/\n" % LOG)
        self.run_git(self.repo, "add", "-A")
        self.run_git(self.repo, "commit", "-q", "-m", "decision dir")
        self.run_git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.run_git(self.other, "pull", "-q", "origin", "main")

    def write(self, repo, name, text):
        os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
        with open(os.path.join(repo, name), "w", encoding="utf-8") as file:
            file.write(text)

    def ruling_file(self, repo, branch, number, title, push=True, more=None):
        self.run_git(repo, "switch", "-q", "-c", branch)
        self.write(repo, "law/decisions/%s.md" % number, "## %s %s\n\n### Status\n\n`accepted`\n" % (number, title))
        for name, text in (more or {}).items():
            self.write(repo, name, text)
        self.run_git(repo, "add", "-A")
        self.run_git(repo, "commit", "-q", "-m", "law: %s %s" % (number, title))
        if push:
            self.run_git(repo, "push", "-q", "origin", branch)

    def test_rulings_in_the_folder_count_like_the_log(self):
        self.use_folder()
        self.ruling_file(self.other, "law/x", "D-003", "丙")
        code, out = self.tool("next")
        self.assertEqual("D-004", out.splitlines()[0])
        self.assertIn("D-003 已被還沒合併的分支使用：丙（origin/law/x）", out)
        self.ruling_file(self.repo, "law/mine", "D-003", "我的", push=False)
        self.assert_blocked("D-003 也被別的分支用了（origin/law/x）：丙")

    def test_check_passes_for_a_free_number_in_the_folder(self):
        self.use_folder()
        self.ruling_file(self.repo, "law/mine", "D-003", "我的")
        code, out = self.tool("check")
        self.assertEqual(0, code, out)
        self.assertIn("這個分支新增的裁決：D-003", out)

    def test_same_number_in_the_log_and_the_folder_is_twice(self):
        self.use_folder()
        self.ruling_file(self.repo, "law/mine", "D-002", "又一個")
        self.assert_blocked("D-002 在裁決紀錄裡出現 2 次")

    def test_reserve_holds_the_number_on_the_remote(self):
        code, out = self.tool("reserve")
        self.assertEqual(0, code, out)
        self.assertEqual(["D-003", "  已佔位：遠端分支 ruling/D-003"], out.splitlines())
        self.assertIn("ruling/D-003", self.run_git(self.origin, "branch", "--list"))
        self.assertIn("[skip ci]", self.run_git(self.origin, "log", "-1", "--format=%s", "ruling/D-003"))
        self.assertEqual("", self.run_git(self.repo, "status", "--porcelain"))
        # 另一個人接著取號：拿到下一號，也看得到前一個佔位
        code, out = self.tool("reserve", repo=self.other)
        self.assertEqual("D-004", out.splitlines()[0])
        self.assertIn("D-003 佔位 0 天，還沒有分支使用（ruling/D-003）", out)
        self.assertEqual("D-005", self.tool("next")[1].splitlines()[0])

    def test_reserve_takes_the_next_one_when_somebody_was_faster(self):
        """兩個人算出同一個編號：後推的那個被遠端拒絕，改取下一號。"""
        self.run_git(self.other, "push", "-q", "origin", "origin/main:refs/heads/ruling/D-003")
        seen = []
        number, _, _ = ruling_id.reserve(self.repo, "origin/main", live=None, out=seen.append)
        self.assertEqual("D-004", number)
        self.assertEqual(["D-003 剛被別人佔走，改取下一號"], seen)

    def test_reserve_removes_placeholders_of_merged_rulings_only(self):
        self.tool("reserve")                                   # D-003
        self.tool("reserve", repo=self.other)                  # D-004
        self.commit(self.other, "law: D-003", ["D-001 甲", "D-002 乙", "D-003 丙"])
        self.run_git(self.other, "push", "-q", "origin", "HEAD:main")
        code, out = self.tool("reserve")
        self.assertEqual(0, code, out)
        self.assertIn("已經合併、刪掉佔位：D-003", out)
        self.assertIn("D-005", out.splitlines())
        left = self.run_git(self.origin, "branch", "--list", "ruling/*")
        self.assertNotIn("D-003", left)
        self.assertIn("D-004", left)

    def test_a_placeholder_is_not_an_amendment(self):
        self.tool("reserve")
        self.branch(self.repo, "law/mine", ["D-001 甲", "D-002 乙", "D-003 我的"])
        self.assertEqual(0, self.tool("check")[0])
        code, out = self.tool("open")
        self.assertEqual("開著的修法 1 筆（目標 origin/main）：只有你的 D-003\n", out)

    def test_old_placeholders_are_pointed_out(self):
        self.tool("reserve")
        real = ruling_id.time.time
        ruling_id.time.time = lambda: real() + 9 * 86400
        self.addCleanup(setattr, ruling_id.time, "time", real)
        self.assertIn("D-003 佔位 9 天，還沒有分支使用（ruling/D-003）：超過 7 天，請問負責人要不要放掉", self.tool("next")[1])

    def test_open_lists_other_amendments_and_shared_files(self):
        self.use_folder()
        self.ruling_file(self.other, "law/x", "D-003", "丙", more={"ci.yml": "x\n", "only-x.txt": "x\n"})
        self.run_git(self.other, "commit", "-q", "--allow-empty", "-m", "approve: x @ 123")
        self.run_git(self.other, "push", "-q", "origin", "law/x")
        self.ruling_file(self.repo, "law/mine", "D-004", "我的", more={"ci.yml": "y\n"})
        self.tool("reserve", repo=self.other)                  # D-005，沒有分支
        code, out = self.tool("open")
        self.assertEqual(0, code, out)
        self.assertEqual([
            "開著的修法 2 筆（目標 origin/main）",
            "  D-003  丙   law/x   已簽章",
            "         和你改到相同的檔案：ci.yml",
            "  D-004  我的   law/mine   還沒簽章   ← 你在這裡",
            "佔位、還沒有分支：D-005（0 天）",
            "建議的順序：D-003 已經簽章，請負責人先合併它；你的 D-004 之後再接上去。",
        ], out.splitlines())

    def test_open_says_who_goes_first_is_undecided_when_nobody_signed(self):
        self.use_folder()
        self.ruling_file(self.other, "law/x", "D-003", "丙", more={"ci.yml": "x\n"})
        self.ruling_file(self.repo, "law/mine", "D-004", "我的", more={"ci.yml": "y\n"})
        out = self.tool("open")[1]
        self.assertIn("D-003 還沒簽章，也改到相同的檔案：先告訴負責人誰先誰後。", out)
        # 一筆裁決一個檔案之後，兩張修法沒有共同的檔案
        self.run_git(self.repo, "switch", "-q", "main")
        self.ruling_file(self.repo, "law/alone", "D-005", "另一題", push=False)
        out = self.tool("open")[1]
        self.assertNotIn("相同的檔案", out)
        self.assertNotIn("建議的順序", out)

    def test_missing_manifest_is_not_a_pass(self):
        self.run_git(self.repo, "rm", "-q", "law/manifest.txt")
        self.run_git(self.repo, "commit", "-q", "-m", "x")
        self.run_git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(2, self.tool("check")[0])


if __name__ == "__main__":
    unittest.main()
