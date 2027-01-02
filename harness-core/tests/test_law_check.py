#!/usr/bin/env python3
"""law_check.py 的測試：每個案例在暫存的 git repo 裡做一次修改，再跑判決。

測試只用自己建立的暫存 repo，不依賴所在專案的任何內容。

執行：python3 -m unittest discover -s harness-core/tests -v
"""
import atexit
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("law_check", os.path.join(HERE, "..", "law_check.py"))
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

MANIFEST = """\
@decision-log docs/decision-log.md
@amendments law/amendments/
@allowed-with-amendment docs/**
@allowed-with-amendment **/*.md

docs/decision-log.md   ruling
law/                   gate
rules/                 gate
specs/                 spec
baseline.txt           baseline
AGENTS.md              tradition
"""

BASE_FILES = {
    "law/manifest.txt": MANIFEST,
    "docs/decision-log.md": "# 決策\n\n## D-001 — 第一條\n\n內容\n",
    "rules/Rule.java": "class Rule { boolean strict = true; }\n",
    "baseline.txt": "violation-a\nviolation-b\nviolation-c\n",
    "AGENTS.md": "不得自行修法\n",
    "src/App.java": "class App {}\n",
    "docs/guide.md": "說明\n",
    "specs/rows.yaml": "rows:\n  - [a, 1]\n",
}


def record(record_id="2026-01-01-change", decision="D-001", paths=("rules/",), reason="調整規則"):
    return ("law/amendments/%s.json" % record_id,
            json.dumps({"id": record_id, "decision": decision, "reason": reason, "paths": list(paths)},
                       ensure_ascii=False, indent=2) + "\n")


def build_record(record_id="2026-01-01-change", paths=("specs/", "rules/"), carries="規格改了既有的列，程式要一起改"):
    """宣告夾帶建構的修法紀錄（D-184）。carries 為 None 時欄位照寫 null。"""
    return ("law/amendments/%s.json" % record_id,
            json.dumps({"id": record_id, "decision": "D-001", "reason": "改既有的規格", "paths": list(paths),
                        "carries_build": carries}, ensure_ascii=False, indent=2) + "\n")


def temporary_directory():
    """Windows 上 .git 裡的唯讀檔會讓清理失敗；清理失敗不該讓測試失敗。"""
    if sys.version_info >= (3, 10):
        return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    return tempfile.TemporaryDirectory()


_PREPARED = {}          # 名稱 → (存放的目錄, {資料夾的代號: 存起來的複本}, 準備時留下的值)
_PREPARED_ROOT = []     # 這次執行放複本的暫存目錄（結束時清掉）


def prepared(name, folders, build):
    """共同的準備只做一次，之後每個測試拿一份複本。

    每個測試都從頭建 repo 要啟動十幾次 git，在 Windows 上一次約 0.1 秒，幾百個測試加起來好幾分鐘。
    第一次：執行 build()（照原本的步驟，在 folders 列的目錄裡做），把這些目錄各存一份。
    之後：把目錄清空、換成存起來的那一份，不執行 build()。
    回傳 build() 回傳的值（例如 commit 的編號）；複本和原本的內容完全相同，所以這些值也適用。
    目錄裡不可以記著自己的絕對路徑；有的話（例如遠端的位置）由呼叫的地方在還原之後改掉。
    """
    if name not in _PREPARED:
        values = build()
        if not _PREPARED_ROOT:
            _PREPARED_ROOT.append(temporary_directory())
            atexit.register(_PREPARED_ROOT[0].cleanup)
        kept = {}
        for label, folder in folders.items():
            kept[label] = os.path.join(_PREPARED_ROOT[0].name, name, label)
            shutil.copytree(folder, kept[label], symlinks=True)
        _PREPARED[name] = (kept, values)
        return values
    kept, values = _PREPARED[name]
    for label, folder in folders.items():
        for entry in os.listdir(folder):
            full = os.path.join(folder, entry)
            if os.path.isdir(full) and not os.path.islink(full):
                shutil.rmtree(full, onerror=_writable_then_retry)
            else:
                os.remove(full)
        shutil.copytree(kept[label], folder, symlinks=True, dirs_exist_ok=True)
    return values


def _writable_then_retry(function, path, _):
    """Windows 上 .git 裡的物件是唯讀的，要先改成可寫才刪得掉。"""
    os.chmod(path, stat.S_IWRITE)
    function(path)


class RepoCase(unittest.TestCase):
    """共用的準備工作：一個暫存的 git repo，base 在 main，修改在 change 分支。"""

    def setUp(self):
        self.tmp = temporary_directory()
        self.repo = self.tmp.name
        self.base = prepared("repo", {"repo": self.repo}, self.prepare_repo)

    def prepare_repo(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.autocrlf", "false")    # Windows 的 git 預設會轉換換行
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "test")
        self.git("config", "commit.gpgsign", "false")
        self.write(BASE_FILES)
        base = self.commit("base")
        self.git("checkout", "-q", "-b", "change")
        return base

    def new_base(self, name, files, message):
        """在 main 上再加一個提交當 base，回到 change。這也是共同的準備：同一個 name 只做一次。"""
        def build():
            self.git("checkout", "-q", "main")
            self.write(files)
            base = self.commit(message)
            self.git("checkout", "-q", "-B", "change")
            return base
        self.base = prepared(name, {"repo": self.repo}, build)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout

    def write(self, files):
        for path, content in files.items():
            full = os.path.join(self.repo, path)
            if content is None:
                os.remove(full)
                continue
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def judge(self, files, message="change"):
        """套用修改後跑判決，回傳 (是否通過, 報告全文)。"""
        self.write(files)
        head = self.commit(message)
        passed, report = check.evaluate(self.repo, self.base, head)
        return passed, "\n".join(report)


class PreparedTest(unittest.TestCase):
    """共同的準備只做一次：之後拿到的是複本，內容和第一次相同，改了也不會影響下一個測試。"""

    def folder(self):
        tmp = temporary_directory()
        self.addCleanup(tmp.cleanup)
        return tmp.name

    def prepare(self, name, folder, calls):
        def build():
            calls.append(folder)
            os.makedirs(os.path.join(folder, "deep"))
            for rel, text in (("a.txt", "one\n"), ("deep/b.txt", "two\n")):
                with open(os.path.join(folder, rel), "w", encoding="utf-8") as f:
                    f.write(text)
            os.chmod(os.path.join(folder, "a.txt"), stat.S_IREAD)       # 像 .git 裡唯讀的物件
            return {"value": 42}
        return prepared(name, {"work": folder}, build)

    def test_build_runs_once_and_later_callers_get_a_copy(self):
        name, calls = "prepared-test-%s" % self.id(), []
        first, second = self.folder(), self.folder()
        self.assertEqual({"value": 42}, self.prepare(name, first, calls))
        with open(os.path.join(second, "stale.txt"), "w", encoding="utf-8") as f:
            f.write("留在目錄裡的舊東西\n")
        self.assertEqual({"value": 42}, self.prepare(name, second, calls))
        self.assertEqual([first], calls)
        self.assertEqual(["a.txt", "deep"], sorted(os.listdir(second)))
        with open(os.path.join(second, "deep", "b.txt"), encoding="utf-8") as f:
            self.assertEqual("two\n", f.read())

    def test_changing_a_copy_does_not_change_the_next_copy(self):
        name, calls = "prepared-test-%s" % self.id(), []
        first, second, third = self.folder(), self.folder(), self.folder()
        self.prepare(name, first, calls)
        with open(os.path.join(first, "deep", "b.txt"), "w", encoding="utf-8") as f:
            f.write("第一個測試改的\n")
        self.prepare(name, second, calls)
        os.remove(os.path.join(second, "deep", "b.txt"))
        self.prepare(name, third, calls)
        with open(os.path.join(third, "deep", "b.txt"), encoding="utf-8") as f:
            self.assertEqual("two\n", f.read())

    def test_each_repo_test_starts_from_the_same_commit_in_its_own_folder(self):
        one, two = RepoCase("git"), RepoCase("git")
        for case in (one, two):
            case.setUp()
            self.addCleanup(case.tearDown)
        self.assertNotEqual(one.repo, two.repo)
        self.assertEqual(one.base, two.base)
        self.assertEqual(one.base, one.git("rev-parse", "main").strip())
        one.write({"src/App.java": "class App { int changed; }\n"})
        one.commit("only in the first")
        self.assertEqual("", two.git("status", "--porcelain"))
        self.assertEqual(two.base, two.git("rev-parse", "HEAD").strip())


class LawCheckTest(RepoCase):
    """清冊沒有要求核准簽章時的行為（結構檢查）。"""

    # --- 建構 PR ---

    def test_program_change_only_passes_as_build_pr(self):
        passed, report = self.judge({"src/App.java": "class App { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertIn("建構 PR", report)

    def test_baseline_that_only_shrinks_needs_no_amendment(self):
        passed, report = self.judge({"baseline.txt": "violation-a\nviolation-c\n",
                                     "src/App.java": "class App { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertIn("免修法的基線修改", report)

    # --- 需要修法紀錄 ---

    def test_gate_change_without_record_fails(self):
        passed, report = self.judge({"rules/Rule.java": "class Rule { boolean strict = false; }\n"})
        self.assertFalse(passed, report)
        self.assertIn("有且只有一筆新增的修法紀錄", report)

    def test_baseline_with_added_line_fails_without_record(self):
        passed, report = self.judge({"baseline.txt": "violation-a\nviolation-b\nviolation-c\nviolation-new\n"})
        self.assertFalse(passed, report)
        self.assertIn("新增或改寫了行", report)

    def test_baseline_with_rewritten_line_fails_without_record(self):
        passed, report = self.judge({"baseline.txt": "violation-a\nviolation-B-renamed\nviolation-c\n"})
        self.assertFalse(passed, report)

    def test_deleting_a_baseline_file_fails_without_record(self):
        passed, report = self.judge({"baseline.txt": None})
        self.assertFalse(passed, report)
        self.assertIn("刪除整個檔案", report)

    def test_instruction_file_change_fails_without_record(self):
        passed, report = self.judge({"AGENTS.md": "可以自行修法\n"})
        self.assertFalse(passed, report)

    def test_new_file_under_a_law_directory_fails_without_record(self):
        passed, report = self.judge({"rules/NewRule.java": "class NewRule {}\n"})
        self.assertFalse(passed, report)

    # --- 合格的修法 PR ---

    def test_gate_change_with_record_passes(self):
        path, content = record()
        passed, report = self.judge({"rules/Rule.java": "class Rule { boolean strict = false; }\n", path: content})
        self.assertTrue(passed, report)
        self.assertIn("修法 PR", report)
        self.assertIn("核准簽章", report)  # 報告必須列出沒有評估的項目

    def test_amendment_may_add_its_own_decision_and_docs(self):
        path, content = record(decision="D-002", paths=("rules/", "docs/decision-log.md"))
        log = BASE_FILES["docs/decision-log.md"] + "\n## D-002 — 第二條\n\n內容\n"
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", "docs/decision-log.md": log,
                                     "docs/guide.md": "更新說明\n", path: content})
        self.assertTrue(passed, report)

    def test_decision_none_is_accepted(self):
        path, content = record(decision="none")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: content})
        self.assertTrue(passed, report)

    def test_rewriting_an_existing_ruling_is_flagged(self):
        path, content = record(paths=("docs/decision-log.md",))
        log = BASE_FILES["docs/decision-log.md"].replace("內容", "改寫後的內容")
        passed, report = self.judge({"docs/decision-log.md": log, path: content})
        self.assertTrue(passed, report)
        self.assertIn("刪除或改寫了既有內容", report)

    # --- 不合格的修法紀錄 ---

    def test_record_not_covering_the_changed_path_fails(self):
        path, content = record(paths=("docs/decision-log.md",))
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: content})
        self.assertFalse(passed, report)
        self.assertIn("超出範圍", report)

    def test_record_pointing_to_unknown_decision_fails(self):
        path, content = record(decision="D-999")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: content})
        self.assertFalse(passed, report)

    def test_record_with_malformed_decision_fails(self):
        path, content = record(decision="因為我想")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: content})
        self.assertFalse(passed, report)

    def test_record_without_reason_fails(self):
        path, content = record(reason="  ")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: content})
        self.assertFalse(passed, report)

    def test_record_id_must_match_file_name(self):
        path, _ = record(record_id="2026-01-01-change")
        _, other = record(record_id="something-else")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", path: other})
        self.assertFalse(passed, report)

    def test_record_that_is_not_json_fails(self):
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n",
                                     "law/amendments/2026-01-01-change.json": "id: not json\n"})
        self.assertFalse(passed, report)

    def test_record_that_is_json_but_not_an_object_fails(self):
        # null、陣列、字串、數字都是合法的 JSON，但都不是一筆紀錄
        for index, content in enumerate(["null", "[]", '"text"', "42", "true"]):
            with self.subTest(content=content):
                self.git("checkout", "-q", "-B", "change-%d" % index, self.base)
                passed, report = self.judge({"rules/Rule.java": "class Rule { int v = %d; }\n" % index,
                                             "law/amendments/2026-01-01-change.json": content + "\n"})
                self.assertFalse(passed, report)
                self.assertIn("[未通過] 修法紀錄是 JSON 物件", report)

    def test_two_records_in_one_change_fail(self):
        first = record(record_id="2026-01-01-a")
        second = record(record_id="2026-01-01-b")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", first[0]: first[1], second[0]: second[1]})
        self.assertFalse(passed, report)

    def test_modifying_an_existing_record_fails(self):
        path, content = record(record_id="2025-12-31-old")
        self.git("checkout", "-q", "main")
        self.write({path: content})
        self.base = self.commit("base with an old record")
        self.git("checkout", "-q", "-B", "change")
        # 這次修改本身附了合格的新紀錄，唯一的問題是順手改了舊紀錄
        new_path, new_content = record(record_id="2026-01-01-new")
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", new_path: new_content,
                                     path: content.replace("調整規則", "事後改寫理由")})
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 既有的修法紀錄與核准檔沒有被修改或刪除", report)

    # --- P4：修法與建構不混在一起 ---

    def test_amendment_mixed_with_program_change_fails(self):
        path, content = record()
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", "src/App.java": "class App { int x; }\n",
                                     path: content})
        self.assertFalse(passed, report)
        self.assertIn("src/App.java", report)

    # --- D-184：修改既有的規格時，修法 PR 可以夾帶建構 ---

    TITLE = "law+build: D-001 改既有的規格並夾帶建構"

    def test_declared_build_with_a_modified_spec_passes_and_lists_the_program(self):
        path, content = build_record()
        passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                     "rules/Rule.java": "class Rule {}\n",
                                     "src/App.java": "class App { int x; }\n", path: content}, self.TITLE)
        self.assertTrue(passed, report)
        self.assertIn("夾帶的建構（D-184，算進內容雜湊）：\n  - src/App.java", report)
        self.assertNotIn("P4", report)

    def test_declared_build_without_modifying_an_existing_spec_fails(self):
        # 只新增規格（新的範圍）不算：新的範圍照修法、建構、修法三張 PR
        path, content = build_record()
        passed, report = self.judge({"specs/new.yaml": "rows: []\n", "src/App.java": "class App { int x; }\n",
                                     path: content}, self.TITLE)
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 夾帶建構時修改了既有的規格（D-184）", report)

    def test_declared_build_with_only_a_gate_change_fails(self):
        path, content = build_record(paths=("rules/",))
        passed, report = self.judge({"rules/Rule.java": "class Rule {}\n", "src/App.java": "class App { int x; }\n",
                                     path: content}, self.TITLE)
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 夾帶建構時修改了既有的規格（D-184）", report)

    def test_deleting_a_spec_file_does_not_count_as_modifying_it(self):
        path, content = build_record()
        passed, report = self.judge({"specs/rows.yaml": None, "src/App.java": "class App { int x; }\n",
                                     path: content}, self.TITLE)
        self.assertFalse(passed, report)

    def test_declared_build_needs_a_reason(self):
        for carries in (None, "", "  ", True, ["src/"]):
            with self.subTest(carries=carries):
                self.git("reset", "-q", "--hard", self.base)
                path, content = build_record(carries=carries)
                passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                             "src/App.java": "class App { int x; }\n", path: content}, self.TITLE)
                self.assertFalse(passed, report)
                self.assertIn("[未通過] 夾帶建構的理由（carries_build）", report)

    def test_declared_build_still_checks_the_record_paths(self):
        path, content = build_record(paths=("specs/",))
        passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                     "rules/Rule.java": "class Rule {}\n",
                                     "src/App.java": "class App { int x; }\n", path: content}, self.TITLE)
        self.assertFalse(passed, report)
        self.assertIn("超出範圍：rules/Rule.java", report)

    def test_declared_build_needs_a_law_and_build_title(self):
        for title in ("law: D-001 改既有的規格", "build: D-001 改程式", "law+build: 沒有寫裁決",
                      "law+build: D-0012 位數不同", "改既有的規格 law+build: D-001"):
            with self.subTest(title=title):
                self.git("reset", "-q", "--hard", self.base)
                path, content = build_record()
                passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                             "src/App.java": "class App { int x; }\n", path: content}, title)
                self.assertFalse(passed, report)
                self.assertIn("[未通過] 夾帶建構的提交標題以「law+build:」開頭並寫出裁決（D-184）", report)

    def test_declared_build_title_may_be_on_any_commit_of_the_range(self):
        self.write({"specs/rows.yaml": "rows:\n  - [a, 2]\n"})
        self.commit(self.TITLE)
        path, content = build_record()
        passed, report = self.judge({"src/App.java": "class App { int x; }\n", path: content}, "build: 補程式")
        self.assertTrue(passed, report)

    def test_declared_build_cannot_use_decision_none(self):
        path, content = build_record()
        content = content.replace('"decision": "D-001"', '"decision": "none"')
        passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                     "src/App.java": "class App { int x; }\n", path: content},
                                    "law+build: none 改規格")
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 夾帶建構的提交標題", report)

    def test_modified_spec_without_declaration_still_fails_p4(self):
        path, content = record(paths=("specs/",))
        passed, report = self.judge({"specs/rows.yaml": "rows:\n  - [a, 2]\n",
                                     "src/App.java": "class App { int x; }\n", path: content}, self.TITLE)
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 修法 PR 沒有夾帶律法與文件以外的修改（P4）", report)

    # --- 判決用的是 base 的清冊 ---

    def test_change_cannot_remove_a_path_from_the_manifest_to_escape(self):
        weakened = MANIFEST.replace("rules/                 gate\n", "")
        path, content = record(paths=("law/",))  # 只宣告改清冊，沒有宣告改規則
        passed, report = self.judge({"law/manifest.txt": weakened,
                                     "rules/Rule.java": "class Rule { boolean strict = false; }\n",
                                     path: content})
        self.assertFalse(passed, report)
        # 依 base 的清冊，rules/ 仍是律法；若誤用 PR 帶來的清冊，它會被當成一般程式
        self.assertIn("[gate] rules/Rule.java", report)

    def test_missing_manifest_on_base_is_not_a_pass(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": None})
        self.base = self.commit("base without manifest")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, self.base)

    def test_command_line_exit_codes(self):
        self.write({"rules/Rule.java": "class Rule {}\n"})
        head = self.commit("change")
        script = os.path.join(HERE, "..", "law_check.py")
        run = lambda *a: subprocess.run([sys.executable, script, "--repo", self.repo, *a], capture_output=True).returncode
        self.assertEqual(1, run("--base", self.base, "--head", head))
        self.assertEqual(0, run("--base", self.base, "--head", self.base))
        self.assertEqual(2, run("--base", "no-such-commit", "--head", head))

    def test_manifest_location_can_be_set_on_the_command_line(self):
        # 專案可以把清冊放在別的位置；判決程式不寫死專案的路徑
        self.git("checkout", "-q", "main")
        self.git("mv", "law/manifest.txt", "governance.txt")
        self.base = self.commit("base with the manifest elsewhere")
        self.git("checkout", "-q", "-B", "change")
        self.write({"rules/Rule.java": "class Rule { boolean strict = false; }\n"})
        head = self.commit("change")
        script = os.path.join(HERE, "..", "law_check.py")
        run = lambda *a: subprocess.run([sys.executable, script, "--repo", self.repo, "--base", self.base,
                                         "--head", head, *a], capture_output=True).returncode
        self.assertEqual(2, run())                                   # 預設位置找不到清冊：無法評估
        self.assertEqual(1, run("--manifest", "governance.txt"))     # 指定位置後照常判決

    def test_help_and_usage_errors_print_on_a_non_utf8_console(self):
        # Windows 的主控台常見 cp1252 之類的編碼；--help 與參數錯誤都在 argparse 裡印出中文
        env = dict(os.environ, PYTHONIOENCODING="cp1252")
        for name in ("law_check.py", "law_approve.py"):
            script = os.path.join(HERE, "..", name)
            for args, expected in ((["--help"], 0), ([], 2)):
                with self.subTest(script=name, args=args):
                    result = subprocess.run([sys.executable, script, *args], capture_output=True, env=env)
                    self.assertEqual(expected, result.returncode, result.stderr.decode("utf-8", "replace"))
                    self.assertNotIn(b"UnicodeEncodeError", result.stderr)

    # --- 路徑樣式 ---

    def test_glob_matching(self):
        match = lambda pattern, path: bool(check.glob_to_regex(pattern).match(path))
        self.assertTrue(match("rules/", "rules/a/b/C.java"))
        self.assertFalse(match("rules/", "other/rules/C.java"))
        self.assertTrue(match("**/CLAUDE.md", "a/b/CLAUDE.md"))
        self.assertTrue(match("**/CLAUDE.md", "CLAUDE.md"))
        self.assertTrue(match("*.md", "README.md"))
        self.assertFalse(match("*.md", "docs/README.md"))
        self.assertFalse(match("AGENTS.md", "AGENTS.mdx"))


class ApprovalTest(RepoCase):
    """清冊要求核准簽章時的行為。測試用臨時產生的 SSH 金鑰；驗章的路徑和實體金鑰相同。"""

    SIGNED_MANIFEST = MANIFEST + """
@approval-schemes ssh
@approvers-ssh law/allowed_signers
law/allowed_signers    gate
"""

    def setUp(self):
        super().setUp()
        self.keys = temporary_directory()
        self.owner_key = os.path.join(self.keys.name, "owner")
        self.intruder_key = os.path.join(self.keys.name, "intruder")
        self.base = prepared("approval", {"repo": self.repo, "keys": self.keys.name}, self.prepare_approval)

    def prepare_approval(self):
        self.new_key("owner")
        self.new_key("intruder")
        # base：清冊要求簽章，核准者只有 owner
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": self.SIGNED_MANIFEST,
                    "law/allowed_signers": self.allowed_line("owner", self.owner_key)})
        base = self.commit("base that requires signed approval")
        self.git("checkout", "-q", "-B", "change")
        return base

    def tearDown(self):
        self.keys.cleanup()
        super().tearDown()

    def new_key(self, name):
        path = os.path.join(self.keys.name, name)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", path], check=True)
        return path

    def allowed_line(self, principal, key):
        with open(key + ".pub", encoding="utf-8") as f:
            kind, material = f.read().split()[:2]
        return '%s namespaces="law-amendment" %s %s\n' % (principal, kind, material)

    def run_approve(self, script, signer="owner", key=None):
        head = self.git("rev-parse", "HEAD").strip()
        return subprocess.run([sys.executable, script, "--repo", self.repo, "--base", self.base, "--head", head,
                               "--signer", signer, "--key", key or self.owner_key,
                               "--allow-unprotected-key"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")

    def approve(self, signer="owner", key=None):
        """用核准工具（放在被檢查的 repo 之外）對目前的 HEAD 簽章，並把核准檔 commit 進去。"""
        result = self.run_approve(os.path.join(HERE, "..", "law_approve.py"), signer, key)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        out_dir = os.path.join(self.repo, ".git", "law-approvals")
        for name in os.listdir(out_dir):
            os.replace(os.path.join(out_dir, name), os.path.join(self.repo, "law/amendments", name))
        return self.commit("approve")

    def amend(self, files=None):
        path, content = record()
        self.write(dict({"rules/Rule.java": "class Rule { boolean strict = false; }\n", path: content}, **(files or {})))
        return self.commit("amend")

    def verdict(self):
        head = self.git("rev-parse", "HEAD").strip()
        passed, report = check.evaluate(self.repo, self.base, head)
        return passed, "\n".join(report)

    def test_amendment_without_approval_fails_and_shows_the_digest(self):
        self.amend()
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 有 1 個有效的核准簽章", report)
        self.assertIn("內容雜湊：sha256:", report)

    def test_amendment_approved_by_a_listed_signer_passes(self):
        self.amend()
        self.approve()
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertIn("核准者：owner（ssh）", report)
        self.assertIn("結果：通過", report)
        self.assertNotIn("沒有評估的項目", report)

    def test_approval_tool_prints_concrete_steps_one_command_per_line(self):
        self.amend()
        self.git("update-ref", "refs/remotes/origin/fix-rule", "HEAD")
        result = subprocess.run(
            [sys.executable, os.path.join(HERE, "..", "law_approve.py"), "--repo", self.repo, "--base", self.base,
             "--head", "origin/fix-rule", "--signer", "owner", "--key", self.owner_key, "--allow-unprotected-key"],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        steps = [line.strip() for line in result.stdout.splitlines() if line.startswith("  git") or line.startswith("  cp")]
        self.assertEqual("git switch fix-rule", steps[0])
        self.assertEqual("git pull", steps[1])
        self.assertTrue(steps[2].startswith("cp ") and "2026-01-01-change.owner.approval.json" in steps[2], steps)
        head = self.git("rev-parse", "HEAD").strip()
        self.assertIn('git commit -m "approve: 2026-01-01-change @ %s"' % head[:12], steps)
        self.assertEqual("git switch main", steps[-1])
        self.assertNotIn("&&", result.stdout)

    def test_changing_a_law_file_after_approval_invalidates_it(self):
        self.amend()
        self.approve()
        self.write({"rules/Rule.java": "class Rule { boolean strict = false; int sneaked = 1; }\n"})
        self.commit("change after approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)

    def test_changing_the_record_after_approval_invalidates_it(self):
        self.amend()
        self.approve()
        path, content = record(reason="事後改寫的理由")
        self.write({path: content})
        self.commit("rewrite the reason after approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)

    def test_adding_another_law_file_after_approval_invalidates_it(self):
        self.amend()
        self.approve()
        self.write({"rules/Extra.java": "class Extra {}\n"})
        self.commit("add a law file after approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)

    # --- D-184：夾帶的建構算進內容雜湊 ---

    def amend_with_build(self):
        path, content = build_record()
        self.write({"specs/rows.yaml": "rows:\n  - [a, 2]\n", "src/App.java": "class App { int x; }\n",
                    path: content})
        return self.commit("law+build: D-001 改既有的規格並夾帶建構")

    def test_amendment_with_declared_build_approved_passes(self):
        self.amend_with_build()
        self.approve()
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_changing_carried_program_after_approval_invalidates_it(self):
        self.amend_with_build()
        self.approve()
        self.write({"src/App.java": "class App { int x; int sneaked; }\n"})
        self.commit("change the program after approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)

    def test_adding_a_program_file_after_approval_invalidates_it(self):
        self.amend_with_build()
        self.approve()
        self.write({"src/Extra.java": "class Extra {}\n"})
        self.commit("add a program file after approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)

    def test_docs_alongside_a_declared_build_are_not_signed(self):
        self.amend_with_build()
        self.approve()
        self.write({"docs/guide.md": "事後補的說明\n"})
        self.commit("docs after approval")
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_digest_without_declaration_is_unchanged(self):
        # 沒有宣告夾帶建構的修法，雜湊的算法與以前相同：已經簽過的修法不必重簽
        self.amend()
        head = self.git("rev-parse", "HEAD").strip()
        manifest = check.Manifest(self.SIGNED_MANIFEST)
        records, signed = check.amendment_content(self.repo, manifest, self.base, head)
        self.assertEqual(["rules/Rule.java"], signed)
        self.assertEqual(check.amendment_digest(self.repo, head, records[0], ["rules/Rule.java"]),
                         check.amendment_digest(self.repo, head, records[0], signed))

    def test_approval_tool_signs_the_carried_program(self):
        self.amend_with_build()
        head = self.git("rev-parse", "HEAD").strip()
        manifest = check.Manifest(self.SIGNED_MANIFEST)
        records, signed = check.amendment_content(self.repo, manifest, self.base, head)
        self.assertEqual(["specs/rows.yaml", "src/App.java"], signed)

    def test_signature_by_an_unlisted_key_fails(self):
        self.amend()
        self.approve(signer="owner", key=self.intruder_key)   # 冒用名稱，但用的是別的金鑰
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽章無效", report)

    def test_change_cannot_add_its_own_key_to_the_approvers(self):
        # 修改本身把入侵者加進核准者清單，再用入侵者的金鑰簽。清單要讀 base 的版本。
        self.amend({"law/allowed_signers": self.allowed_line("owner", self.owner_key)
                                           + self.allowed_line("intruder", self.intruder_key)})
        path, content = record(paths=("rules/", "law/"))
        self.write({path: content})
        self.commit("cover the approvers file in the record")
        self.approve(signer="intruder", key=self.intruder_key)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽章無效", report)

    def test_tampered_signature_fails(self):
        self.amend()
        self.approve()
        path = os.path.join(self.repo, "law/amendments/2026-01-01-change.owner.approval.json")
        with open(path, encoding="utf-8") as f:
            approval = json.load(f)
        lines = approval["signature"].splitlines()
        lines[2] = lines[2][:10] + ("A" if lines[2][10] != "A" else "B") + lines[2][11:]
        approval["signature"] = "\n".join(lines) + "\n"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(approval, f)
        self.commit("tamper with the signature")
        passed, report = self.verdict()
        self.assertFalse(passed, report)

    def test_approval_copied_from_another_amendment_fails(self):
        self.amend()
        self.approve()
        approval = self.git("show", "HEAD:law/amendments/2026-01-01-change.owner.approval.json")
        # 另起一個修改，沿用同一個紀錄檔名，但改的是別的律法檔案
        self.git("checkout", "-q", "-B", "other", self.base)
        path, content = record()
        self.write({"rules/Other.java": "class Other {}\n", path: content,
                    "law/amendments/2026-01-01-change.owner.approval.json": approval})
        self.commit("reuse an approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)

    # --- reviewed_commit：核准者檢查的是哪個 commit ---

    APPROVAL = "law/amendments/2026-01-01-change.owner.approval.json"

    def edit_approval(self, **fields):
        path = os.path.join(self.repo, self.APPROVAL)
        with open(path, encoding="utf-8") as f:
            approval = json.load(f)
        for key, value in fields.items():
            if value is None:
                approval.pop(key, None)
            else:
                approval[key] = value
        self.write({self.APPROVAL: json.dumps(approval, ensure_ascii=False, indent=2) + "\n"})
        return self.commit("edit approval")

    def test_approval_records_the_commit_that_was_reviewed(self):
        reviewed = self.amend()
        self.approve()
        with open(os.path.join(self.repo, self.APPROVAL), encoding="utf-8") as f:
            self.assertEqual(reviewed, json.load(f)["reviewed_commit"])

    def test_approval_without_reviewed_commit_fails(self):
        self.amend()
        self.approve()
        self.edit_approval(reviewed_commit=None)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("沒有 reviewed_commit", report)

    def test_malformed_or_unknown_reviewed_commit_fails(self):
        self.amend()
        self.approve()
        for value, message in (("abc123", "必須是完整的 commit id"), (["x"], "必須是完整的 commit id"),
                               ("0" * 40, "不存在")):
            with self.subTest(value=value):
                self.edit_approval(reviewed_commit=value)
                passed, report = self.verdict()
                self.assertFalse(passed, report)
                self.assertIn(message, report)

    def test_reviewed_commit_outside_the_change_history_fails(self):
        # 另一條分支上有內容完全相同的 commit：內容對得上，但它不是這次修改的一部分
        self.amend()
        self.approve()
        self.git("checkout", "-q", "-b", "side", self.base)
        path, content = record()
        self.write({"rules/Rule.java": "class Rule { boolean strict = false; }\n", path: content})
        side = self.commit("same amendment on another branch")
        self.git("checkout", "-q", "change")
        self.edit_approval(reviewed_commit=side)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("不在這次修改的歷史裡", report)

    def test_reviewed_commit_with_other_content_fails(self):
        # 改成歷史裡、但內容不同的 commit（base 還沒有這次的修法）
        self.amend()
        self.approve()
        self.edit_approval(reviewed_commit=self.base)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("的內容不是簽章簽的那一份", report)

    def test_earlier_commit_that_also_changed_a_reverted_law_file_fails(self):
        # 較早的 commit 多改了另一個律法檔（後來還原）。它和簽的內容不同，不能冒充被核准的 commit
        path, content = record()
        self.write({"rules/Rule.java": "class Rule { boolean strict = false; }\n",
                    "rules/Other.java": "class Other { int x = 2; }\n", path: content})
        earlier = self.commit("amend two law files")
        self.write({"rules/Other.java": None})
        self.commit("revert the second law file")
        self.approve()
        self.edit_approval(reviewed_commit=earlier)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("的內容不是簽章簽的那一份", report)

    def test_tag_id_is_not_accepted_as_reviewed_commit(self):
        reviewed = self.amend()
        self.approve()
        self.git("tag", "-a", "-m", "points at the reviewed commit", "reviewed-tag", reviewed)
        tag_id = self.git("rev-parse", "reviewed-tag").strip()
        self.assertNotEqual(reviewed, tag_id)
        self.edit_approval(reviewed_commit=tag_id)
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("不是 commit（是 tag）", report)

    def test_merge_commit_keeps_the_approval_valid_after_merging(self):
        # 合併後的檢查：base 到 merge commit。被核准的 commit 在 merge commit 的歷史裡
        self.amend()
        self.approve()
        self.git("checkout", "-q", "-b", "target", self.base)
        self.git("merge", "-q", "--no-ff", "-m", "merge the amendment", "change")
        merged = self.git("rev-parse", "HEAD").strip()
        passed, report = check.evaluate(self.repo, self.base, merged)
        self.assertTrue(passed, "\n".join(report))

    # 合併之後、別的修改先合併
    LONG_RULE = "class Rule {\n" + "".join("  int field%d;\n" % n for n in range(1, 21)) + "}\n"

    def two_amendments(self, mine="  int field20 = 2;\n", theirs="  int field1 = 1;\n"):
        """base 有一個 20 行的律法檔。change 改最後一行並簽章；目標分支先合併了改第一行的修改。回傳目標分支的 commit。"""
        self.git("checkout", "-q", "main")
        self.write({"rules/Rule.java": self.LONG_RULE})
        self.base = self.commit("base with a long rule")
        self.git("checkout", "-q", "-B", "change")
        self.amend({"rules/Rule.java": self.LONG_RULE.replace("  int field20;\n", mine)})
        self.approve()
        self.git("checkout", "-q", "-b", "target", self.base)
        self.write({"rules/Rule.java": self.LONG_RULE.replace("  int field1;\n", theirs)})
        return self.commit("another amendment merged first")

    def test_another_change_merged_first_keeps_the_approval_valid_after_merging(self):
        target = self.two_amendments()
        self.git("merge", "-q", "--no-ff", "-m", "merge the amendment", "change")
        merged = self.git("rev-parse", "HEAD").strip()
        passed, report = check.evaluate(self.repo, target, merged)
        text = "\n".join(report)
        self.assertTrue(passed, text)
        self.assertIn("合併之後有 1 個檔案和簽章時不同，原因是目標分支先合併了別的修改", text)
        self.assertIn("  - rules/Rule.java", text)
        self.assertIn("簽章時的內容雜湊：sha256:", text)

    def test_the_amendment_branch_itself_still_needs_the_exact_digest(self):
        # 合併之前（PR 上）的檢查不變：修法分支自己把目標分支合併進來，簽章就失效
        target = self.two_amendments()
        self.git("checkout", "-q", "change")
        self.git("merge", "-q", "--no-ff", "-m", "merge target into the amendment", "target")
        passed, report = check.evaluate(self.repo, target, self.git("rev-parse", "HEAD").strip())
        self.assertFalse(passed, "\n".join(report))
        self.assertIn("簽的是另一份內容", "\n".join(report))

    def test_a_merge_that_changes_law_by_hand_fails(self):
        target = self.two_amendments()
        self.git("merge", "-q", "--no-ff", "--no-commit", "change")
        with open(os.path.join(self.repo, "rules/Rule.java"), encoding="utf-8") as f:
            content = f.read()
        self.write({"rules/Rule.java": content.replace("  int field10;\n", "  int field10 = 10;\n")})
        merged = self.commit("merge the amendment and sneak in a change")
        passed, report = check.evaluate(self.repo, target, merged)
        text = "\n".join(report)
        self.assertFalse(passed, text)
        self.assertIn("合併的結果和自動合併不同", text)

    def test_a_conflict_resolved_by_hand_fails(self):
        self.two_amendments()
        with open(os.path.join(self.repo, "rules/Rule.java"), encoding="utf-8") as f:
            content = f.read()
        self.write({"rules/Rule.java": content.replace("  int field20;\n", "  int field20 = 3;\n")})
        target = self.commit("the other amendment also changed the same line")
        result = subprocess.run(["git", "-C", self.repo, "merge", "-q", "--no-ff", "--no-commit", "change"],
                                capture_output=True)
        self.assertNotEqual(0, result.returncode)
        self.write({"rules/Rule.java": self.LONG_RULE.replace("  int field1;\n", "  int field1 = 1;\n")
                    .replace("  int field20;\n", "  int field20 = 2;\n")})
        merged = self.commit("merge the amendment, conflict resolved by hand")
        passed, report = check.evaluate(self.repo, target, merged)
        text = "\n".join(report)
        self.assertFalse(passed, text)
        self.assertIn("合併的結果和自動合併不同", text)

    def test_a_law_change_pushed_after_approval_still_fails_after_merging(self):
        target = self.two_amendments()
        self.git("checkout", "-q", "change")
        self.write({"rules/Rule.java": self.LONG_RULE.replace("  int field20;\n", "  int field20 = 99;\n")})
        self.commit("change the law after approval")
        self.git("checkout", "-q", "target")
        self.git("merge", "-q", "--no-ff", "-m", "merge the amendment", "change")
        merged = self.git("rev-parse", "HEAD").strip()
        passed, report = check.evaluate(self.repo, target, merged)
        text = "\n".join(report)
        self.assertFalse(passed, text)
        self.assertNotIn("原因是目標分支先合併了別的修改", text)

    def test_squash_merge_fails_after_merging_and_says_why(self):
        # squash 產生新的 commit：內容相同，但被核准的 commit 不在目標分支的歷史裡
        self.amend()
        self.approve()
        self.git("checkout", "-q", "-b", "target", self.base)
        self.git("merge", "-q", "--squash", "change")
        self.git("commit", "-q", "-m", "squashed amendment")
        squashed = self.git("rev-parse", "HEAD").strip()
        passed, report = check.evaluate(self.repo, self.base, squashed)
        self.assertFalse(passed, "\n".join(report))
        self.assertIn("修法 PR 必須用 merge commit 合併", "\n".join(report))

    def test_change_reverted_after_approval_keeps_it_valid(self):
        # 核准之後改了律法又改回來：最後的內容就是核准者看過、簽過的那一份
        self.amend()
        self.approve()
        self.write({"rules/Rule.java": "class Rule { boolean strict = true; }\n"})
        self.commit("change after approval")
        self.write({"rules/Rule.java": "class Rule { boolean strict = false; }\n"})
        self.commit("revert it")
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_signature_made_for_another_purpose_fails(self):
        # 同一把金鑰、同一段內容，但簽章的用途標記不是 law-amendment
        self.amend()
        head = self.git("rev-parse", "HEAD").strip()
        digest = check.amendment_digest(self.repo, head, "law/amendments/2026-01-01-change.json", ["rules/Rule.java"])
        message = os.path.join(self.keys.name, "message")
        with open(message, "wb") as f:
            f.write(check.signed_message(digest))
        subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", self.owner_key, "-n", "git", message],
                       check=True, capture_output=True)
        with open(message + ".sig", encoding="utf-8") as f:
            signature = f.read()
        self.write({"law/amendments/2026-01-01-change.owner.approval.json": json.dumps(
            {"amendment": "2026-01-01-change", "scheme": "ssh", "signer": "owner", "digest": digest,
             "signature": signature})})
        self.commit("approval with the wrong namespace")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽章無效", report)

    def test_scheme_not_accepted_by_the_manifest_fails(self):
        self.amend()
        self.approve()
        path = os.path.join(self.repo, "law/amendments/2026-01-01-change.owner.approval.json")
        with open(path, encoding="utf-8") as f:
            approval = json.load(f)
        approval["scheme"] = "x509"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(approval, f)
        self.commit("claim another scheme")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("清冊不接受", report)

    def test_approval_for_an_older_amendment_is_a_stray(self):
        self.amend()
        self.approve()
        self.write({"law/amendments/2020-01-01-old.approval.json": "{}"})
        self.commit("stray approval")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 核准檔都對應到這次新增的修法紀錄", report)

    def test_build_change_needs_no_approval(self):
        self.write({"src/App.java": "class App { int x; }\n"})
        self.commit("build change")
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertIn("建構 PR", report)

    def test_shrinking_a_baseline_after_approval_keeps_it_valid(self):
        self.amend()
        self.approve()
        self.write({"baseline.txt": "violation-a\nviolation-c\n"})
        self.commit("shrink a baseline")
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_manifest_naming_an_unsupported_scheme_is_not_a_pass(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": self.SIGNED_MANIFEST.replace("@approval-schemes ssh", "@approval-schemes pgp")})
        self.base = self.commit("base with an unsupported scheme")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, self.base)

    def install_tool_in_repo(self, tamper=False):
        """把核准工具放進被檢查的 repo（模擬專案安裝了 harness-core），回傳它在 repo 裡的路徑。"""
        files = {}
        for name in ("law_approve.py", "law_check.py"):
            with open(os.path.join(HERE, "..", name), encoding="utf-8") as f:
                files["harness-core/" + name] = f.read() + ("\n# tampered\n" if tamper else "")
        self.write(files)
        return os.path.join(self.repo, "harness-core", "law_approve.py")

    def test_tool_refuses_to_run_from_the_branch_under_review(self):
        # 修法的分支帶著一份被改過的核准工具；核准者若簽出這個分支再執行，工具要拒絕
        script = self.install_tool_in_repo(tamper=True)
        self.amend()
        result = self.run_approve(script)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("可能來自待核准的修改", result.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".git", "law-approvals")))

    def test_tool_runs_from_the_base_checkout_and_reads_the_branch_through_git(self):
        # 正確的做法：工具在 base 上，工作目錄停在 base，用 --head 指定修法的分支
        self.git("checkout", "-q", "main")
        script = self.install_tool_in_repo()
        self.base = self.commit("base with the tool installed")
        self.git("checkout", "-q", "-B", "change")
        self.amend()
        head = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "main")
        result = subprocess.run([sys.executable, script, "--repo", self.repo, "--base", self.base, "--head", head,
                                 "--signer", "owner", "--key", self.owner_key, "--allow-unprotected-key"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("核准的 commit：" + head, result.stdout)
        self.git("checkout", "-q", "change")
        out_dir = os.path.join(self.repo, ".git", "law-approvals")
        for name in os.listdir(out_dir):
            os.replace(os.path.join(out_dir, name), os.path.join(self.repo, "law/amendments", name))
        self.commit("approve")
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_untracked_files_next_to_the_tool_do_not_block_it(self):
        # 例如 Python 的快取目錄。它們不被 git 追蹤，也不會被工具載入
        self.git("checkout", "-q", "main")
        script = self.install_tool_in_repo()
        self.base = self.commit("base with the tool installed")
        self.git("checkout", "-q", "-B", "change")
        self.amend()
        head = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "main")
        self.write({"harness-core/__pycache__/law_check.cpython-312.pyc": "cache"})
        result = subprocess.run([sys.executable, script, "--repo", self.repo, "--base", self.base, "--head", head,
                                 "--signer", "owner", "--key", self.owner_key, "--allow-unprotected-key"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_tool_refuses_when_its_own_files_have_uncommitted_changes(self):
        self.git("checkout", "-q", "main")
        script = self.install_tool_in_repo()
        self.base = self.commit("base with the tool installed")
        self.git("checkout", "-q", "-B", "change")
        self.amend()
        head = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "main")
        with open(script, "a", encoding="utf-8") as f:
            f.write("\n# local edit\n")
        result = subprocess.run([sys.executable, script, "--repo", self.repo, "--base", self.base, "--head", head,
                                 "--signer", "owner", "--key", self.owner_key, "--allow-unprotected-key"], capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("還沒 commit 的修改", result.stderr)

    def test_two_approvals_required(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": self.SIGNED_MANIFEST + "@approvals-required 2\n",
                    "law/allowed_signers": self.allowed_line("owner", self.owner_key)
                                           + self.allowed_line("second", self.intruder_key)})
        self.base = self.commit("base that requires two approvals")
        self.git("checkout", "-q", "-B", "change")
        self.amend()
        self.approve()
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("有效 1 個", report)
        # 第二位核准者照同樣的流程簽，不能蓋掉第一位的核准檔
        self.approve(signer="second", key=self.intruder_key)
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertIn("owner（ssh）", report)
        self.assertIn("second（ssh）", report)

    def test_same_signer_approving_twice_counts_once(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": self.SIGNED_MANIFEST + "@approvals-required 2\n"})
        self.base = self.commit("base that requires two approvals")
        self.git("checkout", "-q", "-B", "change")
        self.amend()
        self.approve()
        approval = self.git("show", "HEAD:law/amendments/2026-01-01-change.owner.approval.json")
        self.write({"law/amendments/2026-01-01-change.copy.approval.json": approval})
        self.commit("duplicate the approval under another file name")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("有效 1 個", report)

    def test_making_a_law_file_executable_after_approval_invalidates_it(self):
        self.amend()
        self.approve()
        # 直接改 git 索引裡的模式：Windows 的檔案系統沒有可執行位元
        os.chmod(os.path.join(self.repo, "rules/Rule.java"), 0o755)
        self.git("update-index", "--chmod=+x", "rules/Rule.java")
        self.git("commit", "-q", "-m", "flip the executable bit")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)

    def test_replacing_a_law_file_with_a_symlink_after_approval_invalidates_it(self):
        # 連結的內容（指向的路徑字串）和原本的檔案內容相同，只有類型不同
        self.git("checkout", "-q", "main")
        self.write({"rules/pointer": "Rule.java"})
        self.base = self.commit("base with a file whose content is a path")
        self.git("checkout", "-q", "-B", "change")
        path, content = record()
        self.write({"rules/pointer": "Other.java", path: content})
        self.commit("amend")
        self.approve()
        # 直接在 git 索引裡把類型改成符號連結，沿用同一個內容物件：
        # Windows 上建立符號連結需要額外權限
        blob_id = self.git("rev-parse", "HEAD:rules/pointer").strip()
        self.git("update-index", "--cacheinfo", "120000,%s,rules/pointer" % blob_id)
        self.git("commit", "-q", "-m", "turn the file into a symlink with the same bytes")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("簽的是另一份內容", report)


COVERAGE_MANIFEST = MANIFEST + "@coverage law/coverage.txt\n"

COVERAGE = """\
@problem-side src/domain/
@problem-side src/api/

src/domain/project/        legislated     specs/project/
src/domain/case/           grandfathered  案件（未立法）
src/api/ProjectApi.java    grandfathered  專案的 HTTP 介面
"""


class CoverageTest(RepoCase):
    """問題側涵蓋清單：已立法的照常、暫准的提醒、清單以外的新範圍擋下。"""

    def setUp(self):
        super().setUp()
        self.new_base("coverage", {
            "law/manifest.txt": COVERAGE_MANIFEST,
            "law/coverage.txt": COVERAGE,
            "specs/project/rules.yaml": "rules: []\n",
            "src/domain/project/Project.java": "class Project {}\n",
            "src/domain/case/Case.java": "class Case {}\n",
            "src/api/ProjectApi.java": "class ProjectApi {}\n",
            "src/infra/Db.java": "class Db {}\n",
        }, "coverage base")

    def test_change_in_a_legislated_area_passes_without_reminder(self):
        passed, report = self.judge({"src/domain/project/Project.java": "class Project { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertNotIn("未立法範圍的修改", report)

    def test_change_in_a_grandfathered_area_passes_with_a_reminder(self):
        passed, report = self.judge({"src/domain/case/Case.java": "class Case { int x; }\n",
                                     "src/api/ProjectApi.java": "class ProjectApi { int y; }\n"})
        self.assertTrue(passed, report)
        self.assertIn("未立法範圍的修改", report)
        self.assertIn("案件（未立法）", report)
        self.assertIn("專案的 HTTP 介面", report)
        self.assertIn("src/domain/case/Case.java", report)

    def test_new_file_in_a_grandfathered_directory_passes_with_a_reminder(self):
        passed, report = self.judge({"src/domain/case/CaseNote.java": "class CaseNote {}\n"})
        self.assertTrue(passed, report)
        self.assertIn("未立法範圍的修改", report)

    def test_problem_side_file_outside_the_coverage_list_fails(self):
        passed, report = self.judge({"src/domain/sampling/Batch.java": "class Batch {}\n"})
        self.assertFalse(passed, report)
        self.assertIn("問題側的修改都在涵蓋清單內", report)
        self.assertIn("src/domain/sampling/Batch.java", report)

    def test_new_file_next_to_a_listed_single_file_fails(self):
        passed, report = self.judge({"src/api/CaseApi.java": "class CaseApi {}\n"})
        self.assertFalse(passed, report)
        self.assertIn("src/api/CaseApi.java", report)

    def test_deleting_problem_side_code_is_not_blocked(self):
        self.git("checkout", "-q", "main")
        self.write({"src/domain/legacy/Old.java": "class Old {}\n"})
        self.base = self.commit("unlisted legacy file")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"src/domain/legacy/Old.java": None})
        self.assertTrue(passed, report)

    def test_files_outside_the_problem_side_are_not_judged(self):
        passed, report = self.judge({"src/infra/Db.java": "class Db { int x; }\n",
                                     "src/infra/Cache.java": "class Cache {}\n"})
        self.assertTrue(passed, report)
        self.assertNotIn("未立法範圍的修改", report)

    def test_coverage_list_is_read_from_base(self):
        # PR 自己在清單加一行，不能讓同一個 PR 的新範圍過關（還會因為改了律法而需要修法紀錄）
        passed, report = self.judge({
            "law/coverage.txt": COVERAGE + "src/domain/sampling/  grandfathered  抽選\n",
            "src/domain/sampling/Batch.java": "class Batch {}\n"})
        self.assertFalse(passed, report)
        self.assertIn("src/domain/sampling/Batch.java", report)

    def test_legislated_entry_must_point_to_an_existing_spec(self):
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": COVERAGE + "src/domain/score/  legislated  specs/score/\n",
                    "src/domain/score/Score.java": "class Score {}\n"})
        self.base = self.commit("broken coverage")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"src/domain/score/Score.java": "class Score { int x; }\n"})
        self.assertFalse(passed, report)
        self.assertIn("specs/score/", report)

    def test_legislated_entry_may_point_to_an_existing_spec_file(self):
        # D-061：跨 aggregate 的共用層契約是 specs/ 底下的單一檔案
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": COVERAGE + "src/api/Envelope.java  legislated  specs/http-common.yaml\n",
                    "specs/http-common.yaml": "kind: http-common\n",
                    "src/api/Envelope.java": "class Envelope {}\n"})
        self.base = self.commit("file spec")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"src/api/Envelope.java": "class Envelope { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertNotIn("未立法範圍的修改", report)

    def test_legislated_entry_pointing_to_a_missing_spec_file_fails(self):
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": COVERAGE + "src/api/Envelope.java  legislated  specs/http-common.yaml\n",
                    "src/api/Envelope.java": "class Envelope {}\n"})
        self.base = self.commit("missing file spec")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"src/api/Envelope.java": "class Envelope { int x; }\n"})
        self.assertFalse(passed, report)
        self.assertIn("specs/http-common.yaml", report)

    def test_later_specific_row_overrides_an_earlier_directory_row(self):
        # D-061：dto/ 整個目錄暫准，其中已有契約的檔案以後面的單檔行改為已立法
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": COVERAGE + "src/domain/case/CaseView.java  legislated  specs/project/\n",
                    "src/domain/case/CaseView.java": "class CaseView {}\n"})
        self.base = self.commit("specific row")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"src/domain/case/CaseView.java": "class CaseView { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertNotIn("未立法範圍的修改", report)

    def test_missing_coverage_file_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": None})
        self.base = self.commit("coverage removed")
        self.git("checkout", "-q", "-B", "change")
        self.write({"src/infra/Db.java": "class Db { int x; }\n"})
        head = self.commit("change")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, head)

    def test_malformed_coverage_line_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": COVERAGE + "src/domain/x/  maybe  something\n"})
        self.base = self.commit("bad status")
        self.git("checkout", "-q", "-B", "change")
        self.write({"src/infra/Db.java": "class Db { int x; }\n"})
        head = self.commit("change")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, head)

    def test_coverage_list_without_problem_side_roots_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/coverage.txt": "src/domain/project/  legislated  specs/project/\n"})
        self.base = self.commit("no roots")
        self.git("checkout", "-q", "-B", "change")
        self.write({"src/infra/Db.java": "class Db { int x; }\n"})
        head = self.commit("change")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, head)

    def test_reminders_become_github_warnings_on_actions(self):
        self.write({"src/domain/case/Case.java": "class Case { int x; }\n"})
        head = self.commit("change")
        import io, contextlib
        out = io.StringIO()
        old = os.environ.get("GITHUB_ACTIONS")
        os.environ["GITHUB_ACTIONS"] = "true"
        try:
            with contextlib.redirect_stdout(out):
                code = check.main(["--repo", self.repo, "--base", self.base, "--head", head])
        finally:
            if old is None:
                del os.environ["GITHUB_ACTIONS"]
            else:
                os.environ["GITHUB_ACTIONS"] = old
        self.assertEqual(code, check.EXIT_PASS, out.getvalue())
        self.assertIn("::warning title=未立法範圍::", out.getvalue())
        self.assertIn("src/domain/case/Case.java", out.getvalue())


BUILD_RULING_MANIFEST = MANIFEST + "@build-ruling required\n"

BUILD_RULING_LOG = """\
# 決策

## D-001 — 第一條

### Status

`accepted`（2026-01-01）

內容

## D-002 — 被取代的

### Status
`superseded`

內容

## D-004 — 沒有寫狀態

內容
"""


class RulingNumberTest(RepoCase):
    """0.14.0：一個裁決編號只能代表一個決定。"""

    LOG = "docs/decision-log.md"
    MINE = BASE_FILES[LOG] + "\n## D-002 — 我的\n\n內容\n"

    def amend(self, log):
        return self.judge({self.LOG: log, **dict([record(decision="D-002", paths=("docs/decision-log.md",))])})

    def advance_main(self, log):
        self.git("checkout", "-q", "main")
        self.write({self.LOG: log})
        self.base = self.commit("別人的修法先合併")
        self.git("checkout", "-q", "change")

    def test_new_number_passes(self):
        passed, report = self.amend(self.MINE)
        self.assertTrue(passed, report)
        self.assertIn("[通過] 裁決編號沒有重複", report)
        self.assertIn("[通過] 新增的裁決編號還沒有人用", report)

    def test_same_number_twice_fails(self):
        passed, report = self.amend(self.MINE + "\n## D-002 — 別人的\n\n內容\n")
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 裁決編號沒有重複", report)
        self.assertIn("D-002", report)

    def test_number_taken_on_the_target_after_branching_fails(self):
        self.advance_main(BASE_FILES[self.LOG] + "\n## D-002 — 別人的\n\n內容\n")
        passed, report = self.amend(self.MINE)
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 新增的裁決編號還沒有人用", report)
        self.assertIn("— 別人的", report)

    def test_target_advancing_with_another_number_passes(self):
        self.advance_main(BASE_FILES[self.LOG] + "\n## D-003 — 別人的\n\n內容\n")
        passed, report = self.amend(self.MINE)
        self.assertTrue(passed, report)

    def test_duplicates_already_on_the_target_do_not_block(self):
        doubled = BASE_FILES[self.LOG] + "\n## D-001 — 舊的重複\n\n內容\n"
        self.git("checkout", "-q", "main")
        self.write({self.LOG: doubled})
        self.base = self.commit("早就重複")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.amend(doubled + "\n## D-002 — 我的\n\n內容\n")
        self.assertTrue(passed, report)

    def test_headings_inside_a_ruling_are_not_rulings(self):
        passed, report = self.amend(self.MINE + "\n### D-001 的補充\n\n內容\n")
        self.assertTrue(passed, report)

    def test_not_checked_when_the_log_is_untouched(self):
        passed, report = self.judge({"src/App.java": "class App { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertNotIn("裁決編號", report)

    def test_checked_even_when_the_log_is_not_law(self):
        """決策紀錄沒有列為律法的專案，修改它是建構 PR，照樣檢查。"""
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": MANIFEST.replace("docs/decision-log.md   ruling\n", "")})
        self.base = self.commit("決策紀錄不是律法")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({self.LOG: self.MINE + "\n## D-002 — 別人的\n"})
        self.assertFalse(passed, report)
        self.assertIn("建構 PR", report)


class RegisterFolderTest(RepoCase):
    """0.26.0：登記檔也照裁決分開（<登記檔>.d/D-<編號>.txt）。舊的登記檔只能刪，新的登記寫在自己那筆裁決的檔案。"""

    def setUp(self):
        super().setUp()
        self.new_base("register-folder", {"law/manifest.txt": MANIFEST + "baseline.d/            baseline\n",
                                          "baseline.d/D-001.txt": "violation-x\nviolation-y\n"}, "登記檔分開")

    def amend(self, files, decision="D-001"):
        return self.judge({**files, **dict([record(decision=decision, paths=("baseline.d/", "baseline.txt"))])})

    def test_a_new_register_in_its_own_file_passes(self):
        passed, report = self.amend({"baseline.d/D-001.txt": "violation-x\nviolation-y\nviolation-z\n"})
        self.assertTrue(passed, report)

    def test_another_amendment_merging_first_does_not_touch_mine(self):
        self.git("checkout", "-q", "main")
        self.write({"baseline.d/D-003.txt": "violation-other\n"})
        self.base = self.commit("別人的修法先合併")
        self.git("checkout", "-q", "change")
        passed, report = self.amend({"baseline.d/D-001.txt": "violation-x\nviolation-y\nviolation-z\n"})
        self.assertTrue(passed, report)

    def test_a_build_cannot_add_a_register(self):
        for files in ({"baseline.d/D-002.txt": "violation-new\n"},
                      {"baseline.d/D-001.txt": "violation-x\nviolation-y\nviolation-new\n"}):
            self.git("checkout", "-q", "-B", "change", "main")
            passed, report = self.judge(files)
            self.assertFalse(passed, report)
            self.assertIn("[未通過] 登記只能刪　— %s：建構不能新增登記" % list(files)[0], report)

    def test_a_build_can_delete_lines_and_the_whole_file(self):
        passed, report = self.judge({"baseline.d/D-001.txt": "violation-x\n", "src/App.java": "class App { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertIn("免修法的基線修改", report)
        self.git("checkout", "-q", "-B", "change", "main")
        passed, report = self.judge({"baseline.d/D-001.txt": None, "src/App.java": "class App { int x; }\n"})
        self.assertTrue(passed, report)
        self.assertIn("建構 PR", report)

    def test_deleting_the_old_register_file_still_needs_an_amendment(self):
        passed, report = self.judge({"baseline.txt": None})
        self.assertFalse(passed, report)

    def test_the_old_register_file_is_frozen(self):
        passed, report = self.amend({"baseline.txt": BASE_FILES["baseline.txt"] + "violation-new\n"})
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 新的登記寫在登記的目錄　— baseline.txt 已經凍結，只能刪。請寫在 baseline.d/D-001.txt", report)

    def test_the_file_is_named_after_this_ruling(self):
        passed, report = self.amend({"baseline.d/D-009.txt": "violation-new\n"})
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 登記檔的檔名是這次的裁決　— baseline.d/D-009.txt：這次的裁決是 D-001", report)

    def test_without_the_folder_in_the_manifest_nothing_changes(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": MANIFEST})
        self.base = self.commit("沒有分開")
        self.git("checkout", "-q", "-B", "change")
        passed, report = self.judge({"baseline.txt": BASE_FILES["baseline.txt"] + "violation-new\n",
                                     **dict([record(paths=("baseline.txt",))])})
        self.assertTrue(passed, report)


class RulingFolderTest(RepoCase):
    """0.25.0：一筆裁決一個檔案（@decision-dir）。兩張修法各加各的檔案，不會改到同一個地方。"""

    LOG = "docs/decision-log.md"
    DIR = "law/decisions/"

    def setUp(self):
        super().setUp()
        self.new_base("ruling-folder", {"law/manifest.txt": MANIFEST + "@decision-dir law/decisions/\n"},
                      "裁決改成一筆一個檔案")

    @staticmethod
    def ruling(number, title="我的", status="accepted"):
        return "## %s — %s\n\n### Status\n\n`%s`\n\n內容\n" % (number, title, status)

    def amend(self, files, decision="D-002"):
        return self.judge({**files, **dict([record(decision=decision, paths=("law/decisions/", self.LOG))])})

    def advance_main(self, files):
        self.git("checkout", "-q", "main")
        self.write(files)
        self.base = self.commit("別人的修法先合併")
        self.git("checkout", "-q", "change")

    def test_a_ruling_in_its_own_file_passes(self):
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002")})
        self.assertTrue(passed, report)
        for name in ("裁決編號沒有重複", "新增的裁決編號還沒有人用", "新的裁決寫在裁決的目錄", "裁決的檔名與編號一致",
                     "紀錄指向的裁決存在"):
            self.assertIn("[通過] " + name, report)

    def test_another_amendment_merging_first_does_not_touch_mine(self):
        """別人的裁決先合併：兩邊加的是不同的檔案，這一張照樣通過。"""
        self.advance_main({self.DIR + "D-003.md": self.ruling("D-003", "別人的")})
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002")})
        self.assertTrue(passed, report)

    def test_a_new_ruling_in_the_frozen_log_fails(self):
        passed, report = self.amend({self.LOG: BASE_FILES[self.LOG] + "\n## D-002 — 我的\n\n內容\n"})
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 新的裁決寫在裁決的目錄　— D-002 加在 docs/decision-log.md（已經凍結）。"
                      "請改寫成 law/decisions/D-002.md", report)

    def test_editing_an_old_ruling_in_the_log_is_still_allowed(self):
        passed, report = self.amend({self.LOG: BASE_FILES[self.LOG].replace("內容", "內容（補充）"),
                                     self.DIR + "D-002.md": self.ruling("D-002")})
        self.assertTrue(passed, report)

    def test_the_same_number_in_the_log_and_the_folder_fails(self):
        passed, report = self.amend({self.DIR + "D-001.md": self.ruling("D-001")}, decision="D-001")
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 裁決編號沒有重複　— 出現兩次以上：D-001（docs/decision-log.md、law/decisions/D-001.md）", report)

    def test_file_name_and_number_must_agree(self):
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-003")}, decision="D-003")
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 裁決的檔名與編號一致　— law/decisions/D-002.md 裡面寫的是 D-003", report)

    def test_one_file_holds_one_ruling(self):
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002") + "\n" + self.ruling("D-003")})
        self.assertFalse(passed, report)
        self.assertIn("law/decisions/D-002.md 裡面寫的是 D-002、D-003", report)

    def test_number_taken_on_the_target_after_branching_fails(self):
        self.advance_main({self.DIR + "D-002.md": self.ruling("D-002", "別人的")})
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002")})
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 新增的裁決編號還沒有人用", report)
        self.assertIn("— 別人的", report)

    def test_record_must_point_to_a_ruling_that_exists_somewhere(self):
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002")}, decision="D-009")
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 紀錄指向的裁決存在　— D-009 在 docs/decision-log.md、law/decisions/", report)

    def test_other_files_in_the_folder_are_not_rulings(self):
        passed, report = self.amend({self.DIR + "D-002.md": self.ruling("D-002"), self.DIR + "README.md": "## D-001 說明\n"})
        self.assertTrue(passed, report)

    def test_folder_without_a_log_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": MANIFEST.replace("@decision-log docs/decision-log.md\n", "@decision-dir law/decisions/\n")})
        self.base = self.commit("沒有決策紀錄")
        self.git("checkout", "-q", "-B", "change")
        with self.assertRaises(check.NotEvaluated):
            self.judge({"src/App.java": "class App { int x; }\n"})

    def test_build_ruling_reads_the_folder_on_base(self):
        """建構依據的裁決在目錄裡：在 base 生效就通過；狀態不是生效中、或還沒合併，不通過。"""
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": BUILD_RULING_MANIFEST + "@decision-dir law/decisions/\n",
                    self.LOG: BUILD_RULING_LOG,
                    self.DIR + "D-005.md": self.ruling("D-005"),
                    self.DIR + "D-006.md": self.ruling("D-006", status="superseded")})
        self.base = self.commit("build-ruling base")
        for subject, passes, text in (("build: D-005 目錄裡的裁決", True, "[通過] 宣告的裁決已在 base 生效"),
                                      ("build: D-001 舊紀錄裡的裁決", True, "[通過] 宣告的裁決已在 base 生效"),
                                      ("build: D-006 被取代的", False, "D-006 的狀態是 superseded"),
                                      ("build: D-007 還沒合併", False, "D-007 不在 base 的 docs/decision-log.md、law/decisions/")):
            self.git("checkout", "-q", "-B", "change", "main")
            self.write({"src/App.java": "class App { int x; }\n"})
            head = self.commit(subject)
            passed, report = check.evaluate(self.repo, self.base, head)
            report = "\n".join(report)
            self.assertEqual(passes, passed, report)
            self.assertIn(text, report)


class BuildRulingTest(RepoCase):
    """建構 PR 要宣告依據的裁決，而且裁決已經在 base 生效。"""

    def setUp(self):
        super().setUp()
        self.new_base("build-ruling", {"law/manifest.txt": BUILD_RULING_MANIFEST,
                                       "docs/decision-log.md": BUILD_RULING_LOG}, "build-ruling base")

    def change(self, message, files=None):
        self.write(files if files is not None else {"src/App.java": "class App { int x; }\n"})
        return self.commit(message)

    def verdict(self, head=None):
        passed, report = check.evaluate(self.repo, self.base, head or "HEAD")
        return passed, "\n".join(report)

    def test_ruling_in_the_commit_subject_that_exists_on_base_passes(self):
        self.change("build: D-001 調整 App")
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertIn("建構 PR", report)
        self.assertIn("[通過] 建構宣告了依據的裁決", report)
        self.assertIn("[通過] 宣告的裁決已在 base 生效", report)

    def test_ruling_that_is_not_on_base_fails(self):
        self.change("build: D-003 依據還沒合併的裁決")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 宣告的裁決已在 base 生效", report)
        self.assertIn("D-003 不在 base", report)

    def test_build_passes_once_its_ruling_reaches_base(self):
        """同一個建構提交：裁決還沒進 base 時未通過；修法合併、base 前進之後通過。"""
        self.change("build: D-003 依據還沒合併的裁決")
        self.assertFalse(self.verdict()[0])
        self.git("checkout", "-q", "main")
        self.write({"docs/decision-log.md": BUILD_RULING_LOG + "\n## D-003 — 新的裁決\n\n### Status\n\n`accepted`\n"})
        self.base = self.commit("law: D-003")
        self.git("checkout", "-q", "change")
        self.git("merge", "-q", "--no-edit", "main")
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_token_with_a_different_width_is_not_a_declaration(self):
        """位數與決策紀錄的編號不同的代號不是裁決：D-0010、D-1 都不算宣告。"""
        for subject in ("build: D-0010 編號只是前幾碼相同", "build: D-1 第一批"):
            with self.subTest(subject=subject):
                self.git("checkout", "-q", "-B", "change", self.base)
                self.change(subject)
                passed, report = self.verdict()
                self.assertFalse(passed, report)
                self.assertIn("[未通過] 建構宣告了依據的裁決", report)

    def test_batch_label_next_to_a_ruling_is_ignored(self):
        """回放歷史時遇到的寫法：「D-001 D-1 回應契約」的 D-1 是批次，不是裁決。"""
        self.change("build: D-001 D-1 回應契約")
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertNotIn("D-1 不在 base", report)

    def test_superseded_ruling_fails(self):
        self.change("build: D-002 依據已被取代的裁決")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("D-002 的狀態是 superseded", report)

    def test_ruling_without_a_readable_status_fails(self):
        self.change("build: D-004 裁決沒有寫狀態")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("D-004 讀不到狀態", report)

    def test_no_declaration_fails(self):
        self.change("調整 App")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 建構宣告了依據的裁決", report)

    def test_ruling_mentioned_only_in_the_body_is_not_a_declaration(self):
        self.change("調整 App\n\n順便提到 D-001，但標題沒有寫")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 建構宣告了依據的裁決", report)

    def test_ruling_none_with_a_reason_passes_with_a_notice(self):
        head = self.change("build: 刪除沒有使用的類別\n\nRuling: none — 清理，沒有行為變更")
        passed, report, _, notices = check.evaluate_details(self.repo, self.base, head)
        text = "\n".join(report)
        self.assertTrue(passed, text)
        self.assertIn("沒有對應裁決的建構", text)
        self.assertIn("清理，沒有行為變更", text)
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][0], "沒有對應裁決的建構")
        self.assertIn(head[:12], notices[0][1])

    def test_ruling_none_accepts_a_plain_hyphen_or_colon_before_the_reason(self):
        for separator in ("-", "--", ":", "："):
            with self.subTest(separator=separator):
                self.git("checkout", "-q", "-B", "change", self.base)
                self.change("tidy\n\nRuling: none %s 清理" % separator)
                passed, report = self.verdict()
                self.assertTrue(passed, report)

    def test_ruling_none_without_a_reason_fails(self):
        self.change("build: 刪除沒有使用的類別\n\nRuling: none")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("Ruling: none 沒有寫理由", report)

    def test_declarations_are_combined_across_the_commits_of_a_pr(self):
        self.change("build: D-001 調整 App")
        self.change("補測試", {"src/AppTest.java": "class AppTest {}\n"})
        passed, report = self.verdict()
        self.assertTrue(passed, report)

    def test_one_missing_ruling_among_several_fails(self):
        self.change("build: D-001、D-003 兩個裁決")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("D-003 不在 base", report)
        self.assertNotIn("D-001 不在 base", report)

    def test_ruling_and_none_together_pass_with_a_notice(self):
        self.change("build: D-001 調整 App")
        head = self.change("tidy\n\nRuling: none — 順手清理", {"src/Other.java": "class Other {}\n"})
        passed, report, _, notices = check.evaluate_details(self.repo, self.base, head)
        self.assertTrue(passed, "\n".join(report))
        self.assertEqual(len(notices), 1)

    def test_merge_commits_do_not_declare(self):
        """merge 提交的訊息不算宣告：程式的提交自己沒有宣告時仍然未通過。"""
        self.change("調整 App")
        self.git("checkout", "-q", "main")
        self.write({"docs/guide.md": "說明（更新）\n"})
        self.base = self.commit("docs")
        self.git("checkout", "-q", "change")
        self.git("merge", "-q", "--no-ff", "-m", "Merge main: D-001", "main")
        passed, report = self.verdict()
        self.assertFalse(passed, report)
        self.assertIn("[未通過] 建構宣告了依據的裁決", report)

    def test_documentation_only_change_needs_no_declaration(self):
        self.change("docs: 更新說明", {"docs/guide.md": "說明（更新）\n"})
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertNotIn("建構宣告了依據的裁決", report)

    def test_shrinking_a_baseline_alone_needs_no_declaration(self):
        self.change("縮短基線", {"baseline.txt": "violation-a\nviolation-b\n"})
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertNotIn("建構宣告了依據的裁決", report)

    def test_amendment_pr_is_not_asked_for_a_declaration(self):
        path, content = record()
        self.change("調整規則", {"rules/Rule.java": "class Rule { boolean strict = false; }\n", path: content})
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertIn("修法 PR", report)
        self.assertNotIn("建構宣告了依據的裁決", report)

    def test_without_the_directive_nothing_changes(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": MANIFEST})
        self.base = self.commit("no directive")
        self.git("checkout", "-q", "-B", "change")
        self.change("調整 App")
        passed, report = self.verdict()
        self.assertTrue(passed, report)
        self.assertNotIn("建構宣告了依據的裁決", report)

    def test_directive_is_read_from_base_not_from_the_pr(self):
        """PR 把指示從清冊拿掉也沒有用：清冊讀 base；而且改清冊本身就是修法。"""
        self.change("調整 App", {"src/App.java": "class App { int x; }\n", "law/manifest.txt": MANIFEST})
        passed, report = self.verdict()
        self.assertFalse(passed, report)

    def test_unknown_directive_value_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": MANIFEST + "@build-ruling optional\n"})
        self.base = self.commit("bad directive")
        self.git("checkout", "-q", "-B", "change")
        self.change("build: D-001 調整 App")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, "HEAD")

    def test_directive_without_a_decision_log_is_not_evaluated(self):
        self.git("checkout", "-q", "main")
        self.write({"law/manifest.txt": BUILD_RULING_MANIFEST.replace("@decision-log docs/decision-log.md\n", "")})
        self.base = self.commit("no decision log")
        self.git("checkout", "-q", "-B", "change")
        self.change("build: D-001 調整 App")
        with self.assertRaises(check.NotEvaluated):
            check.evaluate(self.repo, self.base, "HEAD")

    def test_notices_become_github_warnings_on_actions(self):
        import contextlib
        import io
        head = self.change("tidy\n\nRuling: none — 清理")
        out = io.StringIO()
        old = os.environ.get("GITHUB_ACTIONS")
        os.environ["GITHUB_ACTIONS"] = "true"
        try:
            with contextlib.redirect_stdout(out):
                code = check.main(["--repo", self.repo, "--base", self.base, "--head", head])
        finally:
            if old is None:
                del os.environ["GITHUB_ACTIONS"]
            else:
                os.environ["GITHUB_ACTIONS"] = old
        self.assertEqual(code, check.EXIT_PASS, out.getvalue())
        self.assertIn("::warning title=沒有對應裁決的建構::", out.getvalue())


if __name__ == "__main__":
    unittest.main()
