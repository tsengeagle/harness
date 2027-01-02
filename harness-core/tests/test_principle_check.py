"""principle_check.py：設計的原則。"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import principle_check  # noqa: E402

P2 = """id: P-02
title: 工具列固定
since: 2026-12-30
scope: [畫面]
rule: 搜尋與主要操作永遠看得到
why: 資料變長時不用捲回最上面
sources:
  - D-001
  - E-01
  - { said: 要有原則當指導, date: 2026-12-30 }
check: 表格捲到最下面時，搜尋還看得到嗎？
examples: [GitLab 使用者]
"""
P6 = """id: P-06
title: 分層
since: 2026-12-30
scope: [架構]
rule: 路由只呼叫服務
why: 規則集中在一個地方
sources: [D-002]
check: import 的東西都在下一層嗎？
examples: [app/routes/good.py]
rules: [R-02]
"""
RULE = "id: R-02\ntitle: 路由不查資料庫\nsources: [P-06]\n"
DOC = """# 示意圖

## 原則對照

適用範圍：畫面
對照日期：2026-12-30

| 原則 | 結果 | 說明 |
|---|---|---|
| P-02 工具列固定 | 照做 | 圖 1 |

## 下一節

| P-99 | 照做 | 不在對照表裡，不算 |
"""


class PrincipleCheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        self.write("law/manifest.txt", "@decision-log law/decision-log.md\n")
        self.write("law/decision-log.md", "## D-001 甲\n\n## D-002 乙\n")
        self.write("docs/escapes.yaml", "escapes:\n  - { id: E-01 }\n")
        self.principle("P-02", P2)
        self.principle("P-06", P6)
        self.write("law/rules/R-02/rule.yaml", RULE)
        self.write("app/routes/good.py", "x = 1\n")
        self.write("docs/mock.md", DOC)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def principle(self, name, text, bad=True, good=True):
        self.write("law/principles/%s/principle.yaml" % name, text)
        if bad:
            self.write("law/principles/%s/bad/mock.html" % name, "<p>不合格</p>\n")
        if good:
            self.write("law/principles/%s/good/mock.html" % name, "<p>合格</p>\n")

    def test_rulings_are_also_read_from_the_folder(self):
        """一筆裁決一個檔案（@decision-dir）：目錄裡的裁決和決策紀錄裡的一樣算數，別的檔案不算。"""
        self.assertEqual({"D-001", "D-002"}, principle_check.decisions(self.repo, "law/manifest.txt"))
        self.write("law/manifest.txt", "@decision-log law/decision-log.md\n@decision-dir law/decisions/\n")
        self.assertEqual({"D-001", "D-002"}, principle_check.decisions(self.repo, "law/manifest.txt"))
        self.write("law/decisions/D-003.md", "## D-003 丙\n")
        self.write("law/decisions/README.md", "## D-004 不是裁決檔\n")
        self.assertEqual({"D-001", "D-002", "D-003"}, principle_check.decisions(self.repo, "law/manifest.txt"))

    def check(self, *extra, escapes=True, docs=True):
        args = ["--repo", self.repo, *extra]
        if escapes:
            args += ["--escapes", os.path.join(self.repo, "docs/escapes.yaml")]
        if docs:
            args += ["--docs", "docs"]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = principle_check.main(args)
        return code, printed.getvalue()

    def assert_fails(self, expected, **options):
        code, out = self.check(**options)
        self.assertEqual(code, 1, out)
        self.assertIn(expected, out)

    def test_good_principles_and_table_pass(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("P-02 工具列固定：通過（畫面）", out)
        self.assertIn("docs/mock.md 的原則對照：通過", out)
        self.assertIn("有原則對照表的文件：1 份", out)
        self.assertNotIn("出處沒有核對", out)
        if type(self) is PrincipleCheckTest:  # 沒有方向的清單時要說沒有核對
            self.assertIn("harness 的方向沒有核對", out)

    def test_missing_and_unknown_fields(self):
        self.principle("P-02", P2.replace("why: 資料變長時不用捲回最上面\n", "") + "extra: 1\n")
        self.assert_fails("缺少 why")
        self.assert_fails("不認得的欄位 extra")

    def test_the_id_must_match_the_folder(self):
        self.principle("P-02", P2.replace("id: P-02", "id: P-03"))
        self.assert_fails("id 是 P-03，和目錄的名稱 P-02 不同")

    def test_a_principle_without_a_source_fails(self):
        self.principle("P-06", P6.replace("sources: [D-002]", "sources: []"))
        self.assert_fails("sources 至少一個出處")

    def test_sources_must_exist(self):
        self.principle("P-06", P6.replace("[D-002]", "[D-009]"))
        self.assert_fails("出處 D-009 不存在")
        self.principle("P-06", P6.replace("[D-002]", "[E-07]"))
        self.assert_fails("出處 E-07 不存在")

    def test_a_said_source_needs_words_and_a_date(self):
        self.principle("P-02", P2.replace("date: 2026-12-30 }", "date: 上星期 }"))
        self.assert_fails("看不懂")
        self.principle("P-02", P2.replace("said: 要有原則當指導", "said: ''"))
        self.assert_fails("看不懂")

    def test_escape_sources_are_reported_when_not_checked(self):
        code, out = self.check(escapes=False)
        self.assertEqual(code, 0, out)
        self.assertIn("E- 開頭的出處沒有核對", out)

    def test_both_kinds_of_examples_are_required(self):
        self.write("law/principles/P-07/principle.yaml", P2.replace("P-02", "P-07"))
        self.write("law/principles/P-07/good/mock.html", "x\n")
        self.write("docs/mock.md", DOC.replace("| P-02 工具列固定 | 照做 | 圖 1 |", "| P-02 x | 照做 | 圖 1 |\n| P-07 x | 照做 | 圖 2 |"))
        self.assert_fails("bad/ 要有至少一個不合格的例子")
        self.write("law/principles/P-07/bad/.keep/x", "")  # 空檔也算一個檔案；只有空目錄才不算
        os.remove(os.path.join(self.repo, "law/principles/P-07/good/mock.html"))
        self.assert_fails("good/ 要有至少一個合格的例子")

    def test_a_path_example_must_exist(self):
        os.remove(os.path.join(self.repo, "app/routes/good.py"))
        self.assert_fails("例子 app/routes/good.py 不存在")

    def test_a_known_violation_cannot_be_the_template(self):
        self.write("law/rules/known-violations.txt", "# 說明\nR-02  app/routes/good.py\n")
        self.assert_fails("例子 app/routes/good.py 登記了已知違規，不可以當範本")

    def test_a_known_violation_split_by_ruling_cannot_be_the_template(self):
        self.write("law/rules/known-violations.d/D-070.txt", "R-02  app/routes/good.py\n")
        self.assert_fails("例子 app/routes/good.py 登記了已知違規，不可以當範本")

    def test_principle_and_rule_must_point_at_each_other(self):
        self.principle("P-06", P6.replace("rules: [R-02]\n", ""))
        self.assert_fails("規則 R-02 的出處寫了 P-06，這裡的 rules 沒有列它")
        self.principle("P-06", P6)
        self.write("law/rules/R-02/rule.yaml", RULE.replace("[P-06]", "[D-002]"))
        self.assert_fails("規則 R-02 的出處沒有寫 P-06")
        self.principle("P-06", P6.replace("[R-02]", "[R-05]"))
        self.assert_fails("對應的規則 R-05 不存在")

    def test_a_rule_citing_a_missing_principle_fails(self):
        self.write("law/rules/R-03/rule.yaml", RULE.replace("R-02", "R-03").replace("P-06", "P-11"))
        self.assert_fails("規則 R-03 的出處 P-11 不是現有的原則")

    def test_the_table_must_list_every_principle_in_scope(self):
        self.write("docs/mock.md", DOC.replace("適用範圍：畫面", "適用範圍：畫面、架構"))
        self.assert_fails("漏了 P-06 分層")

    def test_a_principle_out_of_scope_is_not_required(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertNotIn("漏了", out)

    def test_a_document_older_than_the_principle_is_not_asked_for_it(self):
        self.write("docs/mock.md", DOC.replace("對照日期：2026-12-30", "對照日期：2026-12-29").replace("| P-02 工具列固定 | 照做 | 圖 1 |\n", ""))
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_the_result_must_be_one_of_three_and_explained(self):
        self.write("docs/mock.md", DOC.replace("| 照做 | 圖 1 |", "| 大致照做 | 圖 1 |"))
        self.assert_fails("P-02 的結果要寫 照做、不照做、不適用 其中一個")
        self.write("docs/mock.md", DOC.replace("| 照做 | 圖 1 |", "| 不照做 |  |"))
        self.assert_fails("P-02 寫了「不照做」，說明不可以空白")
        self.write("docs/mock.md", DOC.replace("| 照做 | 圖 1 |", "| 不適用 | 這一頁沒有清單 |"))
        self.assertEqual(self.check()[0], 0)

    def test_unknown_and_repeated_rows(self):
        self.write("docs/mock.md", DOC.replace("| P-02 工具列固定 | 照做 | 圖 1 |", "| P-02 a | 照做 | 圖 1 |\n| P-02 a | 照做 | 圖 1 |\n| P-08 b | 照做 | 圖 2 |"))
        self.assert_fails("P-02 列了兩次")
        self.assert_fails("P-08 不是現有的原則")

    def test_scope_and_date_lines_are_required(self):
        self.write("docs/mock.md", DOC.replace("適用範圍：畫面\n", ""))
        self.assert_fails("沒有寫「適用範圍：」")
        self.write("docs/mock.md", DOC.replace("對照日期：2026-12-30\n", ""))
        self.assert_fails("沒有寫「對照日期：」")
        self.write("docs/mock.md", DOC.replace("適用範圍：畫面", "適用範圍：畫靣"))
        self.assert_fails("適用範圍「畫靣」沒有任何原則用到")

    def test_a_broken_principle_cannot_be_ticked_off(self):
        self.principle("P-02", P2.replace("title: 工具列固定\n", ""))
        self.assert_fails("P-02 不是現有的原則")

    def test_documents_without_the_heading_are_ignored(self):
        self.write("docs/other.md", "# 別的\n\n| P-99 | 照做 | x |\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("有原則對照表的文件：1 份", out)

    def test_folders_that_are_not_principles_fail(self):
        self.write("law/principles/draft/principle.yaml", P2)
        self.assert_fails("目錄的名稱要是原則的編號")

    def test_missing_folders_cannot_be_evaluated(self):
        code, out = self.check("--principles", "law/none")
        self.assertEqual(code, 2, out)
        code, out = self.check("--docs", "nowhere")
        self.assertEqual(code, 2, out)



CATALOG = """directions:
  - { id: G-01, title: 來源不混用 }
  - { id: G-02, title: 操作區不能跑掉 }
  - { id: G-06, title: 分層 }
"""
ANSWERS = """directions:
  G-01: { decline: 這個專案只有一個來源, decision: D-001 }
  G-02: { adopt: [P-02] }
  G-06: { adopt: [P-06, R-02] }
"""


class DirectionsTest(PrincipleCheckTest):
    def setUp(self):
        super().setUp()
        self.write("harness-core/directions.yaml", CATALOG)
        self.write("law/principles/directions.yaml", ANSWERS)
        self.principle("P-02", P2 + "from: [G-02]\n")
        self.principle("P-06", P6 + "from: [G-06]\n")

    def test_every_direction_answered_passes(self):
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("方向：3 個", out)
        self.assertIn("G-01 來源不混用：不採用（D-001）這個專案只有一個來源", out)
        self.assertIn("G-06 分層：採用 P-06、R-02", out)
        self.assertNotIn("方向沒有核對", out)

    def test_a_direction_without_an_answer_fails(self):
        self.write("law/principles/directions.yaml", ANSWERS.replace("  G-02: { adopt: [P-02] }\n", ""))
        self.principle("P-02", P2)
        self.assert_fails("G-02 操作區不能跑掉：沒有答案")

    def test_a_new_direction_in_harness_must_be_answered(self):
        self.write("harness-core/directions.yaml", CATALOG + "  - { id: G-11, title: 新的方向 }\n")
        self.assert_fails("G-11 新的方向：沒有答案")

    def test_no_answers_file_fails(self):
        os.remove(os.path.join(self.repo, "law/principles/directions.yaml"))
        self.assert_fails("沒有 law/principles/directions.yaml")

    def test_adopting_something_that_does_not_exist_fails(self):
        self.write("law/principles/directions.yaml", ANSWERS.replace("[P-06, R-02]", "[P-06, R-09]"))
        self.assert_fails("G-06 採用的 R-09 不存在")
        self.write("law/principles/directions.yaml", ANSWERS.replace("[P-02]", "[P-09]"))
        self.assert_fails("G-02 採用的 P-09 不存在")

    def test_principle_and_answer_must_point_at_each_other(self):
        self.principle("P-02", P2)
        self.assert_fails("P-02 沒有寫 from: G-02")
        self.principle("P-02", P2 + "from: [G-02, G-06]\n")
        self.assert_fails("P-02 寫了來自 G-06，law/principles/directions.yaml 的 G-06 沒有列它")

    def test_declining_needs_a_reason_and_a_ruling(self):
        self.write("law/principles/directions.yaml", ANSWERS.replace("{ decline: 這個專案只有一個來源, decision: D-001 }", "{ decline: 這個專案只有一個來源 }"))
        self.assert_fails("G-01 不採用要寫理由與裁決")
        self.write("law/principles/directions.yaml", ANSWERS.replace("decline: 這個專案只有一個來源", "decline: ''"))
        self.assert_fails("G-01 不採用要寫理由與裁決")
        self.write("law/principles/directions.yaml", ANSWERS.replace("D-001", "D-099"))
        self.assert_fails("G-01 的裁決 D-099 不存在")

    def test_answers_must_be_one_or_the_other(self):
        self.write("law/principles/directions.yaml", ANSWERS.replace("{ adopt: [P-02] }", "{ adopt: [P-02], decline: 也不要, decision: D-001 }"))
        self.assert_fails("G-02 的答案看不懂")
        self.write("law/principles/directions.yaml", ANSWERS.replace("{ adopt: [P-02] }", "{ adopt: [工具列] }"))
        self.assert_fails("G-02 的 adopt 是原則或規則編號的清單")

    def test_unknown_directions_fail(self):
        self.write("law/principles/directions.yaml", ANSWERS + "  G-42: { adopt: [P-02] }\n")
        self.assert_fails("G-42 不是現有的方向")
        self.principle("P-02", P2 + "from: [G-02, G-77]\n")
        self.assert_fails("P-02 寫了來自 G-77，它不是現有的方向")

    def test_from_must_be_direction_ids(self):
        self.principle("P-02", P2 + "from: 分層\n")
        self.assert_fails("from 是方向編號的清單")

    def test_a_broken_catalog_cannot_be_evaluated(self):
        self.write("harness-core/directions.yaml", "directions: []\n")
        self.assertEqual(self.check()[0], 2)
        self.write("harness-core/directions.yaml", CATALOG + "  - { id: G-01, title: 重複 }\n")
        self.assertEqual(self.check()[0], 2)

    def test_the_real_catalog_is_well_formed(self):
        real = os.path.join(HERE, "..", "directions.yaml")
        found = principle_check.load_directions(real)
        self.assertGreaterEqual(len(found), 10)
        self.assertEqual([key for key, _ in found], ["G-%02d" % n for n in range(1, len(found) + 1)])


if __name__ == "__main__":
    unittest.main()
