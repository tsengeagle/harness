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

    def test_missing_manifest_is_not_a_pass(self):
        self.run_git(self.repo, "rm", "-q", "law/manifest.txt")
        self.run_git(self.repo, "commit", "-q", "-m", "x")
        self.run_git(self.repo, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(2, self.tool("check")[0])


if __name__ == "__main__":
    unittest.main()
