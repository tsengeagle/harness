#!/usr/bin/env python3
"""API 文件：從規格產生 OpenAPI 與給人讀的網頁（0.27.0）。

    python harness-core/apidoc.py --repo . --out <輸出目錄> [--recorded <錄下來的檔案>]
                                  [--unspecified specs/unspecified-routes.txt] [--routes <路由清單>]
                                  [--title 名稱] [--check]

讀的東西都是規格：specs/http-common.yaml，每個目錄的 http.yaml（路徑、成功的形狀）、usecases.yaml
（做什麼、誰可以呼叫、輸入、會回哪些錯誤）、model.yaml（列舉的值）。文件裡沒有另外手寫的內容。

規格沒有寫的兩件事，用「錄下來的檔案」補：錯誤訊息的文字、路徑以外的輸入放在查詢還是內容，
以及每個端點的例子。那個檔案是執行範例時由 spec_runner.py 錄的（環境變數 HARNESS_APIDOC_RECORD），
是真的送出的請求與收到的回應。沒有給、或某一種結果沒有錄到時，文件照樣產生，缺的地方寫明沒有。

錄到的內容裡，看起來是登入憑證的字串與內部的位址會換成記號再放進文件；規格自己寫了這種東西時不通過。

產生的檔案：openapi.json、index.html，每個規格目錄一頁 <目錄>.html。都不用連外部的資源。

--unspecified 是「還沒有規格的路由」的登記（一行一個「方法 路徑」，# 開頭是註解），列在文件最後。
--routes 給程式實際的路由（寫法相同）時，檢查三件事：每一條路由要嘛有規格、要嘛在登記裡；
登記裡的要真的存在、而且還沒有規格；規格寫的端點程式裡要有。專案的測試也可以直接呼叫 check_routes。

--check 只檢查、不寫檔案。結束代碼：0 通過，1 有問題，2 沒有檢查。
"""
import argparse
import html
import json
import os
import re
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None


class NotEvaluated(Exception):
    """沒辦法產生：規格讀不到、缺少必要的檔案。"""


SCALARS = {
    "id": ({"type": "string"}, "識別碼"),
    "text": ({"type": "string"}, "文字"),
    "zh": ({"type": "string"}, "文字（中文）"),
    "int": ({"type": "integer"}, "整數"),
    "decimal": ({"type": "string"}, "小數（寫成文字）"),
    "boolean": ({"type": "boolean"}, "是／否"),
    "datetime": ({"type": "string", "format": "date-time"}, "時間"),
    "object": ({"type": "object"}, "物件（形狀還沒有立法）"),
}
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# 產生的文件不可以有的東西：登入的憑證、內部的位址
LEAKS = (
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+)?"), "看起來是登入的憑證（JWT）", "<憑證>"),
    (re.compile(r"\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b"), "內部的位址", "<內部的位址>"),
)


def read_yaml(path):
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def normalize(path):
    """路徑參數的名稱不算，結尾的 / 不算：/a/<int:id>/、/a/{loanId} 都是 /a/{}。"""
    path = re.sub(r"<[^>]*>|\{[^}]*\}", "{}", path)
    return re.sub(r"/+", "/", path).rstrip("/") or "/"


def read_routes(path):
    """一行一個「方法 路徑」。回傳 [(方法, 路徑)]；寫錯的行丟 NotEvaluated。"""
    found = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2 or parts[0] not in METHODS or not parts[1].startswith("/"):
                raise NotEvaluated("%s 第 %d 行：要寫成「GET /路徑」" % (path, number))
            found.append((parts[0], parts[1]))
    return found


# ---------- 讀規格 ----------

class Folder:
    """一個規格目錄裡和 API 有關的部分。"""

    def __init__(self, name, path, common, all_enums):
        self.name = name
        self.http = read_yaml(os.path.join(path, "http.yaml"))
        self.usecases_doc = read_yaml(os.path.join(path, "usecases.yaml"))
        self.model = read_yaml(os.path.join(path, "model.yaml")) if os.path.isfile(os.path.join(path, "model.yaml")) else {}
        self.term = self.model.get("term") or self.http.get("aggregate") or name
        self.usecases = {item["name"]: item for item in self.usecases_doc.get("usecases") or []}
        self.guards = {item["id"]: item for item in self.usecases_doc.get("guards") or []}
        self.categories = {item["code"]: item["category"] for item in self.usecases_doc.get("error_codes") or []}
        self.messages = self.http.get("error_messages") or {}
        self.base = self.http.get("base_path", common.get("base_path", ""))
        self.envelope = self.http.get("envelope") or common.get("envelope") or {}
        self.all_enums = all_enums

    def enum(self, name):
        if "." in name:
            folder, short = name.split(".", 1)
            return self.all_enums.get((folder, short))
        return self.all_enums.get((self.name, name))


class Specs:
    def __init__(self, repo, specs_rel="specs"):
        if yaml is None:
            raise NotEvaluated("需要 PyYAML（pip install PyYAML）")
        root = os.path.join(repo, specs_rel)
        common_path = os.path.join(root, "http-common.yaml")
        if not os.path.isfile(common_path):
            raise NotEvaluated("找不到 %s/http-common.yaml" % specs_rel)
        self.specs_rel = specs_rel
        self.common = read_yaml(common_path)
        self.transport = [(item["code"], item["status"]) for item in self.common.get("transport_codes") or []]
        names = sorted(name for name in os.listdir(root) if os.path.isfile(os.path.join(root, name, "http.yaml")))
        enums = {}
        for name in sorted(os.listdir(root)):
            model_path = os.path.join(root, name, "model.yaml")
            if os.path.isfile(model_path):
                for item in read_yaml(model_path).get("enums") or []:
                    values = [value["value"] if isinstance(value, dict) else value for value in item.get("values") or []]
                    enums[(name, item["name"])] = values
        self.folders = [Folder(name, os.path.join(root, name), self.common, enums) for name in names]

    def endpoints(self):
        """每個端點：(目錄, 端點, 完整的路徑)。照目錄、照 http.yaml 裡的順序。"""
        for folder in self.folders:
            for endpoint in folder.http.get("endpoints") or []:
                full = endpoint.get("base_path", folder.base) + endpoint["path"]
                yield folder, endpoint, (full.rstrip("/") or "/") if full != "/" else "/"

    def status_of(self, folder, code):
        for known, status in self.transport:
            if known == code:
                return status
        category = folder.categories.get(code)
        return (self.common.get("status_by_category") or {}).get(category)


# ---------- 形狀 ----------

def schema_of(value, folder, problems, where):
    """http.yaml 的形狀 → JSON Schema。"""
    if isinstance(value, dict):
        properties, required = {}, []
        for key, sub in value.items():
            name = key[:-1] if key.endswith("?") else key
            properties[name] = schema_of(sub, folder, problems, "%s.%s" % (where, name))
            if not key.endswith("?"):
                required.append(name)
        out = {"type": "object", "properties": properties, "additionalProperties": False}
        if required:
            out["required"] = required
        return out
    if isinstance(value, list):
        if len(value) != 1:
            problems.append("%s：清單要剛好寫一個元素的形狀" % where)
            return {"type": "array"}
        return {"type": "array", "items": schema_of(value[0], folder, problems, where + "[]")}
    text = "null" if value is None else str(value).lower() if isinstance(value, bool) else str(value)
    nullable = text.endswith("?")
    text = text[:-1] if nullable else text
    if text in SCALARS:
        out = dict(SCALARS[text][0])
    elif re.fullmatch(r"decimal\(\d+\)", text):
        out = {"type": "string"}
    elif text.startswith("enum "):
        values = folder.enum(text[5:].strip())
        if values is None:
            problems.append("%s：找不到列舉 %s" % (where, text[5:].strip()))
        out = {"type": "string", "enum": list(values or [])}
    elif text.startswith("literal "):
        out = {"const": text[8:]}
    elif text in ("null", "true", "false"):
        out = {"const": json.loads(text)}
    else:
        problems.append("%s：不認得的形狀 %s" % (where, text))
        out = {}
    return {"anyOf": [out, {"type": "null"}]} if nullable else out


def type_words(text, folder):
    """給人看的型別。"""
    text = "null" if text is None else str(text)
    nullable = text.endswith("?")
    text = text[:-1] if nullable else text
    if text in SCALARS:
        words = SCALARS[text][1]
    elif re.fullmatch(r"decimal\(\d+\)", text):
        words = "小數 %s 位（寫成文字）" % text[8:-1]
    elif text.startswith("enum "):
        values = folder.enum(text[5:].strip()) or []
        words = "%s：%s" % (text[5:].strip(), "、".join(str(value) for value in values))
    elif text.startswith("literal "):
        words = "固定是 %s" % text[8:]
    elif text in ("null", "true", "false"):
        words = "固定是 %s" % text
    else:
        match = re.fullmatch(r"(list|set)<(.+)>", text)
        words = "%s 的%s" % (type_words(match.group(2), folder), "清單" if match.group(1) == "list" else "集合（不重複）") if match else text
    return words + "，可以是 null" if nullable else words


def rows_of(value, folder, depth=0, name=None, optional=False):
    """形狀攤平成一列一個欄位：[(深度, 名稱, 型別, 備註)]。"""
    note = "可以沒有" if optional else ""
    if isinstance(value, dict):
        rows = [(depth, name, "物件", note)] if name is not None else []
        for key, sub in value.items():
            rows += rows_of(sub, folder, depth + (name is not None), key.rstrip("?"), key.endswith("?"))
        return rows
    if isinstance(value, list):
        inner = value[0] if len(value) == 1 else None
        if isinstance(inner, (dict, list)):
            rows = [(depth, name, "清單，每一項是物件" if isinstance(inner, dict) else "清單", note)] if name is not None else []
            return rows + rows_of(inner, folder, depth + (name is not None))
        return [(depth, name if name is not None else "（每一項）", "%s 的清單" % type_words(inner, folder), note)]
    return [(depth, name if name is not None else "（整個內容）", type_words(value, folder), note)]


# ---------- 錄下來的請求與回應 ----------

def masked(value, counts):
    """錄到的內容裡，憑證與內部的位址換成記號。counts：{哪一種: 幾處}。"""
    if isinstance(value, dict):
        return {masked(key, counts): masked(sub, counts) for key, sub in value.items()}
    if isinstance(value, list):
        return [masked(item, counts) for item in value]
    if isinstance(value, str):
        for pattern, what, mark in LEAKS:
            value, times = pattern.subn(mark, value)
            if times:
                counts[what] = counts.get(what, 0) + times
    return value


def load_recorded(path, counts=None):
    """{(目錄, 操作, 結果): 一筆}。結果是 SUCCESS 或錯誤代碼。憑證與內部的位址先遮掉。"""
    if not path:
        return {}
    with open(path, encoding="utf-8") as handle:
        document = json.load(handle)
    counts = {} if counts is None else counts
    found = {}
    for item in document.get("recorded") or []:
        item = dict(item, request=masked(item["request"], counts), response=masked(item["response"], counts))
        found[(item["directory"], item["usecase"], item["outcome"])] = item
    for item in document.get("places") or []:       # 輸入放在哪裡：每一次請求都算
        found[(item["directory"], item["usecase"], None)] = item["places"]
    return found


def message_of(entry):
    """錄到的錯誤回應裡，給人看的訊息。"""
    body = (entry or {}).get("response", {}).get("body")
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    for value in ((error.get("message") if isinstance(error, dict) else error), body.get("message")):
        if isinstance(value, str) and value:
            return value
    return None


def shorten(value, keep=2):
    """例子裡很長的清單只留前幾項，後面寫省略了幾筆。"""
    if isinstance(value, dict):
        return {key: shorten(sub, keep) for key, sub in value.items()}
    if isinstance(value, list):
        head = [shorten(item, keep) for item in value[:keep]]
        return head + ["…其餘 %d 筆省略" % (len(value) - keep)] if len(value) > keep else head
    if isinstance(value, str) and len(value) > 300:
        return value[:300] + "…（省略 %d 個字）" % (len(value) - 300)
    return value


# ---------- 整理成文件的內容 ----------

def describe(specs, recorded):
    """回傳 (每個目錄的端點, 問題)。這是 OpenAPI 與網頁共用的內容。"""
    problems, pages, seen = [], [], {}
    for folder, endpoint, full in specs.endpoints():
        where = "%s/http.yaml %s" % (folder.name, endpoint.get("usecase"))
        usecase = folder.usecases.get(endpoint.get("usecase"))
        if usecase is None:
            problems.append("%s：usecases.yaml 沒有這個操作" % where)
            continue
        key = (endpoint["method"], normalize(full))
        if key in seen:
            problems.append("%s：%s %s 已經寫在 %s" % (where, endpoint["method"], full, seen[key]))
            continue
        seen[key] = where
        parameters = re.findall(r"\{([^}]+)\}", full)
        success_entry = recorded.get((folder.name, usecase["name"], "SUCCESS"))
        request = (success_entry or {}).get("request") or {}
        inputs = []
        places = recorded.get((folder.name, usecase["name"], None)) or {}
        for item in usecase.get("input") or []:
            if item["name"] in parameters:
                place = "路徑"
            elif item["name"] in places:
                place = {"query": "查詢", "body": "內容", "form": "表單"}[places[item["name"]]]
            elif item["name"] in (request.get("query") or {}):
                place = "查詢"
            elif isinstance(request.get("body"), dict) and item["name"] in request["body"]:
                place = "內容"
            elif isinstance(request.get("form"), list) and item["name"] in request["form"]:
                place = "表單"
            else:
                place = None        # 規格沒有寫，也沒有錄到
            inputs.append({"name": item["name"], "type": item.get("type"), "required": bool(item.get("required")),
                           "place": place})
        errors = [{"code": code, "status": status, "when": "沒有登入，或登入無效", "rule": "共用", "shared": "all"}
                  for code, status in specs.transport]
        steps = [folder.guards.get(guard_id) or {"id": guard_id} for guard_id in usecase.get("guards") or []]
        for rule in steps + list(usecase.get("rules") or []):
            code = (rule.get("outcome") or {}).get("code")
            if code:
                errors.append({"code": code, "status": specs.status_of(folder, code), "when": rule.get("when") or "",
                               "rule": rule.get("id"), "shared": "folder" if rule in steps else None})
        for error in errors:
            entry = recorded.get((folder.name, usecase["name"], error["code"]))
            error["borrowed"] = None
            if entry is None and error["shared"]:
                # 好幾個端點共用的檢查，範例通常只驗其中一個：借那一個的例子，並寫明是哪一個端點的
                for key in sorted(key for key in recorded if key[2] == error["code"]
                                  and (error["shared"] == "all" or key[0] == folder.name)):
                    entry, error["borrowed"] = recorded[key], "%s 的 %s" % (key[0], key[1])
                    break
            error["example"] = entry
            pattern = folder.messages.get(error["code"])
            error["message"] = message_of(entry) or (("符合：" + pattern) if pattern else None)
            if error["status"] is None:
                problems.append("%s：錯誤代碼 %s 沒有分類，不知道狀態碼" % (where, error["code"]))
        success = endpoint.get("success") or {}
        notes = [(rule.get("id"), rule.get("when") or "", rule.get("text") or "") for rule in usecase.get("rules") or []
                 if (rule.get("outcome") or {}).get("result") == "SUCCESS" and rule.get("text")]
        item = {"folder": folder, "usecase": usecase, "endpoint": endpoint, "method": endpoint["method"], "path": full,
                "inputs": inputs, "errors": errors, "success": success, "notes": notes, "example": success_entry,
                "roles": list((usecase.get("actor") or {}).get("roles") or []), "parameters": parameters}
        if not pages or pages[-1]["folder"] is not folder:
            pages.append({"folder": folder, "items": []})
        pages[-1]["items"].append(item)
    return pages, problems


def check_routes(routes, specs, unspecified):
    """程式的路由、規格的端點、還沒有規格的登記，三邊對不對得上。回傳問題的清單。

    routes、unspecified：[(方法, 路徑)]。路徑參數的名稱與結尾的 / 不算。
    """
    actual = {(method, normalize(path)): (method, path) for method, path in routes}
    listed = {(method, normalize(path)): (method, path) for method, path in unspecified}
    written = {(endpoint["method"], normalize(full)): "%s/http.yaml %s" % (folder.name, endpoint.get("usecase"))
               for folder, endpoint, full in specs.endpoints()}
    problems = []
    for key in sorted(set(actual) - set(written) - set(listed)):
        problems.append("%s %s：程式有這條路由，規格沒有。新的路由要有規格（http.yaml）" % actual[key])
    for key in sorted(set(listed) & set(written)):
        problems.append("%s %s：已經有規格了（%s），請從還沒有規格的登記刪掉" % (listed[key] + (written[key],)))
    for key in sorted(set(listed) - set(actual)):
        problems.append("%s %s：程式已經沒有這條路由，請從還沒有規格的登記刪掉" % listed[key])
    for key in sorted(set(written) - set(actual)):
        problems.append("%s %s：規格寫了這個端點（%s），程式沒有" % (key[0], key[1], written[key]))
    return problems


# ---------- OpenAPI ----------

def envelope_schema(shape, data, folder, problems, where):
    """外殼的形狀；$data 的位置放成功的資料。"""
    if shape == "$data" or shape is None:
        return data
    if isinstance(shape, dict):
        properties, required = {}, []
        for key, sub in shape.items():
            name = key.rstrip("?")
            properties[name] = data if sub == "$data" else schema_of(sub, folder, problems, "%s.%s" % (where, name))
            if not key.endswith("?"):
                required.append(name)
        return {"type": "object", "properties": properties, "required": required}
    return schema_of(shape, folder, problems, where)


def openapi(specs, pages, unspecified, title, version, problems):
    paths = {}
    for page in pages:
        folder = page["folder"]
        for item in page["items"]:
            where = "%s %s" % (folder.name, item["usecase"]["name"])
            own = item["endpoint"].get("envelope") or folder.envelope
            parameters = []
            for field in item["inputs"]:
                if field["place"] in ("路徑", "查詢"):
                    parameters.append({"name": field["name"], "in": "path" if field["place"] == "路徑" else "query",
                                       "required": True if field["place"] == "路徑" else field["required"],
                                       "schema": {"type": "string"}, "description": type_words(field["type"], folder)})
            body = [field for field in item["inputs"] if field["place"] in ("內容", "表單", None)]
            success = item["success"]
            responses = {}
            if "file" in success:
                media = (success.get("file") or {}).get("media_type") or "application/octet-stream"
                responses[str(success["status"])] = {"description": "成功：回應是檔案", "content": {media: {}}}
            elif success.get("redirect"):
                responses[str(success["status"])] = {"description": "成功：轉到別的網址"}
            else:
                shapes = [variant["data"] for variant in success.get("variants") or []] or [success.get("data")]
                schemas = [envelope_schema(own.get("success"), schema_of(shape, folder, problems, where), folder, problems, where)
                           for shape in shapes]
                content = {"schema": schemas[0] if len(schemas) == 1 else {"oneOf": schemas}}
                if item["example"] and "body" in item["example"]["response"]:
                    content["example"] = item["example"]["response"]["body"]
                responses[str(success.get("status"))] = {"description": "成功", "content": {"application/json": content}}
            error_schema = envelope_schema(own.get("error"), {"type": "null"}, folder, problems, where + " 錯誤")
            by_status = {}
            for error in item["errors"]:
                by_status.setdefault(str(error["status"]), []).append(error)
            for status, errors in sorted(by_status.items()):
                lines = ["%s：%s（%s）" % (error["code"], error["when"], error["rule"]) for error in errors]
                examples = {error["code"]: {"value": error["example"]["response"]["body"]} for error in errors
                            if error["example"] and "body" in error["example"]["response"]}
                content = {"schema": error_schema}
                if examples:
                    content["examples"] = examples
                responses.setdefault(status, {"description": "；".join(lines), "content": {"application/json": content}})
            operation = {"operationId": "%s.%s" % (folder.name, item["usecase"]["name"]),
                         "summary": item["usecase"].get("summary") or item["usecase"]["name"],
                         "tags": [folder.name], "responses": responses, "x-roles": item["roles"],
                         "x-usecase": item["usecase"]["name"]}
            if parameters:
                operation["parameters"] = parameters
            if body:
                properties = {field["name"]: {"description": type_words(field["type"], folder)} for field in body}
                required = [field["name"] for field in body if field["required"]]
                schema = {"type": "object", "properties": properties}
                if required:
                    schema["required"] = required
                unknown = any(field["place"] is None for field in body)
                operation["requestBody"] = {"content": {"application/json": {"schema": schema}}}
                if unknown and item["method"] in ("GET", "DELETE"):
                    # 規格沒有寫位置、也沒有錄到：GET 的輸入放查詢
                    del operation["requestBody"]
                    operation["parameters"] = parameters + [
                        {"name": field["name"], "in": "query", "required": field["required"], "schema": {"type": "string"},
                         "description": type_words(field["type"], folder)} for field in body]
                if unknown:
                    operation["x-input-place-unknown"] = [field["name"] for field in body if field["place"] is None]
            paths.setdefault(re.sub(r"\{([^}]+)\}", r"{\1}", item["path"]), {})[item["method"].lower()] = operation
    for method, path in unspecified:
        shown = re.sub(r"<(?:[^:>]*:)?([^>]+)>", r"{\1}", path)
        paths.setdefault(shown, {}).setdefault(method.lower(), {
            "summary": "還沒有規格", "x-unspecified": True, "responses": {"default": {"description": "還沒有規格，沒有保證"}}})
    tags = [{"name": page["folder"].name, "description": page["folder"].term} for page in pages]
    return {"openapi": "3.1.0", "info": {"title": title, "version": version}, "tags": tags, "paths": paths}


# ---------- 網頁 ----------

STYLE = """
:root{--ink:#1c2430;--soft:#5b6675;--line:#d9dee6;--paper:#fff;--wash:#f5f7fa;--ok:#1d6b3a;--bad:#b3261e;--key:#1f4e9c}
*{box-sizing:border-box}body{margin:0;font:15px/1.65 "Noto Sans TC","Microsoft JhengHei",system-ui,sans-serif;color:var(--ink);background:var(--wash)}
main{max-width:1040px;margin:0 auto;padding:28px 24px 64px}a{color:var(--key)}
h1{font-size:26px;margin:0 0 6px}h2{font-size:20px;margin:0 0 4px}h3{font-size:15px;margin:22px 0 8px;color:var(--soft);letter-spacing:.04em}
.crumb{color:var(--soft);font-size:13px;margin-bottom:14px}.lead{color:var(--soft);margin:0 0 22px}
section.endpoint{background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:22px 24px;margin:0 0 22px}
.verb{display:inline-block;font:600 12px/1 ui-monospace,Consolas,monospace;padding:5px 8px;border-radius:4px;background:var(--key);color:#fff;margin-right:8px;vertical-align:2px}
.verb.GET{background:#1d6b3a}.verb.DELETE{background:#b3261e}.verb.PUT,.verb.PATCH{background:#8a5a00}
code,pre{font-family:ui-monospace,Consolas,"Cascadia Mono",monospace;font-size:13px}code{background:var(--wash);padding:1px 5px;border-radius:3px}
.route{font:600 15px ui-monospace,Consolas,monospace;word-break:break-all}
table{width:100%;border-collapse:collapse;margin:0 0 6px;font-size:14px}th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--soft);font-size:13px;background:var(--wash);white-space:nowrap}td.n,td.w{white-space:nowrap}
pre{background:#10151c;color:#e6edf3;padding:12px 14px;border-radius:6px;overflow:auto;margin:6px 0 12px}
.missing{color:var(--bad);font-weight:600}.note{color:var(--soft);font-size:13px}
details{margin:0 0 10px}summary{cursor:pointer}summary b.ok{color:var(--ok)}summary b.bad{color:var(--bad)}
ul.toc{columns:2;padding-left:18px}ul.toc li{break-inside:avoid;margin-bottom:4px}
footer{color:var(--soft);font-size:13px;border-top:1px solid var(--line);margin-top:30px;padding-top:14px}
@media(max-width:720px){ul.toc{columns:1}main{padding:18px 14px 48px}}
"""


def esc(value):
    return html.escape("" if value is None else str(value))


def page(title, body, crumb):
    return ("<!doctype html>\n<html lang=\"zh-Hant\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>%s</title><style>%s</style></head>"
            "<body><main><div class=\"crumb\">%s</div>%s</main></body></html>\n" % (esc(title), STYLE, crumb, body))


def table(headers, rows):
    head = "".join("<th>%s</th>" % esc(text) for text in headers)
    last = len(headers) - 1
    body = "".join("<tr>%s</tr>" % "".join("<td%s>%s</td>" % (' class="n"' if index == 0 else ' class="w"' if index == last and headers[last] in ("備註", "必填", "規則") else "", cell)
                                           for index, cell in enumerate(row)) for row in rows)
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, body)


def exchange(entry):
    """一個例子：送出什麼、收到什麼。"""
    request, response = entry["request"], entry["response"]
    url = request["url"]
    if request.get("query"):
        url += "?" + "&".join("%s=%s" % (key, value) for key, value in request["query"].items())
    lines = ["%s %s" % (request["method"], url)] + ["%s: <…>" % name for name in request.get("headers") or []]
    if "body" in request:
        lines += ["", json.dumps(shorten(request["body"]), ensure_ascii=False, indent=2)]
    elif "raw" in request:
        lines += ["", shorten(request["raw"])]
    elif "too_large" in request:
        lines += ["", "（請求的內容有 %d 個字，太大，沒有錄）" % request["too_large"]]
    elif "form" in request:
        fields = request["form"] if isinstance(request["form"], list) else []
        lines += ["", "（表單：%s）" % ("、".join(fields) or "內容沒有錄")]
    answer = [str(response["status"])]
    if "body" in response:
        answer.append(json.dumps(shorten(response["body"]), ensure_ascii=False, indent=2))
    elif "file" in response:
        answer.append("（檔案，%s，%d 位元組）" % (response.get("content_type") or "沒有寫類型", response["file"]))
    elif "too_large" in response:
        answer.append("（回應有 %d 位元組，太大，沒有錄內容）" % response["too_large"])
    return "<pre>%s</pre><pre>%s</pre>" % (esc("\n".join(lines)), esc("\n".join(answer)))


def endpoint_html(item, anchor):
    folder, usecase, success = item["folder"], item["usecase"], item["success"]
    out = ["<section class=\"endpoint\" id=\"%s\">" % esc(anchor),
           "<h2>%s</h2>" % esc(usecase.get("summary") or usecase["name"]),
           "<p class=\"route\"><span class=\"verb %s\">%s</span>%s</p>" % (item["method"], item["method"], esc(item["path"])),
           "<p class=\"note\">操作：<code>%s</code>%s</p>" % (esc(usecase["name"]), "　只讀取" if usecase.get("kind") == "query" else "")]
    for rule_id, when, text in item["notes"]:
        out.append("<p>%s%s <span class=\"note\">（%s）</span></p>" % (esc(when + "：" if when and when not in ("一律", "其他") else ""),
                                                                     esc(text), esc(rule_id)))
    out.append("<h3>誰可以呼叫</h3>")
    roles = "、".join("<code>%s</code>" % esc(role) for role in item["roles"])
    out.append("<p>%s</p>" % ("角色：" + roles if roles else "<span class=\"note\">規格沒有寫角色。</span>"))
    out.append("<h3>輸入</h3>")
    if item["inputs"]:
        rows = [("<code>%s</code>" % esc(field["name"]),
                 esc(field["place"]) if field["place"] else "<span class=\"note\">規格沒有寫，也沒有錄到</span>",
                 esc(type_words(field["type"], folder)), "是" if field["required"] else "否") for field in item["inputs"]]
        out.append(table(["欄位", "放在哪裡", "型別", "必填"], rows))
        if any(field["place"] != "路徑" for field in item["inputs"]):
            out.append("<p class=\"note\">路徑以外的欄位放在查詢還是內容，規格沒有寫；這裡是照錄下來的請求看的。</p>")
    else:
        out.append("<p class=\"note\">沒有輸入。</p>")
    out.append("<h3>成功：%s</h3>" % esc(success.get("status")))
    if "file" in success:
        out.append("<p>回應是檔案%s。</p>" % esc("（%s）" % success["file"]["media_type"] if (success.get("file") or {}).get("media_type") else ""))
    elif success.get("redirect"):
        out.append("<p>轉到別的網址。</p>")
    else:
        variants = success.get("variants") or [{"name": None, "data": success.get("data")}]
        for variant in variants:
            if variant.get("name"):
                out.append("<p>形狀：<code>%s</code></p>" % esc(variant["name"]))
            rows = [("%s<code>%s</code>" % ("&nbsp;&nbsp;&nbsp;" * depth + ("└ " if depth else ""), esc(name)), esc(kind), esc(note))
                    for depth, name, kind, note in rows_of(variant["data"], folder)]
            out.append(table(["資料的欄位", "型別", "備註"], rows) if rows else "<p class=\"note\">沒有資料。</p>")
    out.append("<h3>會回的錯誤</h3>")
    rows = [("<code>%s</code>" % esc(error["status"]), "<code>%s</code>" % esc(error["code"]), esc(error["when"]),
             esc(error["message"]) if error["message"] else "<span class=\"note\">規格沒有寫，也沒有錄到</span>", esc(error["rule"]))
            for error in item["errors"]]
    out.append(table(["狀態碼", "代碼", "什麼時候", "訊息", "規則"], rows) if rows else "<p class=\"note\">規格沒有寫會回的錯誤。</p>")
    if len(item["errors"]) > 1:
        out.append("<p class=\"note\">判斷的順序照上面由上到下。</p>")
    out.append("<h3>例子</h3>")
    if item["example"]:
        out.append("<details open><summary><b class=\"ok\">成功</b>　<span class=\"note\">範例 %s</span></summary>%s</details>"
                   % (esc(item["example"].get("example")), exchange(item["example"])))
    else:
        out.append("<p class=\"missing\">成功：沒有錄到範例。</p>")
    for error in item["errors"]:
        if error["example"]:
            source = "範例 %s" % error["example"].get("example")
            if error["borrowed"]:
                source = "這個端點沒有自己的範例；這是共用的檢查，例子取自 %s（%s）" % (error["borrowed"], source)
            out.append("<details><summary><b class=\"bad\">%s</b>　%s　<span class=\"note\">%s</span></summary>%s</details>"
                       % (esc(error["code"]), esc(error["when"]), esc(source), exchange(error["example"])))
    absent = [error["code"] for error in item["errors"] if not error["example"]]
    if absent:
        out.append("<p class=\"missing\">沒有錄到範例的錯誤：%s</p>" % "、".join(esc(code) for code in absent))
    out.append("</section>")
    return "\n".join(out)


def render(specs, pages, unspecified, title, has_recording):
    """回傳 {檔名: 內容}。"""
    files, toc, total, absent_total, error_total = {}, [], 0, 0, 0
    source = ("路徑、欄位、狀態碼取自 <code>%s/&lt;目錄&gt;/http.yaml</code>；誰可以呼叫、什麼時候回哪個錯誤取自 <code>usecases.yaml</code>；"
              "例子、訊息的文字、輸入放在哪裡，取自執行規格的範例時錄下來的真實請求與回應。沒有另外手寫的內容。" % esc(specs.specs_rel))
    for group in pages:
        folder, parts, links = group["folder"], [], []
        for item in group["items"]:
            anchor = item["usecase"]["name"]
            parts.append(endpoint_html(item, anchor))
            links.append("<li><a href=\"#%s\"><code>%s %s</code></a>　%s</li>" % (
                esc(anchor), item["method"], esc(item["path"]), esc(item["usecase"].get("summary") or "")))
            total += 1
            error_total += len(item["errors"])
            absent_total += sum(1 for error in item["errors"] if not error["example"])
        body = "<h1>%s</h1><p class=\"lead\">規格目錄 <code>%s/%s</code>，端點 %d 個。</p><ul class=\"toc\">%s</ul>%s<footer>%s</footer>" % (
            esc(folder.term), esc(specs.specs_rel), esc(folder.name), len(group["items"]), "".join(links), "\n".join(parts), source)
        files["%s.html" % folder.name] = page("%s › %s" % (title, folder.term), body,
                                              "<a href=\"index.html\">%s</a> › %s" % (esc(title), esc(folder.term)))
        toc.append("<li><a href=\"%s.html\">%s</a>　<span class=\"note\">%d 個端點</span></li>" % (
            esc(folder.name), esc(folder.term), len(group["items"])))
    lead = "有規格的端點 %d 個，還沒有規格的路由 %d 條。" % (total, len(unspecified))
    body = ["<h1>%s</h1><p class=\"lead\">%s　給工具讀的：<a href=\"openapi.json\">openapi.json</a>（OpenAPI 3.1）</p>" % (esc(title), lead),
            "<h3>有規格的</h3><ul class=\"toc\">%s</ul>" % "".join(toc)]
    if not has_recording:
        body.append("<p class=\"missing\">這一版沒有錄下來的請求與回應：沒有例子，訊息的文字與輸入放在哪裡也看不到。</p>")
    elif absent_total:
        body.append("<p class=\"note\">%d 組「端點與錯誤」裡，%d 組沒有錄到範例，在各頁用紅字標出。</p>" % (error_total, absent_total))
    body.append("<h3>還沒有規格的</h3>")
    if unspecified:
        body.append("<p class=\"note\">這些路由存在，但是沒有規格：欄位、錯誤、行為都沒有保證，也沒有範例在驗。只能減少，新的路由一定要有規格。</p>")
        body.append(table(["方法", "路徑"], [("<code>%s</code>" % esc(method), "<code>%s</code>" % esc(path))
                                            for method, path in sorted(unspecified, key=lambda pair: (pair[1], pair[0]))]))
    else:
        body.append("<p class=\"note\">沒有。每一條路由都有規格。</p>")
    body.append("<footer>%s</footer>" % source)
    files["index.html"] = page(title, "".join(body), esc(title))
    return files


def leaks(files):
    problems = []
    for name, text in sorted(files.items()):
        for pattern, what, _ in LEAKS:
            found = pattern.search(text)
            if found:
                problems.append("%s：有%s（%s…），不可以放進文件。它寫在規格裡，請改規格" % (name, what, found.group(0)[:12]))
    return problems


def build(repo, specs_rel="specs", recorded_path=None, unspecified_path=None, routes_path=None, title="API 文件", version="0"):
    """回傳 ({檔名: 內容}, 問題的清單, 遮掉的 {哪一種: 幾處})。"""
    specs = Specs(repo, specs_rel)
    hidden = {}
    recorded = load_recorded(recorded_path, hidden)
    unspecified = read_routes(unspecified_path) if unspecified_path else []
    pages, problems = describe(specs, recorded)
    document = openapi(specs, pages, unspecified, title, version, problems)
    files = render(specs, pages, unspecified, title, bool(recorded_path))
    files["openapi.json"] = json.dumps(document, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if routes_path:
        problems += check_routes(read_routes(routes_path), specs, unspecified)
    problems += leaks(files)
    return files, problems, hidden


def main(argv=None):
    parser = argparse.ArgumentParser(description="從規格產生 API 文件（OpenAPI 與網頁）")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--specs", default="specs")
    parser.add_argument("--out", help="輸出的目錄；--check 時不用")
    parser.add_argument("--recorded", help="執行範例時錄下來的請求與回應（HARNESS_APIDOC_RECORD 寫的檔案）")
    parser.add_argument("--unspecified", help="還沒有規格的路由的登記")
    parser.add_argument("--routes", help="程式實際的路由，一行一個「方法 路徑」")
    parser.add_argument("--title", default="API 文件")
    parser.add_argument("--version", default="0", help="寫進 openapi.json 的版本")
    parser.add_argument("--check", action="store_true", help="只檢查，不寫檔案")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not args.check and not args.out:
        print("無法檢查：要給 --out，或用 --check")
        return 2
    try:
        files, problems, hidden = build(args.repo, args.specs, args.recorded, args.unspecified, args.routes, args.title, args.version)
    except (NotEvaluated, OSError, ValueError, KeyError, TypeError) as error:
        print("無法檢查：%s" % error)
        return 2
    for problem in problems:
        print("[問題] %s" % problem)
    if problems:
        print("結果：未通過（%d 個問題）" % len(problems))
        return 1
    if not args.check:
        os.makedirs(args.out, exist_ok=True)
        for name, text in files.items():
            with open(os.path.join(args.out, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
    for what, times in sorted(hidden.items()):
        print("錄到的內容裡遮掉了%s：%d 處" % (what, times))
    print("API 文件：%d 個檔案%s" % (len(files), "（只檢查，沒有寫出）" if args.check else "，寫到 %s" % args.out))
    print("結果：通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
