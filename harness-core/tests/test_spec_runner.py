"""規格範例的執行器：比對、路徑、時鐘、矩陣、流程、http.yaml 的核對，以及範例專案。"""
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
import spec_runner as r  # noqa: E402

LIBRARY = os.path.normpath(os.path.join(HERE, "..", "..", "examples", "library"))


class Empty:
    enums = {"Color": {"RED", "BLUE"}}

    def enum_values(self, name):
        return self.enums.get(name)


class PiecesTest(unittest.TestCase):
    def test_substitute(self):
        self.assertEqual(r.substitute("${n}", {"n": 3}), 3)
        self.assertEqual(r.substitute("a-${n}", {"n": 3}), "a-3")
        self.assertEqual(r.substitute({"${k}": ["${n}"]}, {"k": "x", "n": [1]}), {"x": [[1]]})
        self.assertEqual(r.substitute("${n}", {}, partial=True), "${n}")
        with self.assertRaises(r.NotExecutable):
            r.substitute("${n}", {})
        with self.assertRaises(r.NotExecutable):
            r.substitute("a-${n}", {})

    def test_paths(self):
        data = {"items": [{"id": 1, "tag": "a"}, {"id": 2, "tag": "b"}], "one": {"x": None}}
        self.assertEqual(r.select(data, "items[*].id"), ([1, 2], True))
        self.assertEqual(r.select(data, "items[tag=b].id"), ([2], True))
        self.assertEqual(r.select(data, "items[id=1].tag"), (["a"], True))
        self.assertEqual(r.select(data, "items[1].id"), ([2], False))
        self.assertEqual(r.select(data, "items[5].id"), ([], False))
        self.assertEqual(r.select(data, "missing.x"), ([], False))
        self.assertEqual(r.select(data, "."), ([data], False))
        self.assertEqual(r.save_value(data, "items[0].id"), 1)
        with self.assertRaises(r.ExampleFailure):
            r.save_value(data, "items[*].id")
        with self.assertRaises(r.ExampleFailure):
            r.save_value(data, "missing")

    def test_matches(self):
        self.assertTrue(r.matches({"a": 1}, {"a": 1, "b": 2}))
        self.assertFalse(r.matches({"a": 1}, {"b": 2}))
        self.assertFalse(r.matches({"a": 1}, {"a": 2}))
        self.assertTrue(r.matches([{"a": 1}, {"a": 2}], [{"a": 2}, {"a": 1}]))
        self.assertFalse(r.matches([{"a": 1}], [{"a": 1}, {"a": 2}]))
        self.assertFalse(r.matches([{"a": 1}, {"a": 1}], [{"a": 1}, {"a": 2}]))
        self.assertTrue(r.matches(None, None))
        self.assertFalse(r.matches(None, 0))
        self.assertFalse(r.matches(1, True))
        self.assertFalse(r.matches("1", 1))
        self.assertTrue(r.matches(1, 1.0))
        self.assertTrue(r.matches("2026-01-05T09:00:00+08:00", "2026-01-05T01:00:00Z"))
        self.assertFalse(r.matches("2026-01-05T09:00:00+08:00", "2026-01-05T09:00:00Z"))

    def test_time(self):
        clock = r.Clock("2026-01-05T09:00:00+08:00")
        clock.now = clock.now + r.parse_duration("P1DT2H3M4S")
        self.assertEqual(clock.now.isoformat(), "2026-01-06T11:03:04+08:00")
        self.assertEqual(clock.utc_naive().isoformat(), "2026-01-06T03:03:04")
        self.assertIsNone(r.parse_instant("2026-01-05 09:00"))
        self.assertIsNone(r.parse_instant("2026-01-05T09:00:00"))
        for bad in ("P", "PT", "1 day", None):
            with self.assertRaises(r.NotExecutable):
                r.parse_duration(bad)
        with self.assertRaises(r.NotExecutable):
            r.Clock("2026-01-05")
        frozen = r.frozen_datetime(clock)
        self.assertEqual(frozen.utcnow(), clock.utc_naive())

    def check(self, shape, value, data_shape=None):
        r.check_shape(shape, value, Empty(), "回應", data_shape)

    def bad(self, shape, value, message, data_shape=None):
        with self.assertRaises(r.ExampleFailure) as caught:
            self.check(shape, value, data_shape)
        self.assertIn(message, str(caught.exception))

    def test_shape(self):
        self.check({"a": "int", "b?": "text"}, {"a": 1})
        self.check({"a": "int", "b?": "text"}, {"a": 1, "b": None})
        self.bad({"a": "int"}, {"a": 1, "c": 2}, "多了欄位 c")
        self.bad({"a": "int"}, {}, "少了欄位 a")
        self.bad({"a": "int"}, {"a": None}, "不可以是 null")
        self.bad({"a": "int"}, [], "要是物件")
        self.check({"a": "int?"}, {"a": None})
        self.check(["int"], [1, 2])
        self.bad(["int"], [1, "x"], "回應[1] 要是 int")
        self.bad(["int"], {}, "要是陣列")
        self.bad("int", True, "要是 int")
        self.bad("decimal", "1", "要是 decimal")
        self.check("decimal", 1)
        self.bad("boolean", 1, "要是 boolean")
        self.bad("id", "", "要是 id")
        self.check("text", "")
        self.bad("zh", "abc", "要是 zh")
        self.check("zh", "借書")
        self.check("datetime", "2026-01-05T09:00:00+08:00")
        self.bad("datetime", "2026-01-05", "要是 datetime")
        self.check("object", {"anything": 1})
        self.bad("object", [], "要是 object")
        self.check("enum Color", "RED")
        self.bad("enum Color", "GREEN", "不是 Color 的值")
        self.check("literal OK", "OK")
        self.bad("literal OK", "ERROR", "要是 OK")
        self.check("null", None)
        self.bad("null", 1, "要是 null")
        self.bad("true", False, "要是 true")
        self.check({"data": "$data"}, {"data": {"x": 1}}, {"x": "int"})
        self.bad({"data": "$data"}, {"data": {"x": "1"}}, "要是 int", {"x": "int"})
        for unknown in ("txet", "OK", "enum Nope"):
            with self.assertRaises(r.NotExecutable):
                self.check(unknown, "x")

    def test_assertions(self):
        ok = r.success({"items": [{"id": 1, "note": None}], "n": 2})
        r.check_assertions({"result": "SUCCESS", "output": {"n": 2, "items[*].id": 1}}, ok, "x", None, None, {})
        r.check_assertions({"absent": ["items[*].note", "nope"], "only": {"items[*]": ["id"]}}, ok, "x", None, None, {})
        r.check_assertions({"use_expect": "two"}, ok, "x", None, {"two": {"output": {"n": 2}}}, {})
        r.check_assertions({"output": {"n": "${n}"}}, ok, "x", None, None, {"n": 2})
        for assertion, message in (
            ({"result": "REJECTED"}, "預期 REJECTED，實際 SUCCESS"),
            ({"code": "NOPE"}, "預期被拒絕"),
            ({"output": {"n": 3}}, "output 的 n 預期 3"),
            ({"output": {"missing": 1}}, "選不到任何值"),
            ({"absent": ["n"]}, "absent 的 n 有值"),
            ({"only": {"items[*]": []}}, "多了 id"),
            ({"only": {"n": []}}, "不是物件"),
            ({"use_expect": "two", "output": {"n": 9}}, "預期 9"),
        ):
            with self.subTest(assertion=assertion):
                with self.assertRaises(r.ExampleFailure) as caught:
                    r.check_assertions(assertion, ok, "x", None, {"two": {"output": {"n": 2}}}, {})
                self.assertIn(message, str(caught.exception))
        no = r.rejected("A", "訊息", 409)
        r.check_assertions({"result": "REJECTED", "code": "A"}, no, "x", None, None, {})
        with self.assertRaises(r.ExampleFailure) as caught:
            r.check_assertions({"code": "B"}, no, "x", None, None, {})
        self.assertIn("預期 B", str(caught.exception))
        with self.assertRaises(r.NotExecutable):
            r.check_assertions({"use_expect": "nope"}, ok, "x", None, {}, {})


class SpecsCase(unittest.TestCase):
    """一份可以改的規格：從範例專案複製。"""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.specs = os.path.join(folder.name, "specs")
        shutil.copytree(os.path.join(LIBRARY, "specs"), self.specs)

    def write(self, rel, text):
        path = os.path.join(self.specs, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def examples(self, body, extra=""):
        self.write("loan/examples.yaml", "spec_version: 2\nkind: examples\nactors:\n  ann: { user: ann, roles: [READER] }\n"
                   + extra + "examples:\n" + body)

    def run_all(self, adapters):
        results = {}
        for test_id, spec, example in r.example_cases(self.specs):
            try:
                r.run_example(spec, example, adapters)
                results[test_id] = "ok"
            except r.ExampleFailure as error:
                results[test_id] = "fail: %s" % error
            except r.NotExecutable as error:
                results[test_id] = "cannot: %s" % error
        return results


class Fake(r.Adapter):
    """記下被呼叫的內容；CounterUp 成功並改資料，Refuse 拒絕，RefuseAndChange 拒絕卻改了資料。"""
    log = None

    def __init__(self, spec):
        super().__init__(spec)
        self.data = {"n": 0}
        self.clock = None
        self.ports = {}
        type(self).log = self.calls = []

    def start_clock(self, clock):
        self.clock = clock

    def port(self, name, returns):
        self.ports[name] = returns

    def call(self, usecase, values, actor_name, actor, spec):
        self.calls.append((usecase, values, actor_name, actor))
        if usecase == "CounterUp":
            self.data["n"] += 1
            return r.success({"n": self.data["n"], "at": self.clock.now.isoformat(), "ports": dict(self.ports)})
        if usecase == "Refuse":
            return r.rejected("NOPE", "不行")
        if usecase == "RefuseAndChange":
            self.data["n"] += 1
            return r.rejected("NOPE", "不行")
        if usecase == "Wrong":
            return {"ok": True}
        raise r.NotExecutable("沒有接上 %s" % usecase)

    def snapshot(self):
        return dict(self.data)


class FlowTest(SpecsCase):
    def one(self, body, extra="", adapter=Fake):
        self.examples(body, extra)
        results = self.run_all({"loan": adapter})
        self.assertEqual(len(results), 1, results)
        return list(results.values())[0]

    def test_given_when_then_observe_and_save(self):
        result = self.one("""  - name: a
    given: [{ run: CounterUp, as: ann, save: { first: n } }]
    when: { run: CounterUp, as: ann, input: { was: "${first}" }, save: { second: n } }
    then: { result: SUCCESS, output: { n: 2 } }
    observe:
      - { run: CounterUp, as: ann, input: { was: "${second}" }, expect: { output: { n: 3 } } }
""")
        self.assertEqual(result, "ok")
        self.assertEqual([call[1] for call in Fake.log], [{}, {"was": 1}, {"was": 2}])
        self.assertEqual(Fake.log[0][2:], ("ann", {"user": "ann", "roles": ["READER"]}))

    def test_wrong_then_fails(self):
        self.assertIn("預期 9", self.one("  - name: a\n    when: { run: CounterUp, as: ann }\n    then: { output: { n: 9 } }\n"))

    def test_wrong_expect_in_observe_fails(self):
        result = self.one("  - name: a\n    when: { run: CounterUp, as: ann }\n    then: { result: SUCCESS }\n"
                          "    observe: [{ run: CounterUp, as: ann, expect: { output: { n: 9 } } }]\n")
        self.assertIn("observe 第 1 步", result)

    def test_rejected_given_step_fails_unless_expected(self):
        self.assertIn("準備步驟被拒絕", self.one(
            "  - name: a\n    given: [{ run: Refuse, as: ann }]\n    when: { run: CounterUp, as: ann }\n    then: { result: SUCCESS }\n"))
        self.assertEqual(self.one(
            "  - name: a\n    given: [{ run: Refuse, as: ann, expect: { code: NOPE } }]\n    when: { run: CounterUp, as: ann }\n    then: { result: SUCCESS }\n"), "ok")

    def test_rejection_must_not_change_data(self):
        self.assertEqual(self.one("  - name: a\n    when: { run: Refuse, as: ann }\n    then: { code: NOPE }\n"), "ok")
        self.assertIn("被拒絕的操作改變了資料", self.one(
            "  - name: a\n    when: { run: RefuseAndChange, as: ann }\n    then: { code: NOPE }\n"))

    def test_rejection_change_can_be_allowed_by_the_adapter(self):
        class Lenient(Fake):
            def rejection_changed_ok(self, before, after, outcome):
                return True
        self.assertEqual(self.one("  - name: a\n    when: { run: RefuseAndChange, as: ann }\n    then: { code: NOPE }\n",
                                  adapter=Lenient), "ok")

    def test_clock_advance_and_port(self):
        result = self.one("""  - name: a
    clock: { start: "2026-03-01T00:00:00+08:00" }
    given:
      - { port: Mail.Send, returns: { ok: true } }
      - { advance: PT90M }
    when: { run: CounterUp, as: ann }
    then: { output: { at: "2026-03-01T01:30:00+08:00", ports: { Mail.Send: { ok: true } } } }
""")
        self.assertEqual(result, "ok")

    def test_default_clock_comes_from_the_profile(self):
        self.assertEqual(self.one("  - name: a\n    when: { run: CounterUp, as: ann }\n"
                                  "    then: { output: { at: \"2026-01-05T09:00:00+08:00\" } }\n"), "ok")

    def test_fixtures_and_matrix(self):
        self.examples("""  - name: m
    matrix: { columns: [times, want], key: [times], rows: [[one, 2], [two, 2]] }
    given: [{ use: once }]
    when: { run: CounterUp, as: ann, input: { label: "${times}" } }
    then: { output: { n: "${want}" } }
""", "fixtures:\n  once:\n    steps: [{ run: CounterUp, as: ann }]\n")
        self.assertEqual(self.run_all({"loan": Fake}), {"loan/m.one": "ok", "loan/m.two": "ok"})

    def test_things_that_cannot_run(self):
        for body, message in (
            ("  - name: a\n    then: { result: SUCCESS }\n", "沒有 when"),
            ("  - name: a\n    when: { run: Unknown, as: ann }\n    then: {}\n", "沒有接上 Unknown"),
            ("  - name: a\n    when: { run: CounterUp, as: nobody }\n    then: {}\n", "操作者 nobody 不在 actors"),
            ("  - name: a\n    given: [{ use: nope }]\n    when: { run: CounterUp, as: ann }\n    then: {}\n", "fixture nope 不存在"),
            ("  - name: a\n    when: { run: other.X, as: ann }\n    then: {}\n", "沒有登記在接上的程式的 directories"),
            ("  - name: a\n    when: { run: Wrong, as: ann }\n    then: {}\n", "要回傳 success"),
            ("  - name: a\n    when: { advance: PT1M }\n    then: {}\n", "when 要是 run 或 http"),
            ("  - name: a\n    given: [{ wait: 1 }]\n    when: { run: CounterUp, as: ann }\n    then: {}\n", "步驟要是"),
            ("  - name: a\n    when: { run: CounterUp, as: ann, input: { x: \"${nope}\" } }\n    then: {}\n", "沒有值"),
        ):
            with self.subTest(message=message):
                result = self.one(body)
                self.assertTrue(result.startswith("cannot"), result)
                self.assertIn(message, result)

    def test_a_directory_without_an_adapter_cannot_run(self):
        self.examples("  - name: a\n    when: { run: CounterUp, as: ann }\n    then: {}\n")
        self.assertIn("沒有接上的程式", self.run_all({})["loan/a"])

    def test_anonymous_has_no_actor_and_base_adapter_refuses(self):
        self.assertEqual(self.one("  - name: a\n    when: { run: CounterUp, as: anonymous }\n    then: {}\n"), "ok")
        self.assertIsNone(Fake.log[0][3])
        self.assertIn("沒有寫 call", self.one("  - name: a\n    when: { run: CounterUp, as: ann }\n    then: {}\n", adapter=r.Adapter))

    def test_the_adapter_is_closed_even_when_the_example_fails(self):
        closed = []

        class Closing(Fake):
            def close(self):
                closed.append(True)
        self.one("  - name: a\n    when: { run: CounterUp, as: ann }\n    then: { output: { n: 9 } }\n", adapter=Closing)
        self.assertEqual(closed, [True])


class Canned(r.HttpAdapter):
    """照設定好的內容回應，並記下請求。"""
    responses = {}
    sent = None

    def __init__(self, spec):
        super().__init__(spec)
        type(self).sent = self.requests = []

    def headers_for(self, usecase, actor_name, actor):
        return {"X-User": actor["user"]} if actor else {}

    def send(self, method, url, headers, query=None, json_body=None, raw=None, form=None):
        self.requests.append((method, url, headers, query, json_body))
        status, headers, body = self.responses[(method, url)]
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        return r.http_response(status, headers, body)


def ok(data):
    return {"data": data, "error": None}


def err(code):
    return {"data": None, "error": {"code": code, "message": "訊息"}}


class HttpTest(SpecsCase):
    BORROW = "  - name: a\n    when: { run: BorrowBook, as: ann, input: { bookId: b1 } }\n    then: { result: SUCCESS, output: { loanId: L1 } }\n"
    GET = "  - name: a\n    when: { run: GetLoan, as: ann, input: { loanId: L1, verbose: true } }\n    then: %s\n"

    def one(self, body, responses, extra=""):
        self.examples(body, extra)
        Canned.responses = responses
        return list(self.run_all({"loan": Canned}).values())[0]

    def test_post_sends_json_to_the_endpoint_and_reads_data(self):
        self.assertEqual(self.one(self.BORROW, {("POST", "/api/loans"): (201, {}, ok({"loanId": "L1"}))}), "ok")
        self.assertEqual(Canned.sent, [("POST", "/api/loans", {"X-User": "ann"}, {}, {"bookId": "b1"})])

    def test_get_fills_the_path_and_sends_the_rest_as_query(self):
        loan = {"bookId": "b1", "reader": "ann", "status": "BORROWED"}
        self.assertEqual(self.one(self.GET % "{ output: { status: BORROWED } }", {("GET", "/api/loans/L1"): (200, {}, ok(loan))}), "ok")
        self.assertEqual(Canned.sent[0][:4], ("GET", "/api/loans/L1", {"X-User": "ann"}, {"verbose": "true"}))

    def test_wrong_status_and_wrong_shape_fail(self):
        self.assertIn("預期狀態碼 201，實際 200", self.one(self.BORROW, {("POST", "/api/loans"): (200, {}, ok({"loanId": "L1"}))}))
        self.assertIn("多了欄位 extra", self.one(self.BORROW, {("POST", "/api/loans"): (201, {}, ok({"loanId": "L1", "extra": 1}))}))
        self.assertIn("少了欄位 error", self.one(self.BORROW, {("POST", "/api/loans"): (201, {}, {"data": {"loanId": "L1"}})}))
        loan = {"bookId": "b1", "reader": "ann", "status": "LOST"}
        self.assertIn("不是 LoanStatus 的值", self.one(self.GET % "{ result: SUCCESS }", {("GET", "/api/loans/L1"): (200, {}, ok(loan))}))
        self.assertIn("不是 JSON", self.one(self.BORROW, {("POST", "/api/loans"): (201, {}, b"<html>")}))

    def test_error_code_in_the_response(self):
        get = self.GET % "{ result: REJECTED, code: LOAN_NOT_FOUND }"
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (404, {}, err("LOAN_NOT_FOUND"))}), "ok")
        wrong_status = self.one(get, {("GET", "/api/loans/L1"): (409, {}, err("LOAN_NOT_FOUND"))})
        self.assertIn("沒有任何代碼", wrong_status)
        self.assertIn("預期 LOAN_NOT_FOUND", self.one(get, {("GET", "/api/loans/L1"): (403, {}, err("ROLE_DENIED"))}))
        self.assertIn("錯誤回應", self.one(get, {("GET", "/api/loans/L1"): (404, {}, {"error": "x"})}))

    def test_transport_code_for_anonymous(self):
        body = "  - name: a\n    when: { run: GetLoan, as: anonymous, input: { loanId: L1 } }\n    then: { code: UNAUTHORIZED }\n"
        self.assertEqual(self.one(body, {("GET", "/api/loans/L1"): (401, {}, err("UNAUTHORIZED"))}), "ok")
        self.assertEqual(Canned.sent[0][2], {})

    def test_error_code_from_the_message(self):
        self.write("http-common.yaml", "spec_version: 2\nkind: http-common\nbase_path: /api\n"
                   "envelope:\n  success: { data: $data }\n  error: { message: text }\n"
                   "status_by_category: { denied: 403, not_found: 404, conflict: 409 }\n")
        with open(os.path.join(self.specs, "loan/http.yaml"), "a", encoding="utf-8") as f:
            f.write("error_messages:\n  LOAN_NOT_FOUND: '^找不到借閱'\n  NOT_BORROWER: '^找不到'\n")
        get = self.GET % "{ code: LOAN_NOT_FOUND }"
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (404, {}, {"message": "找不到借閱 L1"})}), "ok")
        self.assertIn("沒有任何代碼", self.one(get, {("GET", "/api/loans/L1"): (404, {}, {"message": "別的訊息"})}))
        self.assertIn("沒有任何代碼", self.one(get, {("GET", "/api/loans/L1"): (409, {}, {"message": "找不到借閱 L1"})}))

    def test_missing_path_parameter_and_missing_endpoint_cannot_run(self):
        result = self.one("  - name: a\n    when: { run: GetLoan, as: ann }\n    then: {}\n", {})
        self.assertIn("少了路徑參數 loanId", result)
        result = self.one("  - name: a\n    when: { run: Nope, as: ann }\n    then: {}\n", {})
        self.assertIn("沒有端點", result)

    def test_raw_http_step_uses_the_matching_endpoint(self):
        body = "  - name: a\n    when: { http: { method: GET, path: /loans/L1 }, as: ann }\n    then: { output: { status: BORROWED } }\n"
        loan = {"bookId": "b1", "reader": "ann", "status": "BORROWED"}
        self.assertEqual(self.one(body, {("GET", "/api/loans/L1"): (200, {}, ok(loan))}), "ok")
        self.assertIn("少了欄位 reader", self.one(body, {("GET", "/api/loans/L1"): (200, {}, ok({"bookId": "b1", "status": "BORROWED"}))}))

    def endpoint(self, text):
        self.write("loan/http.yaml", "spec_version: 2\nkind: http\nendpoints:\n" + text)

    def test_file_download(self):
        self.endpoint("  - { usecase: GetLoan, method: GET, path: '/loans/{loanId}', success: { status: 200, file: { media_type: text/csv }, "
                      "data: { content_type: text, filename: text, size: int, rows: [{ 書: text }] } } }\n")
        headers = {"Content-Type": "text/csv; charset=utf-8", "Content-Disposition": "attachment; filename*=UTF-8''%E5%80%9F%E9%96%B1.csv"}
        get = self.GET % "{ output: { filename: 借閱.csv, size: 10, rows: [{ 書: b1 }] } }"
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (200, headers, "\ufeff書\nb1\n".encode("utf-8"))}), "ok")
        self.assertIn("媒體類型要是 text/csv", self.one(get, {("GET", "/api/loans/L1"): (200, {"Content-Type": "text/plain"}, b"x")}))
        plain = {"Content-Type": "text/csv", "Content-Disposition": 'attachment; filename="a.csv"'}
        self.assertIn("預期 \"借閱.csv\"", self.one(get, {("GET", "/api/loans/L1"): (200, plain, "書\nb1\n".encode("utf-8"))}))

    def test_redirect_output_from_and_own_envelope(self):
        self.endpoint("  - { usecase: GetLoan, method: GET, path: '/loans/{loanId}', success: { status: 302, redirect: true, data: { location: text, cache: text } } }\n")
        get = self.GET % "{ output: { location: /x, cache: none } }"
        headers = {"Location": "http" + "://" + r.LOCAL_HOST + "/x", "Cache-Control": "no-store"}
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (302, headers, b"")}), "ok")
        self.endpoint("  - { usecase: GetLoan, method: GET, path: '/loans/{loanId}', output_from: items, envelope: { success: $data, error: { message: text } }, "
                      "success: { status: 200, data: [{ id: int }] } }\n")
        get = self.GET % "{ output: { 'items[*].id': 1 } }"
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (200, {}, [{"id": 1}])}), "ok")

    def test_variants_must_match_one_shape(self):
        self.endpoint("  - usecase: GetLoan\n    method: GET\n    path: '/loans/{loanId}'\n    success:\n      status: 200\n      variants:\n"
                      "        - { name: full, data: { id: id, score: int } }\n        - { name: brief, data: { id: id } }\n")
        get = self.GET % "{ result: SUCCESS }"
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (200, {}, ok({"id": "a", "score": 1}))}), "ok")
        self.assertEqual(self.one(get, {("GET", "/api/loans/L1"): (200, {}, ok({"id": "a"}))}), "ok")
        result = self.one(get, {("GET", "/api/loans/L1"): (200, {}, ok({"id": "a", "score": "x"}))})
        self.assertIn("不符合任何一種形狀", result)
        self.assertIn("full：", result)
        self.assertIn("brief：", result)

    def test_enum_from_another_directory(self):
        os.makedirs(os.path.join(self.specs, "shelf"))
        self.write("shelf/model.yaml", "spec_version: 2\nenums:\n  - { name: Zone, values: [A, B] }\n")
        self.endpoint("  - { usecase: GetLoan, method: GET, path: '/loans/{loanId}', success: { status: 200, data: { zone: enum shelf.Zone } } }\n")
        self.assertEqual(self.one(self.GET % "{ result: SUCCESS }", {("GET", "/api/loans/L1"): (200, {}, ok({"zone": "A"}))}), "ok")
        self.assertIn("不是 shelf.Zone 的值", self.one(self.GET % "{ result: SUCCESS }", {("GET", "/api/loans/L1"): (200, {}, ok({"zone": "C"}))}))


class StepsTest(unittest.TestCase):
    """公開的 Steps：守護測試照 fixture 準備資料，再自己走幾步。用範例專案。"""

    def setUp(self):
        self.spec = r.Spec("loan", os.path.join(LIBRARY, "specs"))
        adapter = r.load_adapters(os.path.join(LIBRARY, "acceptance", "direct.py"))["loan"](self.spec)
        self.addCleanup(adapter.close)
        self.steps = r.Steps(self.spec, adapter)

    def test_use_a_fixture_then_run_a_step_of_your_own(self):
        clock = self.steps.start()
        self.assertEqual(clock.now.isoformat(), "2026-01-05T09:00:00+08:00")
        self.steps.use("borrowed_by_ann")
        self.assertIn("loan", self.steps.variables)
        again = self.steps.execute({"run": "BorrowBook", "as": "bob", "input": {"bookId": "book-1"}})
        self.assertEqual((again["result"], again["codes"]), ("REJECTED", ["BOOK_ALREADY_BORROWED"]))
        got = self.steps.execute({"run": "GetLoan", "as": "ann", "input": {"loanId": "${loan}"}})
        self.assertEqual(got["output"]["reader"], "ann")

    def test_start_takes_a_time_and_advance_moves_it(self):
        clock = self.steps.start("2026-03-01T08:00:00+08:00")
        self.assertIsNone(self.steps.execute({"advance": "P2D"}))
        self.assertEqual(clock.now.isoformat(), "2026-03-03T08:00:00+08:00")

    def test_variables_can_be_given_for_one_step(self):
        self.steps.start()
        self.steps.use("borrowed_by_ann")
        missing = self.steps.execute({"run": "GetLoan", "as": "ann", "input": {"loanId": "${loan}"}}, {"loan": "nope"})
        self.assertEqual(missing["result"], "REJECTED")

    def test_a_rejected_fixture_step_is_a_failure(self):
        self.steps.start()
        self.steps.use("borrowed_by_ann")
        with self.assertRaisesRegex(r.ExampleFailure, "fixture 的步驟被拒絕：BorrowBook"):
            self.steps.use("borrowed_by_ann")

    def test_steps_before_start_and_unknown_fixtures_cannot_run(self):
        with self.assertRaisesRegex(r.NotExecutable, "先呼叫 start"):
            self.steps.execute({"advance": "P1D"})
        self.steps.start()
        with self.assertRaisesRegex(r.NotExecutable, "fixture nope 不存在"):
            self.steps.use("nope")

    def test_the_old_name_still_works_for_one_version(self):
        self.assertIs(r._Run, r.Steps)


class LibraryTest(unittest.TestCase):
    """範例專案：兩種接法都真的執行。"""

    def command(self, adapters, specs=None):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code = r.main(["--specs", specs or os.path.join(LIBRARY, "specs"), "--adapters", adapters])
        return code, printed.getvalue()

    def test_direct(self):
        code, out = self.command(os.path.join(LIBRARY, "acceptance", "direct.py"))
        self.assertEqual(code, 0, out)
        self.assertIn("範例 9 個：通過 9、未通過 0、無法執行 0", out)

    def test_with_api(self):
        code, out = self.command(os.path.join(LIBRARY, "acceptance", "with_api.py"))
        self.assertEqual(code, 0, out)
        self.assertIn("範例 9 個：通過 9", out)

    def test_a_failing_example_and_an_unbound_directory(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        specs = os.path.join(folder.name, "specs")
        shutil.copytree(os.path.join(LIBRARY, "specs"), specs)
        path = os.path.join(specs, "loan", "examples.yaml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text.replace("status: RETURNED", "status: BORROWED"))
        code, out = self.command(os.path.join(LIBRARY, "acceptance", "direct.py"), specs)
        self.assertEqual(code, 1, out)
        self.assertIn("[未通過] loan/return", out)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        shutil.copytree(os.path.join(specs, "loan"), os.path.join(specs, "other"))
        code, out = self.command(os.path.join(LIBRARY, "acceptance", "direct.py"), specs)
        self.assertEqual(code, 2, out)
        self.assertIn("[無法執行] other/borrow", out)
        self.assertIn("無法執行 9", out)

    def test_bad_adapters_file_and_no_examples(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "empty_adapters.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write("X = 1\n")
        self.assertEqual(self.command(path)[0], 2)
        os.makedirs(os.path.join(folder.name, "specs"))
        code, out = self.command(os.path.join(LIBRARY, "acceptance", "direct.py"), os.path.join(folder.name, "specs"))
        self.assertEqual(code, 2)
        self.assertIn("沒有任何範例", out)


if __name__ == "__main__":
    unittest.main()
