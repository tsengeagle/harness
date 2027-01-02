"""API 文件：從規格產生 OpenAPI 與網頁，例子取自執行範例時錄下來的請求與回應。用範例專案。"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import apidoc  # noqa: E402
import spec_runner as r  # noqa: E402

LIBRARY = os.path.normpath(os.path.join(HERE, "..", "..", "examples", "library"))


def inside(*parts):
    """測試用的內部位址。拼出來的：這個目錄的原始碼不可以直接寫位址。"""
    return ".".join(str(part) for part in parts)


def record_library(specs_dir):
    """照範例專案有 API 的接法執行全部範例，回傳錄到的 Recorder。"""
    adapters = r.load_adapters(os.path.join(LIBRARY, "acceptance", "with_api.py"))
    recorder, r.RECORDER = r.Recorder(), None
    r.RECORDER = recorder
    try:
        for _, spec, example in r.example_cases(specs_dir):
            r.run_example(spec, example, adapters)
    finally:
        r.RECORDER = None
    return recorder


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        shutil.copytree(os.path.join(LIBRARY, "specs"), os.path.join(self.repo, "specs"))
        self.recorded = os.path.join(self.repo, "recorded.json")
        self.recorder = record_library(os.path.join(self.repo, "specs"))
        self.recorder.dump(self.recorded)

    def write(self, rel, text):
        path = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        return path

    def entries(self):
        with open(self.recorded, encoding="utf-8") as handle:
            return json.load(handle)["recorded"]

    def rewrite(self, change):
        entries = self.entries()
        change(entries)
        self.write("recorded.json", json.dumps({"recorded": entries}, ensure_ascii=False))

    def build(self, **options):
        files, problems, self.hidden = apidoc.build(self.repo, recorded_path=options.pop("recorded", self.recorded),
                                                    title="圖書館 API", **options)
        return files, problems

    def command(self, *args):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = apidoc.main(["--repo", self.repo, *args])
        return code, printed.getvalue()


class RecorderTest(Case):
    def test_every_outcome_of_every_endpoint_is_recorded_once(self):
        found = {(item["usecase"], item["outcome"]) for item in self.entries()}
        self.assertEqual(found, {
            ("BorrowBook", "SUCCESS"), ("BorrowBook", "ROLE_DENIED"), ("BorrowBook", "BOOK_ALREADY_BORROWED"),
            ("ReturnBook", "SUCCESS"), ("ReturnBook", "ROLE_DENIED"), ("ReturnBook", "LOAN_NOT_FOUND"),
            ("ReturnBook", "NOT_BORROWER"), ("GetLoan", "SUCCESS"), ("GetLoan", "LOAN_NOT_FOUND")})
        self.assertEqual(len(self.entries()), 9)

    def test_the_step_under_test_is_preferred_and_the_example_is_named(self):
        borrow = self.recorder.found[("loan", "BorrowBook", "SUCCESS")]
        self.assertEqual((borrow["rank"], borrow["example"]), (0, "loan/borrow"))
        self.assertEqual(borrow["request"], {"method": "POST", "url": "/api/loans", "headers": ["X-Roles", "X-User"],
                                             "body": {"bookId": "book-1"}})
        self.assertEqual(borrow["response"]["status"], 201)
        # GetLoan 成功只出現在觀察的步驟：照樣留下來，但是排在後面
        self.assertEqual(self.recorder.found[("loan", "GetLoan", "SUCCESS")]["rank"], 1)

    def test_header_values_are_never_written(self):
        with open(self.recorded, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('"X-User"', text)
        self.assertNotIn("READER", text)        # X-Roles 的值

    def test_a_later_step_under_test_replaces_an_earlier_setup_step(self):
        recorder = r.Recorder()
        answer = r.http_response(200, {"Content-Type": "application/json"}, b'{"data": 1}')
        recorder.example, recorder.phase = "loan/first", "given"
        recorder.add("loan", "GetLoan", r.success(), "GET", "/a", {}, None, None, None, None, answer)
        recorder.example, recorder.phase = "loan/second", "when"
        recorder.add("loan", "GetLoan", r.success(), "GET", "/b", {}, None, None, None, None, answer)
        recorder.example, recorder.phase = "loan/third", "when"
        recorder.add("loan", "GetLoan", r.success(), "GET", "/c", {}, None, None, None, None, answer)
        self.assertEqual(recorder.found[("loan", "GetLoan", "SUCCESS")]["request"]["url"], "/b")

    def test_files_and_huge_answers_keep_no_content(self):
        recorder = r.Recorder()
        recorder.add("loan", "GetLoan", r.success(), "GET", "/a", {}, None, None, None, None,
                     r.http_response(200, {"Content-Type": "text/csv; charset=utf-8"}, b"a,b\n1,2\n"))
        self.assertEqual(recorder.found[("loan", "GetLoan", "SUCCESS")]["response"],
                         {"status": 200, "content_type": "text/csv", "file": 8})
        recorder = r.Recorder()
        recorder.add("loan", "GetLoan", r.success(), "GET", "/a", {}, None, None, None, None,
                     r.http_response(200, {}, b"[" + b"1," * r.Recorder.LIMIT + b"1]"))
        self.assertIn("too_large", recorder.found[("loan", "GetLoan", "SUCCESS")]["response"])

    def test_a_rejection_without_a_known_code_is_not_recorded(self):
        recorder = r.Recorder()
        recorder.add("loan", "GetLoan", r.rejected([], "不知道", 500), "GET", "/a", {}, None, None, None, None,
                     r.http_response(500, {}, b"{}"))
        self.assertEqual(recorder.found, {})


class OpenApiTest(Case):
    def test_paths_inputs_and_answers_come_from_the_specs(self):
        files, problems = self.build()
        self.assertEqual(problems, [])
        document = json.loads(files["openapi.json"])
        self.assertEqual(document["openapi"], "3.1.0")
        self.assertEqual(sorted(document["paths"]), ["/api/loans", "/api/loans/{loanId}", "/api/loans/{loanId}/return"])
        borrow = document["paths"]["/api/loans"]["post"]
        self.assertEqual((borrow["summary"], borrow["x-roles"], borrow["tags"]), ("讀者借一本書", ["READER"], ["loan"]))
        self.assertEqual(sorted(borrow["responses"]), ["201", "401", "403", "409"])
        self.assertEqual(borrow["requestBody"]["content"]["application/json"]["schema"]["required"], ["bookId"])
        self.assertNotIn("x-input-place-unknown", borrow)
        created = borrow["responses"]["201"]["content"]["application/json"]
        self.assertEqual(created["schema"]["properties"]["data"]["properties"]["loanId"], {"type": "string"})
        self.assertEqual(created["example"]["data"]["loanId"], "loan-1")
        self.assertIn("BOOK_ALREADY_BORROWED：這本書有 BORROWED 的借閱（LN-BOR-01）", borrow["responses"]["409"]["description"])
        get = document["paths"]["/api/loans/{loanId}"]["get"]
        self.assertEqual(get["parameters"][0]["in"], "path")
        status = get["responses"]["200"]["content"]["application/json"]["schema"]["properties"]["data"]["properties"]["status"]
        self.assertEqual(status, {"type": "string", "enum": ["BORROWED", "RETURNED"]})

    def test_a_shape_that_cannot_be_read_is_a_problem(self):
        self.write("specs/loan/http.yaml", "spec_version: 2\nkind: http\nendpoints:\n"
                   "  - { usecase: GetLoan, method: GET, path: \"/loans/{loanId}\", success: { status: 200, data: { a: enum Gone, b: wat } } }\n")
        _, problems = self.build()
        self.assertEqual(problems, ["loan GetLoan.a：找不到列舉 Gone", "loan GetLoan.b：不認得的形狀 wat"])

    def test_an_endpoint_without_its_usecase_is_a_problem(self):
        self.write("specs/loan/http.yaml", "spec_version: 2\nkind: http\nendpoints:\n"
                   "  - { usecase: Nothing, method: GET, path: /x, success: { status: 200, data: 'null' } }\n")
        _, problems = self.build()
        self.assertEqual(problems, ["loan/http.yaml Nothing：usecases.yaml 沒有這個操作"])


class PageTest(Case):
    def test_one_page_per_folder_with_everything_the_caller_needs(self):
        files, _ = self.build()
        self.assertEqual(sorted(files), ["index.html", "loan.html", "openapi.json"])
        page = files["loan.html"]
        for text in ("讀者借一本書", "<span class=\"verb POST\">POST</span>/api/loans", "角色：<code>READER</code>",
                     "<code>bookId</code></td><td>內容</td><td>識別碼</td><td class=\"w\">是</td>",
                     "<code>loanId</code></td><td>路徑</td>",
                     "<code>409</code></td><td><code>BOOK_ALREADY_BORROWED</code></td><td>這本書有 BORROWED 的借閱</td>",
                     "<td class=\"w\">LN-BOR-01</td>", "<code>401</code></td><td><code>UNAUTHORIZED</code>", "LoanStatus：BORROWED、RETURNED",
                     "範例 loan/borrow_taken_book", "POST /api/loans\nX-Roles: &lt;…&gt;"):
            self.assertIn(text, page)
        self.assertIn("有規格的端點 3 個，還沒有規格的路由 0 條", files["index.html"])
        self.assertIn("<a href=\"loan.html\">借閱</a>", files["index.html"])

    def test_an_error_without_a_recorded_example_is_marked(self):
        self.rewrite(lambda entries: entries[:] if entries.__delitem__(
            [index for index, item in enumerate(entries) if item["outcome"] == "NOT_BORROWER"][0]) else None)
        files, problems = self.build()
        self.assertEqual(problems, [])
        self.assertIn("<p class=\"missing\">沒有錄到範例的錯誤：UNAUTHORIZED、NOT_BORROWER</p>", files["loan.html"])

    def test_a_shared_check_borrows_the_example_of_another_endpoint(self):
        """沒有登入、共用的前置檢查：範例只驗一個端點時，其他端點借它的例子，並寫明出處。規則自己的錯誤不借。"""
        def only_one(entries):
            entries[:] = [item for item in entries if (item["usecase"], item["outcome"]) != ("ReturnBook", "ROLE_DENIED")]
        self.rewrite(only_one)
        files, _ = self.build()
        self.assertIn("這個端點沒有自己的範例；這是共用的檢查，例子取自 loan 的 BorrowBook（範例 loan/borrow_by_librarian）", files["loan.html"])
        self.assertNotIn("沒有錄到範例的錯誤：UNAUTHORIZED、ROLE_DENIED", files["loan.html"])

    def test_where_an_input_goes_is_read_from_every_request(self):
        """成功的那一筆沒有帶的輸入，別的請求帶過就看得出放在哪裡。"""
        recorder = r.Recorder()
        answer = r.http_response(200, {}, b"{}")
        recorder.add("loan", "GetLoan", r.success(), "GET", "/a", {}, None, None, None, None, answer)
        recorder.add("loan", "GetLoan", r.rejected(["X"]), "GET", "/a", {}, {"page": "2"}, None, None, None, answer)
        recorder.add("loan", "BorrowBook", r.success(), "POST", "/b", {}, None, {"bookId": "b"}, None, None, answer)
        recorder.add("loan", "BorrowBook", r.success(), "POST", "/b", {}, None, None, None, {"file": 1}, answer)
        self.assertEqual(recorder.places, {("loan", "GetLoan"): {"page": "query"}, ("loan", "BorrowBook"): {"bookId": "body", "file": "form"}})
        recorder.dump(self.recorded)
        loaded = apidoc.load_recorded(self.recorded)
        self.assertEqual(loaded[("loan", "GetLoan", None)], {"page": "query"})

    def test_without_a_recording_the_pages_say_what_is_missing(self):
        files, problems = self.build(recorded=None)
        self.assertEqual(problems, [])
        self.assertIn("這一版沒有錄下來的請求與回應", files["index.html"])
        self.assertIn("<p class=\"missing\">成功：沒有錄到範例。</p>", files["loan.html"])
        self.assertIn("<code>bookId</code></td><td><span class=\"note\">規格沒有寫，也沒有錄到</span>", files["loan.html"])
        document = json.loads(files["openapi.json"])
        self.assertEqual(document["paths"]["/api/loans"]["post"]["x-input-place-unknown"], ["bookId"])

    def test_long_lists_in_examples_are_cut(self):
        self.assertEqual(apidoc.shorten({"a": [1, 2, 3, 4], "b": "x" * 400})["a"], [1, 2, "…其餘 2 筆省略"])
        self.assertTrue(apidoc.shorten("x" * 400).endswith("…（省略 100 個字）"))

    def test_a_token_or_an_inside_address_in_a_recording_is_masked(self):
        def leak(entries):
            entries[0]["response"]["body"] = {"token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.abc", "host": "http" + "://" + inside(10, 1, 2, 3) + ":8080/x"}
            entries[0]["request"]["body"] = {"note": "%s 與 %s" % (inside(192, 168, 1, 9), inside(172, 20, 0, 1))}
        self.rewrite(leak)
        files, problems = self.build()
        self.assertEqual(problems, [])
        self.assertEqual(self.hidden, {"看起來是登入的憑證（JWT）": 1, "內部的位址": 3})
        text = "".join(files.values())
        for gone in ("eyJhbGci", inside(10, 1, 2, 3), inside(192, 168, 1, 9), inside(172, 20, 0, 1)):
            self.assertNotIn(gone, text)
        self.assertIn("&lt;憑證&gt;", files["loan.html"])
        self.assertIn("//&lt;內部的位址&gt;:8080/x", files["loan.html"])

    def test_the_same_thing_written_in_the_specs_is_a_problem(self):
        path = os.path.join(self.repo, "specs", "loan", "usecases.yaml")
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        self.write("specs/loan/usecases.yaml", text.replace("summary: 讀者借一本書", "summary: 讀者到 %s 借一本書" % inside(10, 9, 8, 7)))
        _, problems = self.build()
        self.assertEqual(len(problems), 2, problems)       # 網頁與 openapi.json
        self.assertIn("有內部的位址（%s…），不可以放進文件。它寫在規格裡，請改規格" % inside(10, 9, 8, 7), problems[0])

    def test_a_huge_request_keeps_no_content(self):
        recorder = r.Recorder()
        recorder.add("loan", "BorrowBook", r.success(), "POST", "/a", {}, None, None, "x" * 30000, None,
                     r.http_response(200, {}, b"{}"))
        request = recorder.found[("loan", "BorrowBook", "SUCCESS")]["request"]
        self.assertEqual((request.get("too_large"), "raw" in request), (30000, False))


class RoutesTest(Case):
    ROUTES = [("POST", "/api/loans"), ("POST", "/api/loans/<loan_id>/return"), ("GET", "/api/loans/<int:loan_id>/")]

    def check(self, routes, unspecified=()):
        return apidoc.check_routes(routes, apidoc.Specs(self.repo), list(unspecified))

    def test_names_of_path_parameters_and_a_trailing_slash_do_not_matter(self):
        self.assertEqual(self.check(self.ROUTES), [])

    def test_a_new_route_needs_a_spec_or_a_place_on_the_list(self):
        routes = self.ROUTES + [("GET", "/api/health")]
        self.assertEqual(self.check(routes), ["GET /api/health：程式有這條路由，規格沒有。新的路由要有規格（http.yaml）"])
        self.assertEqual(self.check(routes, [("GET", "/api/health")]), [])

    def test_the_list_only_holds_routes_that_exist_and_have_no_spec(self):
        self.assertEqual(self.check(self.ROUTES, [("GET", "/api/gone"), ("POST", "/api/loans")]), [
            "POST /api/loans：已經有規格了（loan/http.yaml BorrowBook），請從還沒有規格的登記刪掉",
            "GET /api/gone：程式已經沒有這條路由，請從還沒有規格的登記刪掉"])

    def test_an_endpoint_in_the_spec_must_exist(self):
        self.assertEqual(self.check(self.ROUTES[:2]), ["GET /api/loans/{}：規格寫了這個端點（loan/http.yaml GetLoan），程式沒有"])

    def test_the_list_is_shown_at_the_end_and_in_openapi(self):
        listed = self.write("specs/unspecified-routes.txt", "# 還沒有規格\nGET /api/health\nPOST /api/notify/<name>\n")
        files, problems = self.build(unspecified_path=listed)
        self.assertEqual(problems, [])
        self.assertIn("有規格的端點 3 個，還沒有規格的路由 2 條", files["index.html"])
        self.assertIn("<td class=\"n\"><code>POST</code></td><td><code>/api/notify/&lt;name&gt;</code></td>", files["index.html"])
        document = json.loads(files["openapi.json"])
        self.assertTrue(document["paths"]["/api/notify/{name}"]["post"]["x-unspecified"])


class CommandTest(Case):
    def test_it_writes_the_files(self):
        out = os.path.join(self.repo, "out")
        code, printed = self.command("--out", out, "--recorded", self.recorded)
        self.assertEqual(code, 0, printed)
        self.assertEqual(sorted(os.listdir(out)), ["index.html", "loan.html", "openapi.json"])
        self.assertIn("結果：通過", printed)

    def test_check_writes_nothing(self):
        code, printed = self.command("--check")
        self.assertEqual(code, 0, printed)
        self.assertIn("只檢查，沒有寫出", printed)
        self.assertFalse(os.path.exists(os.path.join(self.repo, "out")))

    def test_routes_that_do_not_match_fail(self):
        routes = self.write("routes.txt", "POST /api/loans\nGET /api/health\n")
        code, printed = self.command("--check", "--routes", routes)
        self.assertEqual(code, 1)
        self.assertIn("[問題] GET /api/health：程式有這條路由，規格沒有", printed)
        self.assertIn("結果：未通過（3 個問題）", printed)

    def test_what_cannot_be_read_is_not_a_pass(self):
        for args, text in ((["--out", "x", "--routes", self.write("bad.txt", "loans\n")], "要寫成「GET /路徑」"),
                           ([], "要給 --out，或用 --check")):
            code, printed = self.command(*args)
            self.assertEqual(code, 2, printed)
            self.assertIn(text, printed)
        os.remove(os.path.join(self.repo, "specs", "http-common.yaml"))
        code, printed = self.command("--check")
        self.assertEqual(code, 2)
        self.assertIn("找不到 specs/http-common.yaml", printed)


if __name__ == "__main__":
    unittest.main()
