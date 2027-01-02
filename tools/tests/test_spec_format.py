"""規格格式說明（harness-core/SPEC-FORMAT.md）與範例，要和檢查程式一致。

執行：python -m unittest discover -s tools/tests（需要 PyYAML）
"""
import contextlib
import io
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "harness-core"))
import spec_lint  # noqa: E402

EXAMPLE = os.path.join(ROOT, "examples", "library")
MODEL, USECASES, EXAMPLES, HTTP = ("loan/%s.yaml" % name for name in ("model", "usecases", "examples", "http"))
PROFILE = "spec-profile.yaml"

# (名稱, 檔案, 原本的文字, 改成, 結束代碼, 報告裡要出現的文字)。原本的文字只換第一個
BROKEN = [
    ("不認得的欄位", MODEL, "term: 借閱", "terms: 借閱", 1, "terms"),
    ("on 是布林", MODEL, "term: 借閱", "term: 借閱\non: x", 1, "布林"),
    ("id 不是三段", MODEL, "LN-INV-01", "LN-INV", 1, "LN-INV"),
    ("id 重複", USECASES, "id: LN-RET-01", "id: LN-BOR-01", 1, "LN-BOR-01"),
    ("decided 沒有出處", MODEL, "text: 一本書同時最多一筆 BORROWED 的借閱, status: decided, source: [{ decision: D-001 }]",
     "text: 一本書同時最多一筆 BORROWED 的借閱, status: decided", 1, "source"),
    ("裁決不存在", MODEL, "BORROWED 的借閱, status: decided, source: [{ decision: D-001", "BORROWED 的借閱, status: decided, source: [{ decision: D-999", 1, "D-999"),
    ("屬性的裁決不存在", MODEL, "decision: D-001", "decision: D-999", 1, "attributes[bookId]"),
    ("屬性不寫出處", MODEL, "initial: BORROWED, status: decided, source: [{ decision: D-001 }]", "initial: BORROWED", 0, "通過"),
    ("proposed 沒有題號", MODEL, "text: 一本書同時最多一筆 BORROWED 的借閱, status: decided", "text: x, status: proposed", 1, "question"),
    ("錯誤代碼沒有定義", USECASES, "code: NOT_BORROWER, no_change", "code: NOBODY, no_change", 1, "NOBODY"),
    ("錯誤分類不在設定檔", USECASES, "category: not_found", "category: missing", 1, "category 必須是"),
    ("實作詞彙", USECASES, "summary: 看一筆借閱", "summary: 呼叫 LoanService", 1, "LoanService"),
    ("轉移的操作不存在", MODEL, "by: ReturnBook", "by: LoseBook", 1, "LoseBook"),
    ("轉移沒有範例", EXAMPLES, "basis: [LN-TR-01]", "basis: [LN-RET-01]", 1, "LN-TR-01"),
    ("規則沒有範例", EXAMPLES, "basis: [LN-BOR-01, LN-INV-01]", "basis: [LN-BOR-01]", 1, "LN-INV-01"),
    ("被拒絕卻寫了 output", EXAMPLES, "code: BOOK_ALREADY_BORROWED }", "code: BOOK_ALREADY_BORROWED, output: { loanId: x } }", 1, "REJECTED"),
    ("when 不能是 use", EXAMPLES, "when: { run: BorrowBook, as: bob, input: { bookId: book-1 } }", "when: { use: borrowed_by_ann }", 1, "when"),
    ("操作者不存在", EXAMPLES, "as: bob", "as: zoe", 1, "zoe"),
    ("矩陣的值是物件", EXAMPLES, "rows: [[ann], [lib]]", "rows: [[{ a: 1 }], [lib]]", 1, "必須是字串、數字或布林"),
    ("少了造成差別的準備步驟", EXAMPLES, "    given: [{ use: borrowed_by_ann }]\n    when: { run: BorrowBook, as: bob,",
     "    when: { run: BorrowBook, as: lib,", 1, "不可能同時通過"),
    ("時間沒有時區", EXAMPLES, "    basis: [LN-BOR-S1]\n", "    basis: [LN-BOR-S1]\n    clock: { start: \"2026-01-05T09:00:00\" }\n", 1, "時區"),
    ("沒有逐支寫角色不符", EXAMPLES, "when: { run: ReturnBook, as: lib, input: { loanId: \"${loan}\" } }",
     "when: { run: BorrowBook, as: lib, input: { bookId: book-2 } }", 1, "ReturnBook"),
    ("允許的角色沒有成功的範例", EXAMPLES, "      - run: GetLoan\n        as: lib", "      - run: GetLoan\n        as: ann", 1, "LIBRARIAN"),
    ("輸出欄位沒有驗證", EXAMPLES, "reader: ann, ", "", 1, "reader"),
    ("API 的欄位和輸出不同", HTTP, "reader: id", "borrower: id", 1, "borrower"),
    ("缺少必填的設定", PROFILE, "local_time_zone: Asia/Taipei\n", "", 2, "local_time_zone"),
]
NOT_COVERED = "\nnot_covered:\n  - { %s }\n"
APPENDED = [
    ("not_covered 沒有 kind", "item: x, reason: y", "kind"),
    ("note 不能有 rules", "kind: note, rules: [LN-INV-01], item: x, reason: y", "note"),
    ("usecases 只能寫在 unreachable", "kind: gap, usecases: [ReturnBook], item: x, reason: y", "unreachable"),
    ("登記了卻有成功的範例", "kind: unreachable, usecases: [ReturnBook], item: x, reason: y", "ReturnBook"),
]


class SpecFormatTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = os.path.join(folder.name, "library")
        shutil.copytree(EXAMPLE, self.repo)

    def lint(self, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = spec_lint.main(["--repo", self.repo, *extra])
        return code, out.getvalue()

    def edit(self, name, change):
        path = os.path.join(self.repo, "specs", name)
        with open(path, encoding="utf-8") as file:
            text = change(file.read())
        with open(path, "w", encoding="utf-8") as file:
            file.write(text)

    def test_example_passes(self):
        code, out = self.lint()
        self.assertEqual(0, code, out)
        self.assertIn("1 個要擋下", out)

    def test_every_documented_mistake_is_reported(self):
        for name, file, old, new, expected, text in BROKEN:
            with self.subTest(name):
                shutil.rmtree(self.repo)
                shutil.copytree(EXAMPLE, self.repo)

                def change(source):
                    self.assertIn(old, source)
                    return source.replace(old, new, 1)
                self.edit(file, change)
                code, out = self.lint()
                self.assertEqual(expected, code, out)
                self.assertIn(text, out)

    def test_not_covered_rules(self):
        for name, entry, text in APPENDED:
            with self.subTest(name):
                shutil.rmtree(self.repo)
                shutil.copytree(EXAMPLE, self.repo)
                self.edit(EXAMPLES, lambda source: source + NOT_COVERED % entry)
                code, out = self.lint()
                self.assertEqual(1, code, out)
                self.assertIn(text, out)

    def test_a_transition_cannot_be_excused(self):
        self.edit(EXAMPLES, lambda source: source.replace("basis: [LN-TR-01]", "basis: [LN-RET-01]", 1)
                  + NOT_COVERED % "kind: gap, rules: [LN-TR-01], item: x, reason: y")
        self.assertEqual(1, self.lint()[0])

    def test_a_rule_can_be_excused(self):
        self.edit(EXAMPLES, lambda source: source.replace(", LN-INV-01]", "]", 1)
                  + NOT_COVERED % "kind: gap, rules: [LN-INV-01], item: x, reason: y")
        code, out = self.lint()
        self.assertEqual(0, code, out)

    def test_every_field_is_documented(self):
        fields = set()

        def walk(node):
            if isinstance(node, str) or node[0] in ("enum", "profile"):
                return
            if node[0] == "map":
                fields.update(node[1])
                for child in node[1].values():
                    walk(child)
            else:
                walk(node[1])
        for schema in spec_lint.FILE_SCHEMAS_V2.values():
            walk(schema)
        walk(spec_lint.PROFILE_SCHEMA_V2)
        with open(os.path.join(ROOT, "harness-core", "SPEC-FORMAT.md"), encoding="utf-8") as file:
            written = set(re.findall(r"[A-Za-z_]+", file.read()))
        self.assertGreater(len(fields), 50)
        self.assertEqual(set(), fields - written)


if __name__ == "__main__":
    unittest.main()
