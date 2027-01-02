#!/usr/bin/env python3
"""related_tests.py 的測試：對照表要涵蓋 repo 裡每一個檔案，挑出來的測試檔要存在。"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
import related_tests  # noqa: E402


def tracked():
    done = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True)
    return [p for p in done.stdout.decode("utf-8").split("\0") if p]


class TableTest(unittest.TestCase):
    def test_every_tracked_file_is_covered(self):
        files = tracked()
        if not files:
            self.skipTest("不在 git 的工作目錄裡")
        missing = [path for path in files if related_tests.match(path) is None]
        self.assertEqual([], missing, "這些檔案對照不到，請在 RULES 加一條")

    def test_every_program_file_has_its_own_rule(self):
        # 目錄的規則不算：新增一支程式時要明白寫出它由哪些測試檔負責
        named = {pattern for pattern, _, _ in related_tests.RULES}
        for folder in ("harness-core", "tools"):
            for name in sorted(os.listdir(os.path.join(ROOT, folder))):
                if name.endswith(".py"):
                    self.assertIn("%s/%s" % (folder, name), named)

    def test_every_named_test_exists(self):
        existing = set(related_tests.all_tests(ROOT))
        for pattern, tests, _ in related_tests.RULES:
            for name in tests:
                if name == "<自己>":
                    continue
                if name.startswith("node:"):
                    self.assertIn(name[5:], related_tests.NODE, pattern)
                else:
                    self.assertIn(name, existing, pattern)
        for name in related_tests.ALWAYS:
            self.assertIn(name, existing)

    def test_every_test_file_is_reachable(self):
        reachable = set(related_tests.ALWAYS)
        for _, tests, _ in related_tests.RULES:
            reachable.update(tests)
        for name in related_tests.all_tests(ROOT):
            self.assertIn(name, reachable, "沒有任何一條規則會跑到 %s" % name)

    def test_a_rule_without_tests_says_why(self):
        for pattern, tests, note in related_tests.RULES:
            if not tests:
                self.assertTrue(note, pattern)


class SelectTest(unittest.TestCase):
    def test_one_program_file(self):
        rows, python, node, everything = related_tests.select(["harness-core/law_sign.py"], ROOT)
        self.assertEqual(["test_skill", "test_law_sign"], python)
        self.assertEqual([], node)
        self.assertFalse(everything)

    def test_documents_only_run_the_quick_one(self):
        rows, python, node, everything = related_tests.select(
            ["projects/template.md", "README.md", "handbook.md", "skill/build.md"], ROOT)
        self.assertEqual(["test_skill"], python)
        self.assertFalse(everything)

    def test_the_format_document_runs_its_own_check(self):
        _, python, _, _ = related_tests.select(["harness-core/SPEC-FORMAT.md"], ROOT)
        self.assertEqual(["test_skill", "test_spec_format"], python)

    def test_a_test_file_runs_itself(self):
        _, python, _, _ = related_tests.select(["tools/tests/test_mutate.py"], ROOT)
        self.assertEqual(["test_skill", "test_mutate"], python)

    def test_the_shared_setup_runs_the_tests_that_borrow_it(self):
        _, python, _, _ = related_tests.select(["harness-core/tests/test_law_check.py"], ROOT)
        self.assertEqual(["test_skill", "test_law_check", "test_law_sign"], python)

    def test_node_tests_are_listed_separately(self):
        _, python, node, _ = related_tests.select(["harness-core/manual/manual.js"], ROOT)
        self.assertEqual(["test_skill"], python)
        self.assertEqual(["node:manual"], node)

    def test_an_unknown_file_runs_everything(self):
        rows, python, node, everything = related_tests.select(["harness-core/new_tool.py", "tools/preflight.py"], ROOT)
        self.assertTrue(everything)
        self.assertEqual(related_tests.all_tests(ROOT), python)
        self.assertEqual(3, len(node))
        self.assertIn(("harness-core/new_tool.py", None, "對照不到（還沒有加進對照表）"), rows)

    def test_an_unknown_helper_in_a_test_folder_runs_everything(self):
        _, _, _, everything = related_tests.select(["tools/tests/helpers.py"], ROOT)
        self.assertTrue(everything)

    def test_nothing_changed_runs_nothing(self):
        rows, python, node, everything = related_tests.select([], ROOT)
        self.assertEqual(([], [], [], False), (rows, python, node, everything))

    def test_tests_are_not_repeated(self):
        _, python, _, _ = related_tests.select(["harness-core/law_check.py", "harness-core/law_approve.py"], ROOT)
        self.assertEqual(len(python), len(set(python)))


class ReportTest(unittest.TestCase):
    def test_report_lists_files_and_counts(self):
        result = related_tests.select(["harness-core/law_sign.py", "handbook.md"], ROOT)
        text = "\n".join(related_tests.report(*result, total=18))
        self.assertIn("這次改到 2 個檔案：", text)
        self.assertIn("harness-core/law_sign.py → test_law_sign", text)
        self.assertIn("要跑 2 個測試檔（全部有 18 個）：test_skill、test_law_sign。全部的測試由 CI 跑。", text)

    def test_report_says_when_everything_runs(self):
        result = related_tests.select(["harness-core/new_tool.py"], ROOT)
        text = "\n".join(related_tests.report(*result, total=18))
        self.assertIn("對照不到（還沒有加進對照表）", text)
        self.assertIn("跑全部的測試。", text)


if __name__ == "__main__":
    unittest.main()
