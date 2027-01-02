"""rule_check.py：程式寫法的規則。"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import rule_check  # noqa: E402

RULE = """id: R-01
title: 不可以關掉憑證檢查
sources: [E-01, D-002]
why: 關掉之後連到假的主機也不會發現
fix: 拿掉 verify=False，改用憑證檔
files: ["app/**/*.py"]
exclude: ["app/vendor/**"]
check:
  kind: pattern
  forbid: 'verify\\s*=\\s*False'
"""
COMMAND = """id: R-02
title: 呼叫外部服務要有等候上限
sources: [D-001]
why: 對方不回應時會一直等
fix: 加上 timeout
files: ["app/**/*.py"]
check:
  kind: command
  run: [python, check.py]
"""
CHECKER = """import os, sys
root = sys.argv[1]
for folder, _, files in os.walk(root):
    for name in files:
        path = os.path.join(folder, name)
        for number, line in enumerate(open(path, encoding="utf-8"), 1):
            if "get(" in line and "timeout" not in line:
                print("%s:%d: 沒有 timeout" % (os.path.relpath(path, root), number))
"""
BAD, GOOD = "requests.get(url, verify=False)\n", "requests.get(url, timeout=5)\n"


class RuleCheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        self.write("law/manifest.txt", "@decision-log law/decision-log.md\n")
        self.write("law/decision-log.md", "## D-001 甲\n\n## D-002 乙\n")
        self.write("docs/escapes.yaml", "escapes:\n  - { id: E-01 }\n")
        self.rule("R-01", RULE, BAD, GOOD)
        self.write("app/services/ok.py", GOOD)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def rule(self, name, text, bad, good):
        self.write("law/rules/%s/rule.yaml" % name, text)
        self.write("law/rules/%s/samples/bad/app/x.py" % name, bad)
        self.write("law/rules/%s/samples/good/app/x.py" % name, good)

    def test_rulings_are_also_read_from_the_folder(self):
        """一筆裁決一個檔案（@decision-dir）：目錄裡的裁決和決策紀錄裡的一樣算數，別的檔案不算。"""
        self.assertEqual({"D-001", "D-002"}, rule_check.decisions(self.repo, "law/manifest.txt"))
        self.write("law/manifest.txt", "@decision-log law/decision-log.md\n@decision-dir law/decisions/\n")
        self.assertEqual({"D-001", "D-002"}, rule_check.decisions(self.repo, "law/manifest.txt"))
        self.write("law/decisions/D-003.md", "## D-003 丙\n")
        self.write("law/decisions/README.md", "## D-004 不是裁決檔\n")
        self.assertEqual({"D-001", "D-002", "D-003"}, rule_check.decisions(self.repo, "law/manifest.txt"))

    def check(self, *extra, escapes=True):
        args = ["--repo", self.repo, *extra]
        if escapes:
            args += ["--escapes", os.path.join(self.repo, "docs/escapes.yaml")]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = rule_check.main(args)
        return code, printed.getvalue()

    def assert_fails(self, expected, **options):
        code, report = self.check(**options)
        self.assertEqual(code, 1, report)
        self.assertIn(expected, report)

    def change(self, old, new, text=RULE):
        self.assertIn(old, text)
        self.write("law/rules/R-01/rule.yaml", text.replace(old, new))

    # --- 通過 ---

    def test_a_clean_project_passes(self):
        code, report = self.check()
        self.assertEqual(code, 0, report)
        self.assertIn("程式寫法的規則：1 條", report)
        self.assertIn("law/rules/R-01 不可以關掉憑證檢查：通過，已知違規 0 處", report)
        self.assertNotIn("注意", report)

    def test_samples_and_excluded_files_are_not_the_project(self):
        self.write("app/vendor/lib.py", BAD)
        self.write("tools/script.py", BAD)
        code, report = self.check()
        self.assertEqual(code, 0, report)

    def test_the_rules_folder_and_installed_packages_are_never_scanned(self):
        # files 寫成整個專案時，規則自己的違規樣本與安裝的套件都不算專案的程式
        self.change('files: ["app/**/*.py"]', 'files: ["**/*.py"]')
        self.write("node_modules/pkg/x.py", BAD)
        code, report = self.check()
        self.assertEqual(code, 0, report)
        self.write("scripts/x.py", BAD)
        self.assert_fails("[違規] scripts/x.py:1")

    # --- 違規 ---

    def test_a_violation_names_the_file_the_line_and_the_fix(self):
        self.write("app/services/call.py", "import requests\n" + BAD)
        self.assert_fails("  [違規] app/services/call.py:2\n  怎麼改：拿掉 verify=False，改用憑證檔")

    def test_require_reports_files_without_the_pattern(self):
        self.change("  forbid: 'verify\\s*=\\s*False'", "  require: 'timeout'")
        self.write("law/rules/R-01/samples/bad/app/x.py", BAD)
        self.write("app/services/call.py", "x = 1\n")
        self.assert_fails("  [違規] app/services/call.py:1　沒有一定要有的寫法")

    # --- 樣本 ---

    def test_a_bad_sample_that_is_not_caught_means_the_rule_is_broken(self):
        self.change("verify\\s*=\\s*False", "verify\\s*=\\s*Flase")
        self.assert_fails("規則壞了：違規樣本 samples/bad/app/x.py 沒有被指出來")

    def test_a_good_sample_that_is_caught_means_the_rule_is_broken(self):
        self.change("verify\\s*=\\s*False", "requests")
        self.assert_fails("規則壞了：合格樣本 samples/good/app/x.py:1 被當成違規")

    def test_both_samples_are_required_and_must_match_files(self):
        os.remove(os.path.join(self.repo, "law/rules/R-01/samples/good/app/x.py"))
        self.assert_fails("samples/good 沒有符合 files 的合格樣本")
        self.rule("R-01", RULE, BAD, GOOD)
        os.remove(os.path.join(self.repo, "law/rules/R-01/samples/bad/app/x.py"))
        self.write("law/rules/R-01/samples/bad/x.py", BAD)
        self.assert_fails("samples/bad 沒有符合 files 的違規樣本")

    def test_a_broken_rule_does_not_report_project_violations(self):
        self.change("verify\\s*=\\s*False", "verify\\s*=\\s*Flase")
        self.write("app/services/call.py", BAD)
        code, report = self.check()
        self.assertNotIn("[違規]", report)

    # --- 已知違規 ---

    def test_known_violations_pass_and_are_counted(self):
        self.write("app/old.py", BAD + BAD)
        self.write("law/rules/known-violations.txt", "# 舊的\nR-01  app/old.py\nR-01  app/old.py\n")
        code, report = self.check()
        self.assertEqual(code, 0, report)
        self.assertIn("通過，已知違規 2 處", report)

    def test_a_fixed_violation_must_be_removed_from_the_list(self):
        self.write("app/old.py", BAD)
        self.write("law/rules/known-violations.txt", "R-01  app/old.py\nR-01  app/old.py\n")
        self.assert_fails("app/old.py：登記了 2 處已知違規，實際 1 處。修好的要從 known-violations.txt 刪掉")
        self.write("app/old.py", GOOD)
        self.assert_fails("登記了 2 處已知違規，實際 0 處")

    def test_one_more_violation_than_listed_fails(self):
        self.write("app/old.py", BAD + BAD)
        self.write("law/rules/known-violations.txt", "R-01  app/old.py\n")
        self.assert_fails("app/old.py：登記了 1 處已知違規，實際 2 處，分不出哪些是新的")

    def test_the_list_itself_is_checked(self):
        self.write("law/rules/known-violations.txt", "R-01 app/old.py 3\n")
        self.assert_fails("known-violations.txt 第 1 行：要寫成「R-01  檔案路徑」")
        self.write("law/rules/known-violations.txt", "R-09  app/old.py\n")
        self.assert_fails("known-violations.txt 登記了不存在的規則 R-09")

    def test_known_violations_split_by_ruling_are_read_too(self):
        """0.26.0：known-violations.d/D-<編號>.txt 和舊檔一起算；格式錯誤指出是哪一份。"""
        self.write("app/old.py", BAD + BAD)
        self.write("law/rules/known-violations.txt", "R-01  app/old.py\n")
        self.write("law/rules/known-violations.d/D-070.txt", "# 這一筆登記的\nR-01  app/old.py\n")
        self.write("law/rules/known-violations.d/README.md", "R-01  app/old.py\n")
        code, report = self.check()
        self.assertEqual(code, 0, report)
        self.assertIn("通過，已知違規 2 處", report)
        self.write("law/rules/known-violations.d/D-070.txt", "R-01 app/old.py 3\n")
        self.assert_fails("known-violations.d/D-070.txt 第 1 行：要寫成「R-01  檔案路徑」")

    # --- 出處 ---

    def test_sources_must_exist(self):
        self.change("[E-01, D-002]", "[E-01, D-009]")
        self.assert_fails("出處 D-009 不存在")
        self.change("[E-01, D-002]", "[E-07]")
        self.assert_fails("出處 E-07 不存在")

    def test_without_the_escapes_file_it_says_what_was_not_checked(self):
        self.change("[E-01, D-002]", "[E-07, D-002]")
        code, report = self.check(escapes=False)
        self.assertEqual(code, 0, report)
        self.assertIn("注意：沒有給 --escapes，E- 開頭的出處沒有核對", report)

    # --- 格式 ---

    def test_what_a_rule_may_not_say(self):
        for old, new, expected in (
                ("sources: [E-01, D-002]\n", "", "要有 sources"),
                ("sources: [E-01, D-002]", "sources: []", "sources 至少一個"),
                ("sources: [E-01, D-002]", "sources: [負責人說的]", "sources 至少一個"),
                ("id: R-01", "id: R-02", "id 要和目錄同名（R-01）"),
                ("why: 關掉之後連到假的主機也不會發現\n", "", "要有 why"),
                ("fix: 拿掉 verify=False，改用憑證檔", "fix: ''", "fix 要是文字，不能是空的"),
                ('files: ["app/**/*.py"]', "files: app", "files 要是清單"),
                ("  kind: pattern", "  kind: ai", "check.kind 要是 pattern 或 command"),
                ("  forbid: 'verify\\s*=\\s*False'", "  forbid: '('", "check.forbid 不是合法的正規表示式"),
                ("  forbid: 'verify\\s*=\\s*False'\n", "", "pattern 要有 forbid 或 require 其中一個"),
                ("title: 不可以關掉憑證檢查", "title: 不可以關掉憑證檢查\nseverity: high", "不認得的欄位 severity"),
        ):
            with self.subTest(new):
                self.change(old, new)
                self.assert_fails(expected)

    def test_folders_must_be_rule_ids(self):
        self.write("law/rules/timeouts/rule.yaml", RULE)
        self.assert_fails("law/rules/timeouts：問題 1 個\n  [問題] 目錄名稱要是規則的編號")

    # --- command ---

    def test_a_command_rule(self):
        self.rule("R-02", COMMAND, "requests.get(url)\n", GOOD)
        self.write("law/rules/R-02/check.py", CHECKER)
        code, report = self.check()
        self.assertEqual(code, 0, report)
        self.write("app/services/call.py", "x = 1\nrequests.get(url)\n")
        self.assert_fails("  [違規] app/services/call.py:2　沒有 timeout")

    def test_a_command_that_fails_or_prints_nonsense_is_a_problem(self):
        self.rule("R-02", COMMAND, "requests.get(url)\n", GOOD)
        self.write("law/rules/R-02/check.py", "import sys\nsys.exit(3)\n")
        self.assert_fails("檢查程式的結束碼是 3")
        self.write("law/rules/R-02/check.py", "print('好像有問題')\n")
        self.assert_fails("檢查程式印了看不懂的一行：好像有問題")

    def test_what_cannot_be_evaluated(self):
        code, report = self.check("--rules", "law/missing")
        self.assertEqual(code, 2, report)
        self.assertIn("找不到規則的目錄", report)


    def test_a_principle_can_be_the_source_and_its_examples_are_not_scanned(self):
        self.rule("R-01", RULE.replace("[E-01, D-002]", "[P-03]").replace('"app/**/*.py"', '"**/*.py"'),
                  BAD, GOOD)
        self.write("law/principles/P-03/bad/app/sample.py", BAD)  # 原則的不合格例子，不算專案的違規
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("沒有核對", out)

    def test_a_principle_source_that_does_not_exist_fails(self):
        self.rule("R-01", RULE.replace("[E-01, D-002]", "[P-09]"), BAD, GOOD)
        self.write("law/principles/P-03/principle.yaml", "id: P-03\n")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("出處 P-09 不存在", out)

    def test_without_a_principles_folder_the_source_is_reported_as_not_checked(self):
        self.rule("R-01", RULE.replace("[E-01, D-002]", "[P-03]"), BAD, GOOD)
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("P- 開頭的出處沒有核對", out)

if __name__ == "__main__":
    unittest.main()
