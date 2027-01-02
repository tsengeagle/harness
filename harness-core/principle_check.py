#!/usr/bin/env python3
"""設計的原則：檢查原則的格式、出處與例子，以及文件裡的原則對照表。

原則是設計的時候讀的（需求書、示意圖、規格）。機器看不懂設計有沒有照做，這裡只檢查看得到的部分。

用法：
    python principle_check.py --repo . [--principles law/principles] [--rules law/rules]
                              [--manifest law/manifest.txt] [--escapes <漏網紀錄>]
                              [--docs docs --docs specs-ui] [--directions harness-core/directions.yaml]

一條原則是一個目錄：

    law/principles/P-02/
      principle.yaml
        id: P-02
        title: 清單頁的工具列固定，只有表格自己捲
        since: 2026-12-30                # 從哪一天開始算數；比這天早的文件不用對照它
        scope: [畫面]                     # 適用範圍，自己取名，例如 畫面、架構、資料
        rule: 要求什麼
        why: 為什麼
        sources:                          # 至少一個
          - D-070                         # 裁決
          - E-04                          # 漏網
          - { said: 負責人的原話, date: 2026-12-30 }
        check: 一個可以回答是或不是的問題
        examples: [GitLab 使用者, app/routes/release.py]   # 系統裡照做的；寫路徑的要存在，而且不可以是已知違規
        rules: [R-02]                     # 對應的機器規則，可以沒有
        from: [G-02]                      # 來自 harness 的哪個方向，可以沒有（專案自己才有的原則）
      bad/…                               # 不合格的例子，至少一個檔案（模擬畫面、圖、程式片段都可以）
      good/…                              # 合格的例子，至少一個檔案

文件裡的原則對照表（--docs 底下有「## 原則對照」這個標題的 .md 才檢查）：

    ## 原則對照

    適用範圍：畫面
    對照日期：2026-12-30

    | 原則 | 結果 | 說明 |
    |---|---|---|
    | P-02 工具列固定 | 照做 | 圖 r07：搜尋與「確認」在表格上方 |
    | P-04 單一入口 | 不照做 | 理由……，見題目 2 |

適用範圍符合、而且對照日期當天已經算數的原則，每一條都要有一列。結果是「照做」「不照做」「不適用」，說明不可以空白。

harness 的方向（harness-core/directions.yaml，有這個檔案才檢查）：每一個方向，專案都要在
<原則的目錄>/directions.yaml 回答採用或不採用：

    directions:
      G-06: { adopt: [P-06] }                                    # 採用：指到原則或規則
      G-02: { decline: 後端沒有畫面，由前端採用, decision: D-066 }   # 不採用：理由與裁決

採用的原則要寫 from 指回方向；原則寫了 from 的方向，答案也要列它。

有問題時結束碼 1；無法執行（找不到目錄、缺 PyYAML）是 2。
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

PRINCIPLE_ID = re.compile(r"P-\d+$")
SOURCE_ID = re.compile(r"[DE]-\d+$")
RULE_ID = re.compile(r"R-\d+$")
DIRECTION_ID = re.compile(r"G-\d+$")
DECISION_ID = re.compile(r"D-\d+$")
ANSWERS_NAME = "directions.yaml"
HEADING = re.compile(r"(?m)^#+[ \t]*(D-\d+)\b")
KEYS = {"id", "title", "since", "scope", "rule", "why", "sources", "check", "examples", "rules", "from"}
REQUIRED = ("id", "title", "since", "scope", "rule", "why", "sources", "check", "examples")
RESULTS = ("照做", "不照做", "不適用")
TABLE_HEADING = re.compile(r"(?m)^##[ \t]*原則對照[ \t]*$")
NEXT_HEADING = re.compile(r"(?m)^#{1,2}[ \t]+\S")
SKIPPED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
KNOWN_NAME = "known-violations.txt"


class NotEvaluated(Exception):
    pass


def use_utf8():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def strings(value):
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v.strip() for v in value)


def as_date(value):
    if isinstance(value, datetime.datetime):
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value).strip())
    except ValueError:
        return None


def load_yaml(path, what):
    try:
        return yaml.safe_load(read(path))
    except yaml.YAMLError as error:
        raise NotEvaluated("%s不是合法的 YAML：%s" % (what, str(error).splitlines()[0]))


def ruling_files(repo, manifest_text):
    """清冊 @decision-dir 指的目錄裡的裁決檔（一筆裁決一個 D-<編號>.md）的內容。沒有這個指示時是空的。"""
    for line in manifest_text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "@decision-dir":
            folder = os.path.join(repo, parts[1])
            names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
            return [read(os.path.join(folder, name)) for name in names if re.match(r"^D-\d+\.md$", name)]
    return []


def decisions(repo, manifest_rel):
    """律法清冊 @decision-log 與 @decision-dir 指到的裁決編號；沒有清冊或沒有指示時回傳 None（不核對）。"""
    manifest = os.path.join(repo, manifest_rel)
    if not os.path.isfile(manifest):
        return None
    for line in read(manifest).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == "@decision-log":
            path = os.path.join(repo, parts[1])
            if not os.path.isfile(path):
                raise NotEvaluated("清冊的裁決紀錄 %s 不存在" % parts[1])
            texts = [read(path)] + ruling_files(repo, read(manifest))
            return {number for text in texts for number in HEADING.findall(text)}
    return None


def escapes(path):
    if path is None:
        return None
    if not os.path.isfile(path):
        raise NotEvaluated("找不到漏網紀錄 %s" % path)
    doc = load_yaml(path, "漏網紀錄")
    entries = doc.get("escapes") if isinstance(doc, dict) else None
    return {e.get("id") for e in entries if isinstance(e, dict)} if isinstance(entries, list) else set()


def rule_sources(repo, rules_rel):
    """{規則編號: 它寫的出處}；沒有規則的目錄時是空的。"""
    root, found = os.path.join(repo, rules_rel), {}
    if not os.path.isdir(root):
        return found
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name, "rule.yaml")
        if RULE_ID.match(name) and os.path.isfile(path):
            try:
                doc = yaml.safe_load(read(path))
            except yaml.YAMLError:
                doc = None
            sources = doc.get("sources") if isinstance(doc, dict) else None
            found[name] = [s for s in sources if isinstance(s, str)] if isinstance(sources, list) else []
    return found


def register_files(path):
    """登記檔和它旁邊「一筆裁決一個檔案」的那幾份：<登記檔>.d/D-<編號>.txt（0.26.0）。回傳存在的檔案。"""
    found = [path] if os.path.isfile(path) else []
    folder = os.path.splitext(path)[0] + ".d"
    if os.path.isdir(folder):
        found += [os.path.join(folder, name) for name in sorted(os.listdir(folder))
                  if re.match(r"^D-\d+\.txt$", name)]
    return found


def known_violations(repo, rules_rel):
    found = set()
    for path in register_files(os.path.join(repo, rules_rel, KNOWN_NAME)):
        for line in read(path).splitlines():
            parts = line.split("#")[0].split()
            if len(parts) == 2:
                found.add(parts[1].replace("\\", "/"))
    return found


def has_file(folder):
    for _, _, files in os.walk(folder):
        if files:
            return True
    return False


class Principle:
    def __init__(self, folder, name):
        self.name, self.folder, self.problems = name, folder, []
        self.doc, self.since, self.scope = {}, None, []
        path = os.path.join(folder, "principle.yaml")
        if not os.path.isfile(path):
            self.problems.append("沒有 principle.yaml")
            return
        try:
            doc = yaml.safe_load(read(path))
        except yaml.YAMLError as error:
            self.problems.append("principle.yaml 不是合法的 YAML：%s" % str(error).splitlines()[0])
            return
        if not isinstance(doc, dict):
            self.problems.append("principle.yaml 要是一組欄位")
            return
        self.doc = doc
        self.check_format()

    @property
    def title(self):
        return str(self.doc.get("title") or "")

    def check_format(self):
        doc, problems = self.doc, self.problems
        for key in REQUIRED:
            if key not in doc:
                problems.append("缺少 %s" % key)
        for key in sorted(set(doc) - KEYS, key=str):
            problems.append("不認得的欄位 %s" % key)
        if "id" in doc and doc["id"] != self.name:
            problems.append("id 是 %s，和目錄的名稱 %s 不同" % (doc["id"], self.name))
        for key in ("title", "rule", "why", "check"):
            if key in doc and not (isinstance(doc[key], str) and doc[key].strip()):
                problems.append("%s 不可以空白" % key)
        if "since" in doc:
            self.since = as_date(doc["since"])
            if self.since is None:
                problems.append("since 要是日期，例如 2026-12-30")
        if "scope" in doc:
            if strings(doc["scope"]):
                self.scope = [s.strip() for s in doc["scope"]]
            else:
                problems.append("scope 至少一個適用範圍")
        if "examples" in doc and not strings(doc["examples"]):
            problems.append("examples 至少一個系統裡照做的例子")
        if "rules" in doc and doc["rules"] not in (None, []) and not (
                strings(doc["rules"]) and all(RULE_ID.match(r) for r in doc["rules"])):
            problems.append("rules 是規則編號的清單，例如 [R-02]")
        if "from" in doc and doc["from"] not in (None, []) and not (
                strings(doc["from"]) and all(DIRECTION_ID.match(g) for g in doc["from"])):
            problems.append("from 是方向編號的清單，例如 [G-02]")
        if "sources" in doc:
            sources = doc["sources"]
            if not (isinstance(sources, list) and sources):
                problems.append("sources 至少一個出處")
            else:
                for source in sources:
                    if isinstance(source, str) and SOURCE_ID.match(source):
                        continue
                    if isinstance(source, dict) and set(source) == {"said", "date"} and isinstance(source["said"], str) \
                            and source["said"].strip() and as_date(source["date"]):
                        continue
                    problems.append("出處 %s 看不懂：寫裁決（D-xxx）、漏網（E-xx），或 {said: 原話, date: 日期}" % (source,))
        for kind, label in (("bad", "不合格"), ("good", "合格")):
            folder = os.path.join(self.folder, kind)
            if not (os.path.isdir(folder) and has_file(folder)):
                problems.append("%s/ 要有至少一個%s的例子" % (kind, label))

    def rules(self):
        value = self.doc.get("rules")
        return [r for r in value if isinstance(r, str)] if isinstance(value, list) else []

    def origins(self):
        value = self.doc.get("from")
        return [g for g in value if isinstance(g, str)] if isinstance(value, list) else []

    def check_sources(self, known_decisions, known_escapes, notes):
        sources = self.doc.get("sources")
        for source in sources if isinstance(sources, list) else []:
            if not (isinstance(source, str) and SOURCE_ID.match(source)):
                continue
            known = known_decisions if source.startswith("D-") else known_escapes
            if known is None:
                notes.add("沒有給%s，%s 開頭的出處沒有核對" % (("律法清冊的裁決紀錄", "D-") if source.startswith("D-")
                                                     else (" --escapes", "E-")))
            elif source not in known:
                self.problems.append("出處 %s 不存在" % source)

    def check_examples(self, repo, violations):
        examples = self.doc.get("examples")
        for example in examples if strings(examples) else []:
            if "/" not in example and "\\" not in example:
                continue  # 頁面或功能的名稱，機器核對不了
            rel = example.replace("\\", "/")
            if not os.path.exists(os.path.join(repo, rel)):
                self.problems.append("例子 %s 不存在" % rel)
            elif rel in violations:
                self.problems.append("例子 %s 登記了已知違規，不可以當範本" % rel)

    def check_rules(self, sources_of):
        mine = self.rules()
        for rule in mine:
            if rule not in sources_of:
                self.problems.append("對應的規則 %s 不存在" % rule)
            elif self.name not in sources_of[rule]:
                self.problems.append("規則 %s 的出處沒有寫 %s" % (rule, self.name))
        for rule, sources in sorted(sources_of.items()):
            if self.name in sources and rule not in mine:
                self.problems.append("規則 %s 的出處寫了 %s，這裡的 rules 沒有列它" % (rule, self.name))


def cells(line):
    line = line.strip()
    if not (line.startswith("|") and line.endswith("|") and len(line) > 1):
        return None
    return [cell.strip() for cell in line[1:-1].split("|")]


def check_table(text, principles):
    """一份文件的原則對照表有什麼問題。principles：{編號: Principle}（格式正確的）。"""
    start = TABLE_HEADING.search(text)
    following = NEXT_HEADING.search(text, start.end())
    section = text[start.end():following.start() if following else len(text)]
    problems, scope, day, rows = [], None, None, {}
    for line in section.splitlines():
        stripped = line.strip()
        if stripped.startswith("適用範圍"):
            scope = [s.strip() for s in re.split(r"[、,，\s]+", stripped.split("：", 1)[-1].split(":", 1)[-1]) if s.strip()]
        elif stripped.startswith("對照日期"):
            day = as_date(stripped.split("：", 1)[-1].split(":", 1)[-1])
            if day is None:
                problems.append("對照日期要是日期，例如 2026-12-30")
        row = cells(line)
        if not row or not row[0].startswith("P-"):
            continue
        key = row[0].split()[0]
        if not PRINCIPLE_ID.match(key):
            problems.append("%s 不是原則的編號" % key)
            continue
        if key in rows:
            problems.append("%s 列了兩次" % key)
            continue
        rows[key] = row
        if key not in principles:
            problems.append("%s 不是現有的原則" % key)
        if len(row) < 3 or row[1] not in RESULTS:
            problems.append("%s 的結果要寫 %s 其中一個" % (key, "、".join(RESULTS)))
        elif not row[2]:
            problems.append("%s 寫了「%s」，說明不可以空白" % (key, row[1]))
    if not scope:
        problems.append("沒有寫「適用範圍：」")
        return problems
    if "對照日期" not in section:
        problems.append("沒有寫「對照日期：」")
    known = {s for p in principles.values() for s in p.scope}
    for name in scope:
        if name not in known:
            problems.append("適用範圍「%s」沒有任何原則用到，現有的是：%s" % (name, "、".join(sorted(known)) or "（沒有）"))
    if day is None:
        return problems
    for key, principle in sorted(principles.items()):
        if set(principle.scope) & set(scope) and principle.since and principle.since <= day and key not in rows:
            problems.append("漏了 %s %s" % (key, principle.title))
    return problems


def load_directions(path):
    """harness 的方向：[(編號, 標題)]。"""
    doc = load_yaml(path, "方向的清單")
    entries = doc.get("directions") if isinstance(doc, dict) else None
    if not isinstance(entries, list) or not entries:
        raise NotEvaluated("方向的清單 %s 要有 directions" % path)
    found = []
    for entry in entries:
        if not (isinstance(entry, dict) and isinstance(entry.get("id"), str) and DIRECTION_ID.match(entry["id"])
                and isinstance(entry.get("title"), str) and entry["title"].strip()):
            raise NotEvaluated("方向的清單 %s 有一筆沒有編號或標題" % path)
        found.append((entry["id"], entry["title"].strip()))
    if len({key for key, _ in found}) != len(found):
        raise NotEvaluated("方向的清單 %s 有重複的編號" % path)
    return found


def check_directions(catalog, answers_path, answers_rel, principles, rules, known_decisions, notes):
    """回傳（每個方向一行, 問題）。principles：{編號: Principle}（目錄裡全部的）；rules：規則的編號。"""
    lines, problems = [], []
    if not os.path.isfile(answers_path):
        return lines, ["沒有 %s：harness 的每個方向都要回答採用或不採用" % answers_rel]
    doc = load_yaml(answers_path, answers_rel)
    answers = doc.get("directions") if isinstance(doc, dict) else None
    if not isinstance(answers, dict):
        return lines, ["%s 要有 directions，一個方向一列" % answers_rel]
    titles = dict(catalog)
    for key in sorted((str(k) for k in answers), key=lambda k: (len(k), k)):
        if key not in titles:
            problems.append("%s 不是現有的方向" % key)
    adopted = {}
    for key, title in catalog:
        answer = answers.get(key)
        if answer is None:
            problems.append("%s %s：沒有答案。寫 adopt 指到原則或規則，或寫 decline 與裁決" % (key, title))
            continue
        if not isinstance(answer, dict) or ("adopt" in answer) == ("decline" in answer) \
                or set(answer) - {"adopt", "decline", "decision"}:
            problems.append("%s 的答案看不懂：寫 {adopt: [P-01]} 或 {decline: 理由, decision: D-001}" % key)
            continue
        if "adopt" in answer:
            targets = answer["adopt"]
            if "decision" in answer or not (strings(targets) and all(PRINCIPLE_ID.match(t) or RULE_ID.match(t) for t in targets)):
                problems.append("%s 的 adopt 是原則或規則編號的清單，例如 [P-01]" % key)
                continue
            adopted[key] = targets
            for target in targets:
                if target.startswith("P-"):
                    if target not in principles:
                        problems.append("%s 採用的 %s 不存在" % (key, target))
                    elif key not in principles[target].origins():
                        problems.append("%s 沒有寫 from: %s" % (target, key))
                elif target not in rules:
                    problems.append("%s 採用的 %s 不存在" % (key, target))
            lines.append("  %s %s：採用 %s" % (key, title, "、".join(targets)))
        else:
            reason, decision = answer.get("decline"), answer.get("decision")
            if not (isinstance(reason, str) and reason.strip() and isinstance(decision, str) and DECISION_ID.match(decision)):
                problems.append("%s 不採用要寫理由與裁決" % key)
                continue
            if known_decisions is None:
                notes.add("沒有給律法清冊的裁決紀錄，D- 開頭的出處沒有核對")
            elif decision not in known_decisions:
                problems.append("%s 的裁決 %s 不存在" % (key, decision))
            lines.append("  %s %s：不採用（%s）%s" % (key, title, decision, reason.strip()))
    for name, principle in sorted(principles.items()):
        for origin in principle.origins():
            if origin not in titles:
                problems.append("%s 寫了來自 %s，它不是現有的方向" % (name, origin))
            elif name not in adopted.get(origin, []) and origin in answers:
                problems.append("%s 寫了來自 %s，%s 的 %s 沒有列它" % (name, origin, answers_rel, origin))
    return lines, problems


def documents(repo, folders):
    for folder in folders:
        root = os.path.join(repo, folder)
        if not os.path.isdir(root):
            raise NotEvaluated("找不到 --docs 指到的目錄 %s" % folder)
        for current, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS)
            for name in sorted(files):
                if name.lower().endswith(".md"):
                    path = os.path.join(current, name)
                    yield os.path.relpath(path, repo).replace(os.sep, "/"), read(path)


def run(repo, principles_rel="law/principles", rules_rel="law/rules", manifest_rel="law/manifest.txt",
        escapes_path=None, docs=(), directions_rel="harness-core/directions.yaml"):
    if yaml is None:
        raise NotEvaluated("需要 PyYAML")
    root = os.path.join(repo, principles_rel)
    if not os.path.isdir(root):
        raise NotEvaluated("找不到原則的目錄 %s" % principles_rel)
    known_decisions, known_escapes = decisions(repo, manifest_rel), escapes(escapes_path)
    sources_of, violations = rule_sources(repo, rules_rel), known_violations(repo, rules_rel)
    report, notes, passed, usable, everyone = [], set(), True, {}, {}
    names = sorted(os.listdir(root), key=lambda n: (len(n), n))
    for name in names:
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        if not PRINCIPLE_ID.match(name):
            report.append("%s/%s：目錄的名稱要是原則的編號，例如 P-01" % (principles_rel, name))
            passed = False
            continue
        principle = Principle(folder, name)
        principle.check_sources(known_decisions, known_escapes, notes)
        principle.check_examples(repo, violations)
        principle.check_rules(sources_of)
        everyone[name] = principle
        if principle.problems:
            passed = False
            report.append("%s/%s %s：問題 %d 個" % (principles_rel, name, principle.title, len(principle.problems)))
            report.extend("  - %s" % problem for problem in principle.problems)
        else:
            usable[name] = principle
            report.append("%s/%s %s：通過（%s）" % (principles_rel, name, principle.title, "、".join(principle.scope)))
    for rule, sources in sorted(sources_of.items()):
        for source in sources:
            if PRINCIPLE_ID.match(source) and not os.path.isdir(os.path.join(root, source)):
                passed = False
                report.append("規則 %s 的出處 %s 不是現有的原則" % (rule, source))
    catalog_path = os.path.join(repo, directions_rel)
    if os.path.isfile(catalog_path):
        catalog = load_directions(catalog_path)
        answers_rel = "%s/%s" % (principles_rel, ANSWERS_NAME)
        lines, problems = check_directions(catalog, os.path.join(root, ANSWERS_NAME), answers_rel, everyone,
                                           set(sources_of), known_decisions, notes)
        report.append("方向：%d 個" % len(catalog))
        report.extend(lines)
        if problems:
            passed = False
            report.extend("  [問題] %s" % problem for problem in problems)
    else:
        notes.add("沒有 %s，harness 的方向沒有核對" % directions_rel)
    checked = 0
    for rel, text in documents(repo, docs):
        if not TABLE_HEADING.search(text):
            continue
        checked += 1
        problems = check_table(text, usable)
        if problems:
            passed = False
            report.append("%s 的原則對照：問題 %d 個" % (rel, len(problems)))
            report.extend("  - %s" % problem for problem in problems)
        else:
            report.append("%s 的原則對照：通過" % rel)
    if docs:
        report.append("有原則對照表的文件：%d 份" % checked)
    report.extend("注意：%s" % note for note in sorted(notes))
    report.append("")
    report.append("結果：%s" % ("通過" if passed else "未通過"))
    return passed, report


def main(argv=None):
    use_utf8()
    parser = argparse.ArgumentParser(description="設計的原則")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--principles", default="law/principles", help="原則的目錄（預設 law/principles）")
    parser.add_argument("--rules", default="law/rules", help="規則的目錄，用來核對原則與規則互相指到")
    parser.add_argument("--manifest", default="law/manifest.txt", help="律法清冊，用它找裁決紀錄")
    parser.add_argument("--escapes", help="漏網紀錄；給了才核對 E-xx 的出處")
    parser.add_argument("--docs", action="append", default=[], help="要找原則對照表的目錄，可以給好幾次")
    parser.add_argument("--directions", default="harness-core/directions.yaml",
                        help="harness 的方向；有這個檔案才檢查專案有沒有每一個都回答")
    args = parser.parse_args(argv)
    try:
        passed, report = run(args.repo, args.principles, args.rules, args.manifest, args.escapes, args.docs, args.directions)
    except NotEvaluated as error:
        print("無法執行：%s" % error)
        return 2
    print("\n".join(report))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
