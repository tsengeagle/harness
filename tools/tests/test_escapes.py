"""escapes.py：漏網紀錄的格式檢查。"""
import contextlib
import io
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import escapes  # noqa: E402

GOOD = """escapes:
  - id: E-01
    found: 2026-12-20
    what: 每日排程卡住
    found_by: 負責人看畫面發現
    why_missed: 還沒查
  - id: E-02
    found: 2026-12-01
    what: 手冊沒有發布
    found_by: 使用者回報
    why_missed: 部署之後沒有檢查
    fix: 補發布
    responses:
      - { kind: check, what: 部署後檢查線上的手冊, status: done, decision: D-002 }
      - { kind: not_checked, what: 舊版不補, status: done, decision: D-001, watched_by: 負責人 }
"""
LOG = "# 裁決\n\n## D-001 甲\n\n### D-002 乙\n"


class EscapesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.write("law/decision-log.md", LOG)

    def write(self, rel, text):
        path = os.path.join(self.folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return path

    def run_tool(self, text, *extra, logs=("law/decision-log.md",)):
        args = ["--file", self.write("docs/escapes.yaml", text), "--today", "2026-12-29", *extra]
        for log in logs:
            name, _, rel = log.rpartition("=")
            args += ["--decision-log", (name + "=" if name else "") + os.path.join(self.folder, rel)]
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = escapes.main(args)
        return code, printed.getvalue()

    def assert_problem(self, old, new, expected, **options):
        self.assertIn(old, GOOD)
        code, report = self.run_tool(GOOD.replace(old, new), **options)
        self.assertEqual(code, 1, report)
        self.assertIn(expected, report)

    def test_good_file_passes_and_lists_what_is_waiting(self):
        code, report = self.run_tool(GOOD)
        self.assertEqual(code, 0, report)
        self.assertIn("漏網紀錄：2 筆，還沒回應 1 筆，問題 0 個", report)
        self.assertIn("[還沒回應] E-01：已經 9 天，沒有回應", report)
        self.assertNotIn("E-02：已經", report)

    def test_an_open_response_keeps_the_entry_waiting(self):
        code, report = self.run_tool(GOOD.replace("status: done, decision: D-002", "status: open"))
        self.assertEqual(code, 0, report)
        self.assertIn("[還沒回應] E-02：已經 28 天，2 個回應裡 1 個還沒回應", report)

    def test_what_is_wrong(self):
        for old, new, expected in (
                ("  - id: E-02", "  - id: E-01", "E-01：編號重複"),
                ("  - id: E-02", "  - id: X-2", "X-2：id 要是 E- 加數字"),
                ("    why_missed: 還沒查\n", "", "E-01：要有 why_missed；不知道就寫「還沒查」"),
                ("    why_missed: 還沒查\n", "    why_missed: ''\n", "E-01：要有 why_missed"),
                ("    what: 每日排程卡住\n", "", "E-01：要有 what"),
                ("    found_by: 負責人看畫面發現\n", "", "E-01：要有 found_by"),
                ("    found: 2026-12-20\n", "    found: 上週\n", "E-01：found 要是日期"),
                ("    found: 2026-12-20\n", "", "E-01：found 要是日期"),
                ("    found: 2026-12-20\n", "    found: 2027-01-05\n", "E-01：found 是未來的日期"),
                ("    fix: 補發布\n", "    fixx: 補發布\n", "E-02：不認得的欄位 fixx"),
                ("kind: check", "kind: detector", "E-02 的第 1 個回應：kind 要是 check、law、not_checked 其中一個"),
                ("status: done, decision: D-002", "status: finished, decision: D-002", "status 要是 done、open 其中一個"),
                ("status: done, decision: D-002", "status: done", "E-02 的第 1 個回應：已回應的要有 decision"),
                ("decision: D-002", "decision: D-999", "E-02 的第 1 個回應：裁決 D-999 不在裁決紀錄"),
                ("decision: D-002", "decision: 12", "decision 要是裁決編號"),
                ("what: 部署後檢查線上的手冊, ", "", "E-02 的第 1 個回應：要有 what"),
                (", watched_by: 負責人", "", "E-02 的第 2 個回應：決定不檢查的，要用 watched_by 寫明改由誰看"),
                ("decision: D-002 }", "decision: D-002, who: me }", "不認得的欄位 who"),
                ("escapes:", "escaped:", "最上層要有 escapes"),
        ):
            with self.subTest(new):
                self.assert_problem(old, new, expected)

    def test_rulings_in_a_folder_count(self):
        """一筆裁決一個檔案：--decision-log 可以用逗號接上裁決的目錄。"""
        moved = GOOD.replace("decision: D-002 }", "decision: D-009 }")
        self.assertIn("D-009", self.run_tool(moved)[1])
        self.write("law/decisions/D-009.md", "## D-009 目錄裡的\n")
        self.write("law/decisions/README.md", "## D-010 不是裁決檔\n")
        both = os.path.join(self.folder, "law/decision-log.md") + "," + os.path.join(self.folder, "law/decisions")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = escapes.main(["--file", self.write("docs/escapes.yaml", moved), "--today", "2026-12-29",
                                 "--decision-log", both])
        self.assertEqual(code, 0, printed.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            escapes.main(["--file", self.write("docs/escapes.yaml", moved.replace("D-009", "D-010")),
                          "--today", "2026-12-29", "--decision-log", "backend=" + both])
        self.assertIn("D-010", out.getvalue())

    def test_several_decision_logs_need_a_name_on_each_response(self):
        self.write("front/decision-log.md", "## D-002 丙\n")
        logs = ("backend=law/decision-log.md", "frontend=front/decision-log.md")
        self.assert_problem("decision: D-002 }", "decision: D-002 }", "有好幾份裁決紀錄，要用 log 寫是哪一份", logs=logs)
        named = GOOD.replace("decision: D-002 }", "decision: D-002, log: frontend }") \
                    .replace("decision: D-001,", "decision: D-001, log: backend,")
        code, report = self.run_tool(named, logs=logs)
        self.assertEqual(code, 0, report)
        code, report = self.run_tool(named.replace("D-001, log: backend", "D-001, log: frontend"), logs=logs)
        self.assertIn("裁決 D-001 不在裁決紀錄 frontend", report)
        code, report = self.run_tool(named.replace("log: backend", "log: root"), logs=logs)
        self.assertIn("沒有名稱是 root 的裁決紀錄", report)

    def test_without_a_decision_log_it_says_decisions_were_not_checked(self):
        code, report = self.run_tool(GOOD.replace("D-002", "D-999"), logs=())
        self.assertEqual(code, 0, report)
        self.assertIn("沒有給 --decision-log，裁決存不存在沒有核對", report)

    def test_what_cannot_be_evaluated(self):
        code, report = self.run_tool("escapes: [\n")
        self.assertEqual(code, 2, report)
        self.assertIn("不是合法的 YAML", report)
        code, report = self.run_tool(GOOD, logs=("law/missing.md",))
        self.assertEqual(code, 2, report)
        self.assertIn("找不到裁決紀錄", report)

    def test_table(self):
        code, report = self.run_tool(GOOD, "--table")
        self.assertEqual(code, 0, report)
        self.assertIn("| E-01 | 2026-12-20 | 每日排程卡住 | 負責人看畫面發現 | 還沒查 |  | 還沒有回應 |", report)
        self.assertIn("補上檢查（已回應，D-002）：部署後檢查線上的手冊<br>"
                      "決定不檢查（已回應，D-001）：舊版不補，改由 負責人 看", report)

    def test_a_whole_file_with_every_kind_of_response(self):
        """虛構的圖書館系統，4 筆：三種回應、已回應與還沒回應的都有。"""
        sample = os.path.join(HERE, "fixtures", "escapes", "library.yaml")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = escapes.main(["--file", sample, "--today", "2026-12-29"])
        report = printed.getvalue()
        self.assertEqual(code, 0, report)
        self.assertIn("漏網紀錄：4 筆，還沒回應 2 筆，問題 0 個", report)
        for name in ("E-02", "E-03"):
            self.assertIn("[還沒回應] %s：" % name, report)


if __name__ == "__main__":
    unittest.main()
