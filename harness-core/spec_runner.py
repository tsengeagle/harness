#!/usr/bin/env python3
"""spec_runner.py — 規格範例的執行器（規格格式 v2）。需要 PyYAML。

讀 <specs>/<目錄>/examples.yaml，逐一執行範例並比對結果。這裡只有和規格格式有關的部分：
讀規格、矩陣與變數、時鐘、路徑、斷言的比對、http.yaml 形狀的比對，以及執行一個範例的流程。
怎麼操作專案的程式，由專案接上（Adapter）。

專案要寫的：每個規格目錄一個 Adapter 的子類別。每個範例會建立一個新的 Adapter，所以環境要在 __init__ 準備成乾淨的。

    class LoanAdapter(spec_runner.Adapter):
        def __init__(self, spec):            # 乾淨的環境
        def start_clock(self, clock):        # 讓程式取時間的地方讀 clock.now；只有範例的 advance 會讓它前進
        def call(self, usecase, values, actor_name, actor, spec):   # 執行一支 use case，回傳 success(...) 或 rejected(...)
        def port(self, name, returns):       # 設定外部系統的替身
        def snapshot(self):                  # 資料現在的樣子；被拒絕的操作前後要相同

有 API 的專案繼承 HttpAdapter，只寫 send（送出一個請求）與 headers_for（操作者的身分）；
端點、路徑參數、外殼、狀態碼、錯誤代碼、回應的形狀由這裡照 http.yaml 處理。

用 pytest 時：

    @pytest.mark.parametrize("spec,example", [pytest.param(s, e, id=i) for i, s, e in spec_runner.example_cases(SPECS)])
    def test_example(spec, example):
        spec_runner.run_example(spec, example, ADAPTERS)

不用 pytest 時：

    python harness-core/spec_runner.py --specs specs --adapters tests/acceptance/adapters.py

--adapters 的檔案要有 ADAPTERS = {"<規格目錄>": <Adapter 的子類別>}。沒有接上的目錄是「無法執行」，不算通過。
結束碼：0 全部通過，1 有範例失敗，2 有無法執行的。

從作者的第二個專案的執行器抽出來（0.22.0）。專案自己的做法（登入的方式、重送的 key、上傳檔案等）寫在子類別，不寫在這裡。
"""
import argparse
import atexit
import collections
import copy
import csv
import importlib.util
import io
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urlsplit, urlunsplit

import yaml


LOCAL_HOST = "local" + "host"


class ExampleFailure(AssertionError):
    """範例執行了，結果和規格不同。"""


class NotExecutable(AssertionError):
    """範例沒辦法執行：規格或接上的部分缺東西。不算通過。"""


# ---------- 讀規格 ----------

def _load(path):
    """讀一個 YAML 檔；檔案不存在時是空的（只有 model.yaml 是必要的檔案）。"""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


class Spec:
    def __init__(self, directory, specs_dir):
        self.directory = directory
        self.specs_dir = specs_dir
        self.path = os.path.join(specs_dir, directory)
        self.examples = _load(os.path.join(self.path, "examples.yaml"))
        self.usecases = _load(os.path.join(self.path, "usecases.yaml"))
        self.model = _load(os.path.join(self.path, "model.yaml"))
        self.http = _load(os.path.join(self.path, "http.yaml"))
        self.common = _load(os.path.join(specs_dir, "http-common.yaml"))
        self.profile = _load(os.path.join(specs_dir, "spec-profile.yaml"))
        self.enums = {item["name"]: set(item["values"]) for item in self.model.get("enums") or []}
        self.categories = {item["code"]: item["category"] for item in self.usecases.get("error_codes") or []}
        self.transport = {item["code"]: item["status"] for item in self.common.get("transport_codes") or []}
        self.messages = {code: re.compile(pattern) for code, pattern in (self.http.get("error_messages") or {}).items()}
        self.endpoints = {item["usecase"]: item for item in self.http.get("endpoints") or []}
        self._siblings = {}

    def sibling(self, directory):
        """別的規格目錄。不存在時回傳 None。"""
        if directory == self.directory:
            return self
        if directory not in self._siblings:
            exists = os.path.exists(os.path.join(self.specs_dir, directory, "model.yaml"))
            self._siblings[directory] = Spec(directory, self.specs_dir) if exists else None
        return self._siblings[directory]

    def enum_values(self, name):
        """列舉的值；寫 <目錄>.<名稱> 時是那個目錄的。找不到回傳 None。"""
        head, dot, rest = name.partition(".")
        if not dot:
            return self.enums.get(name)
        owner = self.sibling(head)
        return owner.enums.get(rest) if owner else None

    def status_of(self, code):
        if code in self.transport:
            return self.transport[code]
        category = self.categories.get(code)
        if category is None:
            raise NotExecutable("錯誤代碼 %s 不在 error_codes，也不在 transport_codes" % code)
        return self.common["status_by_category"][category]

    def codes_for(self, status, message):
        """回應只有訊息、沒有代碼時：用 http.yaml 的 error_messages 與狀態碼對回代碼。"""
        found = []
        for code, pattern in self.messages.items():
            try:
                expected = self.status_of(code)
            except NotExecutable:
                continue
            if expected == status and pattern.match(message or ""):
                found.append(code)
        return found


def spec_directories(specs_dir):
    found = []
    for name in sorted(os.listdir(specs_dir)):
        path = os.path.join(specs_dir, name, "examples.yaml")
        if os.path.exists(path) and _load(path).get("spec_version") == 2:
            found.append(name)
    return found


def example_cases(specs_dir):
    """全部的範例：[(<目錄>/<範例名稱>, 規格, 範例)]，矩陣已經展開。"""
    cases = []
    for directory in spec_directories(specs_dir):
        spec = Spec(directory, specs_dir)
        for name, example in expand_examples(spec):
            cases.append(("%s/%s" % (directory, name), spec, example))
    return cases


# ---------- 變數與矩陣 ----------

VAR = re.compile(r"\$\{([A-Za-z0-9_]+)\}")


def substitute(value, variables, partial=False):
    """代入 ${名稱}。整個字串就是一個變數時保留原本的型別。partial：沒有值的變數留著（矩陣展開用）。"""
    if isinstance(value, str):
        whole = VAR.fullmatch(value)
        if whole:
            name = whole.group(1)
            if name not in variables:
                if partial:
                    return value
                raise NotExecutable("變數 ${%s} 沒有值" % name)
            return copy.deepcopy(variables[name])

        def replace(match):
            if match.group(1) not in variables:
                if partial:
                    return match.group(0)
                raise NotExecutable("變數 ${%s} 沒有值" % match.group(1))
            return str(variables[match.group(1)])
        return VAR.sub(replace, value)
    if isinstance(value, list):
        return [substitute(item, variables, partial) for item in value]
    if isinstance(value, dict):
        return {substitute(key, variables, partial): substitute(item, variables, partial) for key, item in value.items()}
    return value


def expand_examples(spec):
    expanded = []
    for example in spec.examples.get("examples") or []:
        matrix = example.get("matrix")
        if not matrix:
            expanded.append((example["name"], example))
            continue
        columns = matrix["columns"]
        for row in matrix["rows"]:
            values = dict(zip(columns, row))
            body = {key: value for key, value in example.items() if key not in ("matrix", "name")}
            body = substitute(body, values, partial=True)
            name = ".".join([example["name"]] + [str(values[key]) for key in matrix["key"]])
            expanded.append((name, dict(body, name=name)))
    return expanded


# ---------- 時間 ----------

ISO_WITH_ZONE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")


def parse_instant(value):
    """把回應或規格裡的時間轉成帶時區的時間點；不是時間時回傳 None。

    回應的時間只認 ISO 8601 帶時區：不帶時區的字串、HTTP 日期都不是時間。
    """
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not isinstance(value, str):
        return None
    if ISO_WITH_ZONE.match(value):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return None


DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


def parse_duration(text):
    match = DURATION.match(text or "")
    if not match or text in ("P", "PT"):
        raise NotExecutable("advance 不是支援的 ISO 8601 期間（PnDTnHnMnS）：%r" % text)
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)


class Clock:
    def __init__(self, start):
        self.now = parse_instant(start)
        if self.now is None:
            raise NotExecutable("時鐘的起點要是帶時區的時間：%r" % start)

    def utc_naive(self):
        return self.now.astimezone(timezone.utc).replace(tzinfo=None)


class _DatetimeType(type):
    """isinstance(值, 換掉的 datetime) 對一般的 datetime 也要成立：資料庫讀回的是一般的 datetime。"""

    def __instancecheck__(cls, value):
        return isinstance(value, datetime)


def frozen_datetime(clock):
    class FrozenDatetime(datetime, metaclass=_DatetimeType):
        @classmethod
        def utcnow(cls):
            return clock.utc_naive()

        @classmethod
        def now(cls, tz=None):
            return clock.now.astimezone(tz) if tz else clock.now.astimezone().replace(tzinfo=None)
    return FrozenDatetime


# ---------- 路徑 ----------

TOKEN = re.compile(r"([^.\[\]]+)|\[([^\]]*)\]")


def parse_path(path):
    if path == ".":
        return []
    parts = []
    for match in TOKEN.finditer(path):
        if match.group(1) is not None:
            parts.append(("key", match.group(1)))
        else:
            inner = match.group(2)
            if inner == "*":
                parts.append(("all", None))
            elif inner.isdigit():
                parts.append(("index", int(inner)))
            else:
                conditions = []
                for condition in inner.split(","):
                    key, _, value = condition.partition("=")
                    conditions.append((key.strip(), value.strip()))
                parts.append(("filter", conditions))
    return parts


def _scalar_equal(expected, actual):
    if isinstance(expected, str):
        instant = parse_instant(expected)
        if instant is not None and ISO_WITH_ZONE.match(expected):
            other = parse_instant(actual)
            return other is not None and other == instant
        return isinstance(actual, str) and actual == expected
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected is actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return expected == actual
    return expected == actual


def select(value, path):
    """回傳 (選到的值的清單, 是否是多選)。屬性不存在的不會出現在清單裡。"""
    current = [value]
    multiple = False
    for kind, arg in parse_path(path):
        nxt = []
        for item in current:
            if kind == "key":
                if isinstance(item, dict) and arg in item:
                    nxt.append(item[arg])
            elif kind == "index":
                if isinstance(item, list) and len(item) > arg:
                    nxt.append(item[arg])
            elif kind == "all":
                multiple = True
                if isinstance(item, list):
                    nxt.extend(item)
            else:
                multiple = True
                if isinstance(item, list):
                    for element in item:
                        if isinstance(element, dict) and all(
                                key in element and _scalar_equal(_coerce(want), element[key]) for key, want in arg):
                            nxt.append(element)
        current = nxt
    return current, multiple


def _coerce(text):
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return {"true": True, "false": False, "null": None}.get(text, text)


def save_value(output, path):
    values, multiple = select(output, path)
    if multiple or len(values) != 1:
        raise ExampleFailure("save %s 選到 %d 個值" % (path, len(values)))
    return values[0]


# ---------- 比對 ----------

def matches(expected, actual):
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        for key, want in expected.items():
            if key not in actual:
                return False
            if not matches(want, actual[key]):
                return False
        return True
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return _pair(expected, list(actual))
    if expected is None:
        return actual is None
    return _scalar_equal(expected, actual)


def _pair(expected, actual):
    if not expected:
        return True
    head, rest = expected[0], expected[1:]
    for index, candidate in enumerate(actual):
        if matches(head, candidate) and _pair(rest, actual[:index] + actual[index + 1:]):
            return True
    return False


def _show(value):
    return json.dumps(value, ensure_ascii=False, default=str)[:1500]


def check_assertions(assertion, outcome, where, spec, expectations, variables):
    assertion = dict(assertion or {})
    named = assertion.pop("use_expect", None)
    if named:
        base = copy.deepcopy((expectations or {}).get(named))
        if base is None:
            raise NotExecutable("%s：use_expect %s 不存在" % (where, named))
        base.update(assertion)
        assertion = base
    assertion = substitute(assertion, variables)
    result = assertion.get("result")
    if result and result != outcome["result"]:
        detail = outcome.get("message") or _show(outcome.get("output"))
        raise ExampleFailure("%s：預期 %s，實際 %s（%s）" % (where, result, outcome["result"], detail))
    code = assertion.get("code")
    if code:
        if outcome["result"] != "REJECTED":
            raise ExampleFailure("%s：預期被拒絕（%s），實際成功" % (where, code))
        if code not in outcome["codes"]:
            raise ExampleFailure("%s：預期 %s，實際的狀態碼 %s、訊息 %r 對到 %s" % (
                where, code, outcome.get("status"), outcome.get("message"), outcome["codes"] or "沒有任何代碼"))
    output = outcome.get("output")
    for path, want in (assertion.get("output") or {}).items():
        values, multiple = select(output, path)
        if not values:
            raise ExampleFailure("%s：output 的 %s 選不到任何值；輸出是 %s" % (where, path, _show(output)))
        for value in values:
            if not matches(want, value):
                raise ExampleFailure("%s：output 的 %s 預期 %s，實際 %s" % (where, path, _show(want), _show(value)))
    for path in assertion.get("absent") or []:
        values, _ = select(output, path)
        if any(value is not None for value in values):
            raise ExampleFailure("%s：absent 的 %s 有值：%s" % (where, path, _show(values)))
    for path, allowed in (assertion.get("only") or {}).items():
        values, _ = select(output, path)
        if not values:
            raise ExampleFailure("%s：only 的 %s 選不到任何值" % (where, path))
        for value in values:
            if not isinstance(value, dict):
                raise ExampleFailure("%s：only 的 %s 不是物件" % (where, path))
            extra = sorted(key for key, item in value.items() if item is not None and key not in allowed)
            if extra:
                raise ExampleFailure("%s：only 的 %s 多了 %s" % (where, path, "、".join(extra)))


# ---------- HTTP 契約 ----------

SCALARS = {"id", "text", "int", "decimal", "boolean", "datetime"}


def check_shape(shape, value, spec, where, data_shape=None):
    if isinstance(shape, dict):
        if not isinstance(value, dict):
            raise ExampleFailure("契約：%s 要是物件，實際 %s" % (where, _show(value)))
        names = {}
        for key, sub in shape.items():
            optional = key.endswith("?")
            names[key[:-1] if optional else key] = (sub, optional)
        extra = sorted(set(value) - set(names))
        if extra:
            raise ExampleFailure("契約：%s 多了欄位 %s" % (where, "、".join(extra)))
        for name, (sub, optional) in names.items():
            if name not in value or value[name] is None:
                if optional:
                    continue
                if name not in value:
                    raise ExampleFailure("契約：%s 少了欄位 %s" % (where, name))
            check_shape(sub, value[name], spec, "%s.%s" % (where, name), data_shape)
        return
    if isinstance(shape, list):
        if not isinstance(value, list):
            raise ExampleFailure("契約：%s 要是陣列，實際 %s" % (where, _show(value)))
        for index, item in enumerate(value):
            check_shape(shape[0], item, spec, "%s[%d]" % (where, index), data_shape)
        return
    if shape == "$data":
        check_shape(data_shape, value, spec, where)
        return
    text = str(shape)
    nullable = text.endswith("?")
    if nullable:
        text = text[:-1]
    if value is None:
        if nullable or text == "null":
            return
        raise ExampleFailure("契約：%s 不可以是 null" % where)
    if text == "null":
        raise ExampleFailure("契約：%s 要是 null，實際 %s" % (where, _show(value)))
    if text in ("true", "false"):
        if value is not (text == "true"):
            raise ExampleFailure("契約：%s 要是 %s" % (where, text))
        return
    if text.startswith("enum "):
        values = spec.enum_values(text[5:].strip())
        if values is None:
            raise NotExecutable("契約：%s 的列舉 %s 不在 model.yaml" % (where, text[5:]))
        if value not in values:
            raise ExampleFailure("契約：%s 的值 %r 不是 %s 的值" % (where, value, text[5:]))
        return
    if text == "object":
        ok = isinstance(value, dict)  # 任意欄位的物件：還沒立法的部分
    elif text in ("id", "text"):
        ok = isinstance(value, str) and (text == "text" or value != "")
    elif text == "zh":  # 給人看的說明，一定要有中文
        ok = isinstance(value, str) and re.search("[\u4e00-\u9fff]", value) is not None
    elif text == "int":
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif text == "decimal":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif text == "boolean":
        ok = isinstance(value, bool)
    elif text == "datetime":
        ok = parse_instant(value) is not None and isinstance(value, str)
    elif text.startswith("literal "):  # 固定的值，例如外殼的 status: literal OK
        text = text[8:].strip()
        ok = value == text
    else:
        raise NotExecutable("契約：%s 的 %s 不是認得的型別；固定的值寫成 literal %s" % (where, text, text))
    if not ok:
        raise ExampleFailure("契約：%s 要是 %s，實際 %s" % (where, text, _show(value)))


# ---------- 專案接上的部分 ----------

def success(output=None, status=None):
    return {"result": "SUCCESS", "status": status, "output": output}


def rejected(codes, message=None, status=None):
    """codes：這次被拒絕對到的錯誤代碼，一個字串或清單。"""
    return {"result": "REJECTED", "status": status, "message": message,
            "codes": [codes] if isinstance(codes, str) else list(codes), "output": None}


class Adapter:
    """一個規格目錄接上的程式。每個範例建立一個新的。"""

    directories = ()          # 這個目錄的範例可以引用的別的目錄（use、run 寫 <目錄>.<名稱>）

    def __init__(self, spec):
        self.spec = spec

    def start_clock(self, clock):
        """clock.now 是範例現在的時間（帶時區）。讓程式取時間的地方讀它。"""

    def call(self, usecase, values, actor_name, actor, spec):
        """執行一支 use case。actor 是 examples.yaml 的 actors 裡那一筆，沒有操作者時是 None。"""
        raise NotExecutable("%s 沒有寫 call，不能執行 %s" % (type(self).__name__, usecase))

    def http(self, request, actor_name, actor, spec):
        raise NotExecutable("%s 不能執行 http 步驟" % type(self).__name__)

    def port(self, name, returns):
        raise NotExecutable("%s 沒有寫 port，不能設定 %s" % (type(self).__name__, name))

    def snapshot(self):
        """資料現在的樣子，可以用 == 比較。回傳 None 是不檢查。"""
        return None

    def rejection_changed_ok(self, before, after, outcome):
        """被拒絕的操作之後，資料的改變可不可以接受。預設：不可以有任何改變。"""
        return before == after

    def close(self):
        pass


HttpResponse = collections.namedtuple("HttpResponse", "status headers body")


class Recorder:
    """錄下範例真的送出的請求與收到的回應，給 API 文件當例子（apidoc.py，0.27.0）。

    只記通過契約核對的那一次；每個「目錄、操作、結果」留一筆，範例的 when 優先於準備與觀察的步驟。
    錄下來的不是律法：它只是把範例執行時發生的事寫下來，文件用它補上規格沒有寫的（訊息的文字、輸入放在哪裡）。
    登入用的標頭只留名稱，值不寫出來。
    """
    LIMIT = 200000      # 回應超過這個大小就不留內容，只記下太大
    REQUEST_LIMIT = 20000   # 請求的內容超過這個大小也不留（例如驗「內容太大」的範例）

    def __init__(self):
        self.found, self.example, self.phase = {}, None, None
        self.places = {}        # {(目錄, 操作): {輸入的名稱: 放在哪裡}}：每一次請求都算，不只留下來的那一筆

    def add(self, directory, usecase, outcome, method, url, headers, query, json_body, raw, form, response):
        seen = self.places.setdefault((directory, usecase), {})
        for place, names in (("query", query), ("form", form), ("body", json_body if method != "GET" and raw is None else None)):
            for name in names if isinstance(names, dict) else ():
                seen.setdefault(str(name), place)
        if outcome["result"] == "SUCCESS":
            labels = ["SUCCESS"]
        else:
            labels = list(outcome.get("codes") or [])
        rank = 0 if self.phase == "when" else 1
        entry = None
        for label in labels:
            key = (directory, usecase, label)
            if key in self.found and self.found[key]["rank"] <= rank:
                continue
            if entry is None:
                entry = self._entry(method, url, headers, query, json_body, raw, form, response)
            self.found[key] = dict(entry, directory=directory, usecase=usecase, outcome=label,
                                   example=self.example, rank=rank)

    @staticmethod
    def _entry(method, url, headers, query, json_body, raw, form, response):
        request = {"method": method, "url": url, "headers": sorted(headers or {})}
        if query:
            request["query"] = dict(query)
        if raw is not None:
            request["raw"] = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
        elif form is not None:
            request["form"] = sorted(form) if isinstance(form, dict) else True
        elif json_body is not None and method != "GET":
            request["body"] = json_body
        for key in ("raw", "body"):
            size = len(request[key] if key == "raw" else json.dumps(request[key], ensure_ascii=False, default=str)) if key in request else 0
            if size > Recorder.REQUEST_LIMIT:
                del request[key]
                request["too_large"] = size
        answer = {"status": response.status, "content_type": (response.headers.get("content-type") or "").split(";")[0].strip()}
        if len(response.body) > Recorder.LIMIT:
            answer["too_large"] = len(response.body)
        else:
            try:
                answer["body"] = json.loads(response.body.decode("utf-8"))
            except ValueError:
                answer["file"] = len(response.body)
        return {"request": request, "response": answer}

    def dump(self, path):
        entries = [self.found[key] for key in sorted(self.found)]
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            places = [{"directory": directory, "usecase": usecase, "places": self.places[(directory, usecase)]}
                      for directory, usecase in sorted(self.places) if self.places[(directory, usecase)]]
            json.dump({"recorded": entries, "places": places}, handle, ensure_ascii=False, indent=1, default=str)   # 欄位照回應原本的順序
            handle.write("\n")


RECORDER = None


def start_recording(path):
    """開始錄。結束時（或呼叫回傳的 Recorder 的 dump）寫到 path。環境變數 HARNESS_APIDOC_RECORD 有值時自動開始。"""
    global RECORDER
    RECORDER = Recorder()
    atexit.register(RECORDER.dump, path)
    return RECORDER


def http_response(status, headers, body):
    """headers：{名稱: 值}；body：bytes。標頭的名稱不分大小寫。"""
    return HttpResponse(int(status), {str(key).lower(): value for key, value in dict(headers).items()}, body or b"")


class HttpAdapter(Adapter):
    """use case 經過 API 執行。專案寫 send 與 headers_for。"""

    def send(self, method, url, headers, query=None, json_body=None, raw=None, form=None):
        """送出一個請求，回傳 http_response(狀態碼, 標頭, 內容)。query 的值都是字串。"""
        raise NotExecutable("%s 沒有寫 send" % type(self).__name__)

    def headers_for(self, usecase, actor_name, actor):
        """這個操作者要送的標頭。actor 是 None 時是沒有登入。"""
        return {}

    def build_request(self, usecase, endpoint, values):
        """路徑參數以外的輸入怎麼送。回傳 send 的參數：query、json_body、raw、form 其中幾個。"""
        if endpoint["method"] == "GET":
            return {"query": values}
        return {"json_body": values}

    def file_fields(self, response):
        """成功的回應是檔案時，從檔案多整理出來的輸出欄位。"""
        return {}

    def on_success(self, usecase, actor_name, output):
        pass

    # ----- 以下照 http.yaml，專案通常不用改 -----

    def call(self, usecase, values, actor_name, actor, spec):
        endpoint = spec.endpoints.get(usecase)
        if endpoint is None:
            raise NotExecutable("use case %s 沒有端點（http.yaml）" % usecase)
        path, remaining = endpoint["path"], dict(values)
        for parameter in re.findall(r"\{([^}]+)\}", path):
            if parameter not in remaining:
                raise NotExecutable("%s 少了路徑參數 %s" % (usecase, parameter))
            path = path.replace("{%s}" % parameter, str(remaining.pop(parameter)))
        request = self.build_request(usecase, endpoint, remaining)
        return self._exchange(endpoint["method"], path, actor_name, actor, spec, endpoint, **request)

    def http(self, request, actor_name, actor, spec):
        endpoint = self._endpoint_for(request["method"], request["path"], spec)
        return self._exchange(request["method"], request["path"], actor_name, actor, spec, endpoint,
                              query=request.get("query"), json_body=request.get("body"), raw=request.get("body_raw"))

    def _endpoint_for(self, method, path, spec):
        for endpoint in spec.endpoints.values():
            pattern = "^" + re.sub(r"\\\{[^}]+\\\}", "[^/]+", re.escape(endpoint["path"])) + "$"
            if endpoint["method"] == method and re.match(pattern, path):
                return endpoint
        return None

    def _exchange(self, method, path, actor_name, actor, spec, endpoint, query=None, json_body=None, raw=None, form=None):
        usecase = (endpoint or {}).get("usecase")
        headers = dict(self.headers_for(usecase, actor_name, actor) or {})
        url = spec.http.get("base_path", spec.common.get("base_path", "")) + path
        query = {key: (json.dumps(value) if isinstance(value, bool) else str(value))
                 for key, value in (query or {}).items() if value is not None}
        response = self.send(method, url, headers, query=query, json_body=json_body, raw=raw, form=form)
        outcome = self._outcome(method, url, response, endpoint, spec, usecase, actor_name)
        if RECORDER is not None and endpoint:
            RECORDER.add(spec.directory, usecase, outcome, method, url, headers, query, json_body, raw, form, response)
        return outcome

    def _outcome(self, method, url, response, endpoint, spec, usecase, actor_name):
        """照 http.yaml 核對回應，回傳 success(...) 或 rejected(...)。"""
        success_spec = (endpoint or {}).get("success") or {}
        if "file" in success_spec and 200 <= response.status < 300:
            return self._file_outcome(method, url, response, endpoint, spec)
        if success_spec.get("redirect") and response.status == success_spec["status"]:
            location = response.headers.get("location") or ""
            parts = urlsplit(location)
            if parts.hostname == LOCAL_HOST:  # 測試用戶端會補上主機：拿掉，只留路徑
                location = urlunsplit(("", "", parts.path, parts.query, parts.fragment))
            control = response.headers.get("cache-control") or ""
            output = {"location": location, "cache": "none" if "no-store" in control else "public"}
            check_shape(success_spec.get("data"), output, spec, "轉址")
            return success(output, response.status)
        try:
            document = json.loads(response.body.decode("utf-8"))
        except ValueError:
            raise ExampleFailure("%s %s 的回應不是 JSON（狀態碼 %s）" % (method, url, response.status))
        # 外殼：端點自己的優先，其次是目錄的，最後是共用的。success 是 $data 時，整個回應就是輸出
        own = (endpoint or {}).get("envelope") or spec.http.get("envelope")
        envelope = own or spec.common.get("envelope") or {}
        if 200 <= response.status < 300:
            if endpoint:
                if response.status != success_spec["status"]:
                    raise ExampleFailure("契約：%s %s 預期狀態碼 %s，實際 %s" % (
                        method, url, success_spec["status"], response.status))
                self._check_success(envelope.get("success"), document, spec, success_spec)
            output = document if envelope.get("success") == "$data" else document.get("data")
            if endpoint and endpoint.get("output_from"):
                output = {endpoint["output_from"]: output}  # data 直接是陣列：它是 use case 的這個輸出欄位
            self.on_success(usecase, actor_name, output)
            return success(output, response.status)
        check_shape(envelope.get("error"), document, spec, "錯誤回應")
        error = document.get("error") if isinstance(document, dict) else None
        if isinstance(error, dict) and error.get("code"):  # 回應裡有代碼：直接用它，狀態碼要符合代碼的分類
            code = error["code"]
            known = (code in spec.categories or code in spec.transport) and spec.status_of(code) == response.status
            message = error.get("message") if error.get("message") is not None else document.get("message")
            return rejected([code] if known else [], "%s：%s" % (code, message), response.status)
        message = document.get("error" if own and "error" in (own.get("error") or {}) else "message")
        return rejected(spec.codes_for(response.status, message), message, response.status)

    @staticmethod
    def _check_success(envelope_shape, document, spec, success_spec):
        """成功的回應照契約核對。有 variants 時，要剛好符合其中一種形狀。"""
        variants = success_spec.get("variants")
        if not variants:
            check_shape(envelope_shape, document, spec, "回應", success_spec["data"])
            return
        problems = []
        for variant in variants:
            try:
                check_shape(envelope_shape, document, spec, "回應", variant["data"])
                return
            except ExampleFailure as error:
                problems.append("%s：%s" % (variant.get("name"), error))
        raise ExampleFailure("契約：回應不符合任何一種形狀。" + "；".join(problems))

    def _file_outcome(self, method, url, response, endpoint, spec):
        """成功時回應是檔案的端點：狀態碼與媒體類型照契約，輸出是從檔案整理出來的欄位。

        filename 取自 Content-Disposition（有 filename* 時用它）；size 是位元組數；
        text/csv 另有 rows：每一列是 { 標題: 值 }（去掉開頭的 BOM）。
        """
        expected = endpoint["success"]
        if response.status != expected["status"]:
            raise ExampleFailure("契約：%s %s 預期狀態碼 %s，實際 %s" % (method, url, expected["status"], response.status))
        content_type = response.headers.get("content-type") or ""
        media_type = content_type.split(";")[0].strip()
        wanted = (expected["file"] or {}).get("media_type")
        if wanted and media_type != wanted:
            raise ExampleFailure("契約：%s %s 的媒體類型要是 %s，實際 %s" % (method, url, wanted, content_type))
        output = {"content_type": media_type, "filename": attachment_name(response), "size": len(response.body)}
        if media_type == "text/csv":
            output["rows"] = list(csv.DictReader(io.StringIO(response.body.decode("utf-8-sig"))))
        output.update(self.file_fields(response) or {})
        check_shape(expected.get("data"), output, spec, "檔案回應")
        return success(output, response.status)


def attachment_name(response):
    disposition = response.headers.get("content-disposition") or ""
    encoded = re.search(r"filename\*=UTF-8''([^;]+)", disposition)
    if encoded:
        return unquote(encoded.group(1))
    plain = re.search(r'filename="?([^";]+)"?', disposition)
    return plain.group(1) if plain else None


# ---------- 執行一個範例 ----------

class Steps:
    """一步一步執行：展開 fixture、執行一步。run_example 用它；守護測試也可以直接用。

        steps = spec_runner.Steps(spec, adapter)
        steps.start()                          # 時鐘從 spec-profile.yaml 的 clock_start 開始，也可以給時間
        steps.use("borrowed_by_ann")           # 執行 fixture；save 的值放進 steps.variables
        outcome = steps.execute({"run": "ReturnBook", "as": "bob", "input": {"loanId": "${loan}"}})

    execute 回傳 success(...) 或 rejected(...) 的結果；advance 與 port 的步驟回傳 None。
    """

    def __init__(self, spec, adapter):
        self.spec = spec
        self.adapter = adapter
        self.clock = None
        self.variables = {}
        self.others = {}
        for name in adapter.directories:
            other = spec.sibling(name)
            if other is None:
                raise NotExecutable("接上的程式的 directories 寫了不存在的目錄：%s" % name)
            self.others[name] = other
        self.actors = {}
        for item in list(self.others.values()) + [spec]:
            self.actors.update(item.examples.get("actors") or {})

    def resolve(self, name, spec):
        """<目錄>.<名稱> → (那個目錄的規格, 名稱)；沒有寫目錄的是 spec 的。"""
        head, dot, rest = name.partition(".")
        if not dot:
            return spec, name
        if head == self.spec.directory:
            return self.spec, rest
        if head not in self.others:
            raise NotExecutable("引用的目錄 %s 沒有登記在接上的程式的 directories：%s" % (head, name))
        return self.others[head], rest

    def expand(self, steps, depth=0, spec=None):
        """展開 use，回傳 (步驟, 它所在目錄的規格) 的清單。"""
        spec = spec or self.spec
        if depth > 20:
            raise NotExecutable("fixture 的引用太深（循環？）")
        result = []
        for step in steps or []:
            if "use" in step:
                owner, name = self.resolve(step["use"], spec)
                fixture = (owner.examples.get("fixtures") or {}).get(name)
                if fixture is None:
                    raise NotExecutable("fixture %s 不存在" % step["use"])
                result.extend(self.expand(fixture.get("steps"), depth + 1, owner))
            else:
                result.append((step, spec))
        return result

    def spec_of(self, step, spec):
        return self.resolve(step["run"], spec)[0] if "run" in step else spec

    def actor(self, name):
        if name is None or name == "anonymous":
            return None
        if name not in self.actors:
            raise NotExecutable("操作者 %s 不在 actors" % name)
        return self.actors[name]

    def start(self, start=None):
        """開始時鐘，並交給接上的程式。start 沒有給時用 spec-profile.yaml 的 clock_start。"""
        start = start or self.spec.profile.get("clock_start")
        if start is None:
            raise NotExecutable("沒有給開始的時間，spec-profile.yaml 也沒有 clock_start")
        self.clock = Clock(start)
        self.adapter.start_clock(self.clock)
        return self.clock

    def use(self, *fixtures):
        """依序執行 fixture。有一步被拒絕就是失敗；save 的值放進 self.variables。"""
        for step, owner in self.expand([{"use": name} for name in fixtures]):
            outcome = self.execute(step, spec=owner)
            if outcome is None:
                continue
            if outcome["result"] != "SUCCESS":
                raise ExampleFailure("fixture 的步驟被拒絕：%s %s %s" % (
                    step.get("run") or "http", outcome.get("status"), outcome.get("message")))
            for variable, path in (step.get("save") or {}).items():
                self.variables[variable] = save_value(outcome["output"], path)

    def execute(self, step, variables=None, spec=None):
        """執行一步。variables 沒有給時用 self.variables。"""
        variables = self.variables if variables is None else variables
        spec = spec or self.spec
        if self.clock is None:
            raise NotExecutable("還沒有開始時鐘：先呼叫 start()")
        if "advance" in step:
            self.clock.now = self.clock.now + parse_duration(step["advance"])
            return None
        if "port" in step:
            name = step["port"]
            if name.count(".") == 2:
                name = self.resolve(name, spec)[1]
            self.adapter.port(name, substitute(step.get("returns"), variables))
            return None
        actor_name = step.get("as")
        if "http" in step:
            return self.adapter.http(substitute(step["http"], variables), actor_name, self.actor(actor_name), spec)
        name = step.get("run")
        if name is None:
            raise NotExecutable("步驟要是 run、use、advance、port、http 其中一種：%s" % _show(step))
        spec, name = self.resolve(name, spec)
        values = substitute(step.get("input") or {}, variables)
        outcome = self.adapter.call(name, values, actor_name, self.actor(actor_name), spec)
        if not isinstance(outcome, dict) or outcome.get("result") not in ("SUCCESS", "REJECTED"):
            raise NotExecutable("%s 的 call 要回傳 success(...) 或 rejected(...)" % type(self.adapter).__name__)
        return outcome


_Run = Steps  # 0.23.0 以前的名稱，下一版移除


def run_example(spec, example, adapters):
    """執行一個範例。不符合時丟 ExampleFailure，沒辦法執行時丟 NotExecutable。

    adapters：{規格目錄: Adapter 的子類別}，或直接給一個子類別。
    """
    factory = adapters.get(spec.directory) if isinstance(adapters, dict) else adapters
    if factory is None:
        raise NotExecutable("規格目錄 %s 沒有接上的程式" % spec.directory)
    adapter = factory(spec)
    try:
        _run_example(spec, example, adapter)
    finally:
        adapter.close()


def _run_example(spec, example, adapter):
    run = Steps(spec, adapter)
    start = substitute((example.get("clock") or {}).get("start"), {}) or spec.profile.get("clock_start")
    if start is None:
        raise NotExecutable("範例沒有 clock.start，spec-profile.yaml 也沒有 clock_start")
    run.start(start)
    variables = run.variables
    expectations = spec.examples.get("expectations")
    name = example["name"]

    def run_steps(steps, label):
        for index, (step, owner) in enumerate(run.expand(steps)):
            outcome = run.execute(step, variables, owner)
            if outcome is None:
                continue
            where = "%s %s 第 %d 步（%s）" % (name, label, index + 1, step.get("run") or "http")
            if outcome["result"] != "SUCCESS" and "expect" not in step:
                raise ExampleFailure("%s：準備步驟被拒絕：%s %s" % (where, outcome.get("status"), outcome.get("message")))
            for variable, path in (step.get("save") or {}).items():
                variables[variable] = save_value(outcome["output"], path)
            if "expect" in step:
                owner = run.spec_of(step, owner)
                check_assertions(step["expect"], outcome, where, owner,
                                 expectations if owner is spec else owner.examples.get("expectations"), variables)

    if RECORDER is not None:
        RECORDER.example, RECORDER.phase = "%s/%s" % (spec.directory, name), "given"
    run_steps(example.get("given"), "given")
    when = example.get("when")
    if not when:
        raise NotExecutable("%s 沒有 when" % name)
    before = adapter.snapshot()
    if RECORDER is not None:
        RECORDER.phase = "when"
    outcome = run.execute(when, variables)
    if RECORDER is not None:
        RECORDER.phase = "observe"
    if outcome is None:
        raise NotExecutable("%s 的 when 要是 run 或 http" % name)
    if outcome["result"] == "SUCCESS":
        for variable, path in (when.get("save") or {}).items():
            variables[variable] = save_value(outcome["output"], path)
    elif not adapter.rejection_changed_ok(before, adapter.snapshot(), outcome):
        raise ExampleFailure("%s：被拒絕的操作改變了資料" % name)
    check_assertions(example.get("then"), outcome, "%s then" % name, spec, expectations, variables)
    run_steps(example.get("observe"), "observe")


# ---------- 指令 ----------

def load_adapters(path):
    module_spec = importlib.util.spec_from_file_location("harness_adapters", path)
    module = importlib.util.module_from_spec(module_spec)
    sys.path.append(os.path.dirname(os.path.abspath(path)))  # 放最後面：檔名不會蓋掉標準函式庫
    module_spec.loader.exec_module(module)
    adapters = getattr(module, "ADAPTERS", None)
    if not isinstance(adapters, dict):
        raise NotExecutable("%s 要有 ADAPTERS = {規格目錄: Adapter 的子類別}" % path)
    return adapters


def main(argv=None):
    parser = argparse.ArgumentParser(description="執行規格的範例")
    parser.add_argument("--specs", default="specs")
    parser.add_argument("--adapters", required=True, help="有 ADAPTERS 的 Python 檔")
    parser.add_argument("--only", help="只執行名稱裡有這段字的範例")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        adapters = load_adapters(args.adapters)
        cases = example_cases(args.specs)
    except (NotExecutable, OSError, yaml.YAMLError) as error:
        print("無法執行：%s" % error)
        return 2
    counts = {"通過": 0, "未通過": 0, "無法執行": 0}
    for test_id, spec, example in cases:
        if args.only and args.only not in test_id:
            continue
        try:
            run_example(spec, example, adapters)
            result, detail = "通過", ""
        except ExampleFailure as error:
            result, detail = "未通過", str(error)
        except NotExecutable as error:
            result, detail = "無法執行", str(error)
        counts[result] += 1
        print("[%s] %s%s" % (result, test_id, "　" + detail if detail else ""))
    total = sum(counts.values())
    print("")
    print("範例 %d 個：通過 %d、未通過 %d、無法執行 %d" % (total, counts["通過"], counts["未通過"], counts["無法執行"]))
    if total == 0:
        print("結果：無法執行（沒有任何範例）")
        return 2
    if counts["未通過"]:
        print("結果：未通過")
        return 1
    if counts["無法執行"]:
        print("結果：無法執行")
        return 2
    print("結果：通過")
    return 0


if os.environ.get("HARNESS_APIDOC_RECORD"):
    start_recording(os.environ["HARNESS_APIDOC_RECORD"])


if __name__ == "__main__":
    # 接上的程式會 import spec_runner：讓它拿到同一份，否則錄製會分成兩份
    sys.modules.setdefault("spec_runner", sys.modules[__name__])
    sys.exit(main())
