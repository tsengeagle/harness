"""join_law、replay、leak_scan。用暫時的 git repo 測。"""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "..")
LOG = "law/decision-log.md"
CORE = os.path.join(TOOLS, "..", "harness-core", "law_check.py")
BASE_LOG = "# 裁決\n\n## D-001 甲\n\n內文\n"


class RepoTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.repo = os.path.join(folder.name, "repo")
        self.git("init", "-q", "-b", "main", self.repo, cwd=folder.name)
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            self.git("config", key, value)

    def git(self, *args, cwd=None, ok=(0,)):
        done = subprocess.run(["git", *args], cwd=cwd or self.repo, capture_output=True)
        self.assertIn(done.returncode, ok, done.stderr)
        return done.stdout.decode("utf-8").strip()

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return path

    def read(self, rel):
        with open(os.path.join(self.repo, rel), encoding="utf-8", newline="") as f:
            return f.read()

    def commit(self, message="x", **files):
        for rel, text in files.pop("files", {}).items():
            self.write(rel, text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def tool(self, name, *args):
        done = subprocess.run([sys.executable, os.path.join(TOOLS, name), "--repo", self.repo, *args], capture_output=True)
        return done.returncode, (done.stdout + done.stderr).decode("utf-8")


class JoinLawTest(RepoTest):
    def conflict(self, base, mine, theirs):
        self.commit(files={"law/manifest.txt": "@decision-log %s\n" % LOG, **base})
        self.git("switch", "-q", "-c", "mine")
        self.commit(files=mine)
        self.git("switch", "-q", "main")
        self.commit(files=theirs)
        self.git("switch", "-q", "mine")
        self.git("merge", "-q", "main", ok=(1,))

    def test_both_rulings_are_kept_with_the_target_first(self):
        self.conflict({LOG: BASE_LOG}, {LOG: BASE_LOG + "\n## D-003 我的\n\n三\n"}, {LOG: BASE_LOG + "\n## D-002 別人的\n\n二\n"})
        code, said = self.tool("join_law.py")
        self.assertEqual(0, code, said)
        self.assertEqual(BASE_LOG + "\n## D-002 別人的\n\n二\n\n## D-003 我的\n\n三\n", self.read(LOG))
        self.assertIn("UU", self.git("status", "--short"), "不代替人 git add")

    def test_the_same_number_needs_a_person(self):
        self.conflict({LOG: BASE_LOG}, {LOG: BASE_LOG + "\n## D-002 我的\n"}, {LOG: BASE_LOG + "\n## D-002 別人的\n"})
        before = self.read(LOG)
        code, said = self.tool("join_law.py")
        self.assertEqual(1, code)
        self.assertIn("兩邊都新增了 D-002", said)
        self.assertEqual(before, self.read(LOG))

    def test_changed_lines_need_a_person_and_nothing_is_written(self):
        self.conflict({LOG: BASE_LOG, "a.txt": "1\n"}, {LOG: BASE_LOG + "\n## D-003 我的\n", "a.txt": "2\n"},
                      {LOG: BASE_LOG + "\n## D-002 別人的\n", "a.txt": "3\n"})
        code, said = self.tool("join_law.py")
        self.assertEqual(1, code)
        self.assertIn("a.txt：有一邊修改或刪除了原有的內容：1", said)
        self.assertIn("<<<<<<<", self.read(LOG))
        self.assertEqual(0, self.tool("join_law.py", LOG)[0])
        self.assertNotIn("<<<<<<<", self.read(LOG))

    def test_lists_get_no_blank_line_code_gets_two_and_crlf_is_kept(self):
        self.conflict({"c.txt": "a\r\n", "t.py": "x = 1\n"}, {"c.txt": "a\r\nmine\r\n", "t.py": "x = 1\n\n\ndef mine():\n    pass\n"},
                      {"c.txt": "a\r\ntheirs\r\n", "t.py": "x = 1\n\n\ndef theirs():\n    pass\n"})
        code, said = self.tool("join_law.py")
        self.assertEqual(0, code, said)
        self.assertEqual("a\r\ntheirs\r\nmine\r\n", self.read("c.txt"))
        self.assertEqual("x = 1\n\n\ndef theirs():\n    pass\n\n\ndef mine():\n    pass\n", self.read("t.py"))

    def test_without_a_merge_it_cannot_run(self):
        self.commit(files={"law/manifest.txt": "@decision-log %s\n" % LOG})
        self.assertEqual(2, self.tool("join_law.py")[0])


class ReplayTest(RepoTest):
    def setUp(self):
        super().setUp()
        with open(CORE, encoding="utf-8") as f:
            self.checker = f.read()
        self.commit(files={"harness-core/law_check.py": self.checker, LOG: BASE_LOG, "src.txt": "1\n",
                           "law/manifest.txt": "@decision-log %s\n@amendments law/amendments/\n%s ruling\n" % (LOG, LOG)})
        for name, files in (("build", {"src.txt": "2\n"}), ("bad law", {LOG: "# 裁決\n\n## D-001 改掉\n"})):
            self.git("switch", "-q", "-c", "mr", "main")
            self.commit(files=files)
            self.git("switch", "-q", "main")
            self.git("merge", "-q", "--no-ff", "-m", "Merge " + name, "mr")
            self.git("branch", "-q", "-D", "mr")

    def test_the_same_checker_changes_nothing(self):
        code, said = self.tool("replay.py", "--ref", "main")
        self.assertEqual(0, code, said)
        self.assertIn("回放 2 張：0 張原本通過、新版不通過；1 張當時就沒有通過", said)

    def test_a_stricter_checker_is_reported(self):
        path = os.path.join(self.folder, "new.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write("print('  [未通過] 新的檢查')\nraise SystemExit(1)\n")
        code, said = self.tool("replay.py", "--ref", "main", "--checker", path)
        self.assertEqual(1, code)
        self.assertIn("Merge build\n    [未通過] 新的檢查", said.replace("\r", ""))
        self.assertNotIn("Merge bad law", said)

    def test_nothing_to_replay_is_not_a_pass(self):
        self.git("switch", "-q", "--orphan", "empty")
        self.commit()
        self.assertEqual(2, self.tool("replay.py", "--ref", "empty")[0])


class LeakScanTest(RepoTest):
    def scan(self, *args):
        path = os.path.join(self.folder, "words.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# 註解\nacme-?corp\n")
        return self.tool("leak_scan.py", "--ref", "main", "--words", path, *args)

    def test_clean_history_passes(self):
        self.commit(files={"a.md": "寫信到 me@example.com，主機 192.0.2.1，版本 10.2.145\n"})
        code, said = self.scan()
        self.assertEqual((0, "看了 1 個檔案的全部版本，命中 0 處"), (code, said.strip()))

    def test_every_place_is_searched(self):
        secret = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
        mail, address, link = "me@" + "corp.com.tw", "10.1." + "2.3", "https://claude" + ".ai/code/session_1"
        self.commit(files={"a.md": "一\n%s\n%s\n%s\n" % (mail, address, secret), "docs/ACME-Corp.md": "x\n"})
        self.commit("說明 " + link)
        code, said = self.scan()
        self.assertEqual(1, code)
        for part in ("a.md:2  電子郵件：" + mail, "a.md:3  內部網段的 IP：" + address, "a.md:4  私密金鑰：（不印出）",
                     "檔名 docs/ACME-Corp.md:1  內部字詞：ACME-Corp", "對話連結"):
            self.assertIn(part, said)

    def test_deleted_content_is_still_found_unless_it_is_already_public(self):
        self.commit(files={"a.md": "acmecorp\n"})
        self.commit(files={"a.md": "x\n"})
        self.assertEqual(1, self.scan()[0])
        self.assertEqual(0, self.scan("--base", "main~1")[0])

    def test_confirmed_places_are_listed_and_stale_ones_are_refused(self):
        self.commit(files={"keys.py": "-----BEGIN " + "OPENSSH PRIVATE KEY-----\n", "a.md": "acmecorp\n"})
        allow = os.path.join(self.folder, "allow.txt")
        with open(allow, "w", encoding="utf-8") as f:
            f.write("# 測試用\nkeys.py  私密金鑰\n")
        code, said = self.scan("--allow", allow)
        self.assertEqual(1, code)
        self.assertIn("確認過，不算  keys.py  私密金鑰", said)
        self.assertIn("命中 1 處", said)
        with open(allow, "a", encoding="utf-8") as f:
            f.write("gone.py  私密金鑰\n")
        code, said = self.scan("--allow", allow)
        self.assertEqual(2, code)
        self.assertIn("gone.py", said)
        with open(allow, "w", encoding="utf-8") as f:
            f.write("commit abc1234  電子郵件\n")
        code, said = self.scan("--allow", allow)
        self.assertEqual(2, code)
        self.assertIn("commit 不能列", said)

    def test_the_author_is_searched(self):
        self.git("config", "user.email", "me@" + "corp.com.tw")
        self.commit(files={"a.md": "x\n"})
        self.assertIn("電子郵件", self.scan()[1])

    def test_an_empty_word_list_cannot_run(self):
        self.commit(files={"a.md": "x\n"})
        empty = os.path.join(self.folder, "empty.txt")
        open(empty, "w").close()
        self.assertEqual(2, self.tool("leak_scan.py", "--ref", "main", "--words", empty)[0])


if __name__ == "__main__":
    unittest.main()
