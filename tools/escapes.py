#!/usr/bin/env python3
"""漏網紀錄：檢查格式，列出還沒有回應的。

「漏網」是檢查全部通過，問題卻是由人發現的。每一筆都要有回應：補上檢查、修改規格，
或由負責人決定不檢查並寫明改由誰看。

用法：
    python escapes.py --file docs/escapes.yaml --decision-log law/decision-log.md
    python escapes.py --file docs/escapes.yaml --decision-log backend=../backend/law/decision-log.md \\
                      --decision-log frontend=../frontend/law/decision-log.md
    python escapes.py --file docs/escapes.yaml --table      # 另外印成表格

檔案的格式：

    escapes:
      - id: E-01
        found: 2026-12-28                # 發現的日期
        what: 發生什麼事
        found_by: 誰或怎麼發現的
        why_missed: 檢查為什麼沒有擋到     # 不知道就寫「還沒查」
        fix: 怎麼修的                     # 可以沒有
        responses:                        # 可以沒有：還沒有回應
          - kind: check                   # check 補上檢查、law 修改規格、not_checked 決定不檢查
            what: 做了什麼
            status: done                  # done 已回應、open 還沒回應
            decision: D-061               # done 一定要有
            log: backend                  # 有好幾份裁決紀錄時，寫是哪一份
            watched_by: 改由誰看          # not_checked 一定要有

格式不對、編號重複、裁決不存在是錯誤（結束碼 1）。還沒回應的只列出，不算錯誤。
"""
import argparse
import datetime
import os
import re
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

KINDS = {"check": "補上檢查", "law": "修改規格", "not_checked": "決定不檢查"}
STATUSES = {"done": "已回應", "open": "還沒回應"}
ENTRY_REQUIRED = ("id", "found", "what", "found_by", "why_missed")
ENTRY_KEYS = set(ENTRY_REQUIRED) | {"fix", "responses", "note"}
RESPONSE_KEYS = {"kind", "what", "status", "decision", "log", "watched_by"}
ESCAPE_ID = re.compile(r"E-\d+$")
DECISION_ID = re.compile(r"D-\d+$")
DECISION_HEADING = re.compile(r"(?m)^#+[ \t]*(D-\d+)\b")


class NotEvaluated(Exception):
    pass


def use_utf8():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_logs(specs):
    """--decision-log 的值：「路徑」或「名稱=路徑」。回傳 {名稱: 裁決編號的集合}；沒有名稱的記成 ''。

    路徑可以用逗號接好幾個，也可以是目錄（一筆裁決一個 D-<編號>.md）：「backend=law/decision-log.md,law/decisions」。
    """
    logs = {}
    for spec in specs:
        name, _, path = spec.rpartition("=") if "=" in spec and not os.path.exists(spec.split(",")[0]) else ("", "", spec)
        if name in logs:
            raise NotEvaluated("裁決紀錄的名稱重複：%s" % (name or "（沒有名稱）"))
        found = set()
        for part in path.split(","):
            if os.path.isdir(part):
                files = [os.path.join(part, f) for f in sorted(os.listdir(part)) if re.match(r"^D-\d+\.md$", f)]
            elif os.path.isfile(part):
                files = [part]
            else:
                raise NotEvaluated("找不到裁決紀錄 %s" % part)
            for file in files:
                found |= set(DECISION_HEADING.findall(read(file)))
        logs[name] = found
    if len(logs) > 1 and "" in logs:
        raise NotEvaluated("有好幾份裁決紀錄時，每一份都要有名稱：--decision-log 名稱=路徑")
    return logs


def as_date(value):
    if isinstance(value, datetime.datetime):
        return None
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, str):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError:
            return None
    return None


def filled(value):
    return isinstance(value, str) and value.strip() != ""


def check_response(where, response, logs, errors):
    """回傳這個回應是不是已回應。"""
    if not isinstance(response, dict):
        errors.append("%s：要是對應表" % where)
        return False
    for key in sorted(str(k) for k in set(response) - RESPONSE_KEYS):
        errors.append("%s：不認得的欄位 %s" % (where, key))
    kind, status = response.get("kind"), response.get("status")
    if kind not in KINDS:
        errors.append("%s：kind 要是 %s 其中一個" % (where, "、".join(KINDS)))
    if status not in STATUSES:
        errors.append("%s：status 要是 %s 其中一個" % (where, "、".join(STATUSES)))
    if not filled(response.get("what")):
        errors.append("%s：要有 what" % where)
    if kind == "not_checked" and not filled(response.get("watched_by")):
        errors.append("%s：決定不檢查的，要用 watched_by 寫明改由誰看" % where)
    decision, log = response.get("decision"), response.get("log")
    if decision is None:
        if status == "done":
            errors.append("%s：已回應的要有 decision（裁決編號）" % where)
        if log is not None:
            errors.append("%s：沒有 decision，不需要 log" % where)
    elif not isinstance(decision, str) or not DECISION_ID.match(decision):
        errors.append("%s：decision 要是裁決編號，例如 D-012" % where)
    elif logs:
        if log is None and len(logs) > 1:
            errors.append("%s：有好幾份裁決紀錄，要用 log 寫是哪一份（%s）" % (where, "、".join(sorted(logs))))
        elif log is not None and log not in logs:
            errors.append("%s：沒有名稱是 %s 的裁決紀錄" % (where, log))
        else:
            known = logs[log if log is not None else next(iter(logs))]
            if decision not in known:
                errors.append("%s：裁決 %s 不在裁決紀錄%s" % (where, decision, " " + log if log else ""))
    return status == "done"


def check(doc, logs, today):
    """回傳（錯誤, 還沒回應的, 筆數）。還沒回應的每一項是（編號, 天數, 原因）。"""
    errors, waiting = [], []
    entries = doc.get("escapes") if isinstance(doc, dict) else None
    if not isinstance(entries, list):
        return ["最上層要有 escapes，而且是清單"], [], 0
    for key in sorted(str(k) for k in set(doc) - {"escapes"}):
        errors.append("最上層：不認得的欄位 %s" % key)
    seen = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append("第 %d 筆：要是對應表" % (index + 1))
            continue
        name = entry.get("id")
        where = name if isinstance(name, str) else "第 %d 筆" % (index + 1)
        if not isinstance(name, str) or not ESCAPE_ID.match(name):
            errors.append("%s：id 要是 E- 加數字，例如 E-01" % where)
        elif name in seen:
            errors.append("%s：編號重複" % where)
        seen.add(name)
        for key in sorted(str(k) for k in set(entry) - ENTRY_KEYS):
            errors.append("%s：不認得的欄位 %s" % (where, key))
        for key in ENTRY_REQUIRED[2:]:
            if not filled(entry.get(key)):
                errors.append("%s：要有 %s%s" % (where, key, "；不知道就寫「還沒查」" if key == "why_missed" else ""))
        found = as_date(entry.get("found"))
        if found is None:
            errors.append("%s：found 要是日期，例如 2026-12-28" % where)
        elif found > today:
            errors.append("%s：found 是未來的日期" % where)
        responses = entry.get("responses")
        if responses is None:
            responses = []
        if not isinstance(responses, list):
            errors.append("%s：responses 要是清單" % where)
            responses = []
        done = [check_response("%s 的第 %d 個回應" % (where, number + 1), response, logs, errors)
                for number, response in enumerate(responses)]
        if found is not None and not (done and all(done)):
            reason = "沒有回應" if not done else "%d 個回應裡 %d 個還沒回應" % (len(done), done.count(False))
            waiting.append((where, (today - found).days, reason))
    return errors, waiting, len(entries)


def cell(value):
    return " ".join(str(value if value is not None else "").split()).replace("|", "\\|")


def table(doc):
    lines = ["| 編號 | 發現 | 發生什麼事 | 怎麼發現的 | 為什麼沒有擋到 | 怎麼修的 | 回應 |", "|---|---|---|---|---|---|---|"]
    for entry in doc["escapes"]:
        responses = []
        for response in entry.get("responses") or []:
            ref = " ".join(filter(None, [response.get("log"), response.get("decision")]))
            watched = "，改由 %s 看" % response["watched_by"] if response.get("watched_by") else ""
            responses.append("%s（%s%s）：%s%s" % (KINDS[response["kind"]], STATUSES[response["status"]],
                                                 "，" + ref if ref else "", response["what"], watched))
        lines.append("| " + " | ".join(cell(v) for v in (
            entry["id"], entry["found"], entry["what"], entry["found_by"], entry["why_missed"],
            entry.get("fix"), "<br>".join(responses) or "還沒有回應")) + " |")
    return lines


def run(path, log_specs, today, as_table):
    if yaml is None:
        raise NotEvaluated("需要 PyYAML（pip install PyYAML）")
    if not os.path.isfile(path):
        raise NotEvaluated("找不到漏網紀錄 %s" % path)
    try:
        doc = yaml.safe_load(read(path))
    except yaml.YAMLError as error:
        raise NotEvaluated("%s 不是合法的 YAML：%s" % (path, str(error).splitlines()[0]))
    logs = load_logs(log_specs)
    errors, waiting, count = check(doc, logs, today)
    report = ["漏網紀錄：%d 筆，還沒回應 %d 筆，問題 %d 個" % (count, len(waiting), len(errors))]
    if not logs:
        report.append("注意：沒有給 --decision-log，裁決存不存在沒有核對")
    report.extend("  [問題] %s" % error for error in errors)
    report.extend("  [還沒回應] %s：已經 %d 天，%s" % item for item in waiting)
    if as_table and not errors:
        report.append("")
        report.extend(table(doc))
    report.append("")
    report.append("結果：%s" % ("未通過" if errors else "通過"))
    return not errors, report


def main(argv=None):
    use_utf8()
    parser = argparse.ArgumentParser(description="漏網紀錄：檢查格式，列出還沒有回應的")
    parser.add_argument("--file", required=True, help="漏網紀錄，例如 docs/escapes.yaml")
    parser.add_argument("--decision-log", action="append", default=[], metavar="[名稱=]路徑",
                        help="裁決紀錄；有好幾份時每一份都要有名稱")
    parser.add_argument("--today", help="今天的日期（預設：系統日期）")
    parser.add_argument("--table", action="store_true", help="另外印成表格")
    args = parser.parse_args(argv)
    try:
        today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
        passed, report = run(args.file, args.decision_log, today, args.table)
    except (NotEvaluated, ValueError) as error:
        print("無法執行：%s" % error)
        return 2
    print("\n".join(report))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
