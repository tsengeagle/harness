#!/usr/bin/env python3
"""程式寫法的規則：一條規則＝說明＋固定的檢查＋樣本。

規格與範例守的是「系統做了什麼」；這裡守的是程式的寫法，例如「呼叫外部服務要有等候上限」。

用法：
    python harness-core/rule_check.py --repo . [--rules law/rules] [--manifest law/manifest.txt]
                                      [--escapes <漏網紀錄>]

一條規則是 <rules>/<編號>/ 這個目錄：

    rule.yaml
        id: R-01                         # 和目錄同名
        title: 呼叫外部服務要有等候上限
        sources: [E-01, D-064]           # 至少一個：漏網（E-xx）、裁決（D-xxx）或原則（P-xx）
        why: 為什麼要這條規則
        fix: 違反時怎麼改
        files: ["app/**/*.py"]           # 檢查哪些檔案；* 不跨目錄，** 跨目錄
        exclude: ["app/vendor/**"]       # 可以沒有
        check:
          kind: pattern
          forbid: 'verify\\s*=\\s*False'   # 任何一行符合就是違規；或
          require: '^# 版權'              # 整個檔案沒有任何一行符合就是違規
        # 或
        check:
          kind: command
          run: [python, check.py]        # 在規則的目錄執行，最後多一個引數：要檢查的根目錄
                                         # 每一處違規印一行「路徑:行號」或「路徑:行號: 說明」，路徑相對於根目錄
                                         # 結束碼不是 0 表示檢查程式自己出錯
    samples/bad/…                        # 違規的樣本：檢查一定要指出來
    samples/good/…                       # 合格的樣本：檢查一定不能指出來
                                         # 樣本的路徑要符合 files，例如 samples/bad/app/x.py

每次執行先拿樣本測檢查本身。違規樣本沒有被指出來、或合格樣本被指出來，這條規則就是壞的。

規則建立之前就有的違規登記在 <rules>/known-violations.txt，一行一處：「R-01  app/x.py」。
同一個檔案有兩處就寫兩行。登記的比實際多（修好了沒有刪）或少（多了新的違規）都不通過。
"""
import argparse
import os
import re
import subprocess
import sys

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

RULE_ID = re.compile(r"R-\d+$")
SOURCE_ID = re.compile(r"[DEP]-\d+$")
HEADING = re.compile(r"(?m)^#+[ \t]*(D-\d+)\b")
RULE_KEYS = {"id", "title", "sources", "why", "fix", "files", "exclude", "check"}
REQUIRED = ("id", "title", "sources", "why", "fix", "files", "check")
SKIPPED_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
KNOWN_NAME = "known-violations.txt"
COMMAND_TIMEOUT = 300


class NotEvaluated(Exception):
    pass


def use_utf8():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def glob_regex(pattern):
    """* 不跨目錄，** 跨目錄，? 一個字元。"""
    out, index = "", 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            out += "(?:.*/)?"
            index += 3
        elif pattern.startswith("**", index):
            out += ".*"
            index += 2
        elif pattern[index] == "*":
            out += "[^/]*"
            index += 1
        elif pattern[index] == "?":
            out += "[^/]"
            index += 1
        else:
            out += re.escape(pattern[index])
            index += 1
    return re.compile(out + r"\Z")


def strings(value):
    return isinstance(value, list) and bool(value) and all(isinstance(v, str) and v for v in value)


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
    try:
        doc = yaml.safe_load(read(path))
    except yaml.YAMLError as error:
        raise NotEvaluated("漏網紀錄不是合法的 YAML：%s" % str(error).splitlines()[0])
    entries = doc.get("escapes") if isinstance(doc, dict) else None
    return {e.get("id") for e in entries if isinstance(e, dict)} if isinstance(entries, list) else set()


class Rule:
    def __init__(self, folder, name):
        self.folder, self.name = folder, name
        self.problems = []
        self.doc = {}
        path = os.path.join(folder, "rule.yaml")
        if not os.path.isfile(path):
            self.problems.append("沒有 rule.yaml")
            return
        try:
            doc = yaml.safe_load(read(path))
        except yaml.YAMLError as error:
            self.problems.append("rule.yaml 不是合法的 YAML：%s" % str(error).splitlines()[0])
            return
        if not isinstance(doc, dict):
            self.problems.append("rule.yaml 要是對應表")
            return
        self.doc = doc
        self.check_format()

    def check_format(self):
        doc, problems = self.doc, self.problems
        for key in sorted(str(k) for k in set(doc) - RULE_KEYS):
            problems.append("不認得的欄位 %s" % key)
        for key in REQUIRED:
            if key not in doc:
                problems.append("要有 %s" % key)
        if "id" in doc and doc["id"] != self.name:
            problems.append("id 要和目錄同名（%s）" % self.name)
        for key in ("title", "why", "fix"):
            if key in doc and not (isinstance(doc[key], str) and doc[key].strip()):
                problems.append("%s 要是文字，不能是空的" % key)
        if "sources" in doc and not (strings(doc["sources"]) and all(SOURCE_ID.match(s) for s in doc["sources"])):
            problems.append("sources 至少一個，每一個是漏網（E-xx）、裁決（D-xxx）或原則（P-xx）的編號")
        if "files" in doc and not strings(doc["files"]):
            problems.append("files 要是清單，至少一個樣式")
        if "exclude" in doc and not strings(doc["exclude"]):
            problems.append("exclude 要是清單，至少一個樣式")
        check = doc.get("check")
        if "check" not in doc:
            return
        if not isinstance(check, dict) or check.get("kind") not in ("pattern", "command"):
            problems.append("check.kind 要是 pattern 或 command")
        elif check["kind"] == "pattern":
            for key in sorted(str(k) for k in set(check) - {"kind", "forbid", "require"}):
                problems.append("check 不認得的欄位 %s" % key)
            if ("forbid" in check) == ("require" in check):
                problems.append("pattern 要有 forbid 或 require 其中一個")
            for key in ("forbid", "require"):
                if key in check:
                    try:
                        re.compile(check[key])
                    except (re.error, TypeError):
                        problems.append("check.%s 不是合法的正規表示式" % key)
        else:
            for key in sorted(str(k) for k in set(check) - {"kind", "run"}):
                problems.append("check 不認得的欄位 %s" % key)
            if not strings(check.get("run")):
                problems.append("command 要有 run，是指令與引數的清單")

    def check_sources(self, known_decisions, known_escapes, notes, known_principles=None):
        for source in self.doc.get("sources") or []:
            if source.startswith("P-"):  # 原則：有沒有互相指到由 principle_check.py 檢查，這裡只看存不存在
                if known_principles is None:
                    notes.add("沒有原則的目錄，P- 開頭的出處沒有核對")
                elif source not in known_principles:
                    self.problems.append("出處 %s 不存在" % source)
                continue
            known = known_decisions if source.startswith("D-") else known_escapes
            if known is None:
                notes.add("沒有給%s，%s 開頭的出處沒有核對" % (("律法清冊的裁決紀錄", "D-") if source.startswith("D-")
                                                     else (" --escapes", "E-")))
            elif source not in known:
                self.problems.append("出處 %s 不存在" % source)

    def targets(self, root, skip=None):
        """root 底下符合 files、不符合 exclude 的檔案（相對路徑，用 /）。skip 是不進去的目錄（好幾個）。"""
        wanted = [glob_regex(p) for p in self.doc["files"]]
        unwanted = [glob_regex(p) for p in self.doc.get("exclude") or []]
        found = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRS
                             and os.path.normpath(os.path.join(folder, d)) not in (skip or ()))
            for name in sorted(files):
                rel = os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")
                if any(p.match(rel) for p in wanted) and not any(p.match(rel) for p in unwanted):
                    found.append(rel)
        return found

    def violations(self, root, skip=None):
        """回傳 [(相對路徑, 行號, 說明)]。檢查程式自己出錯時丟 NotEvaluated。"""
        check, files = self.doc["check"], self.targets(root, skip)
        if check["kind"] == "pattern":
            found = []
            pattern = re.compile(check.get("forbid") or check["require"])
            for rel in files:
                lines = read(os.path.join(root, rel)).splitlines()
                hits = [number for number, line in enumerate(lines, 1) if pattern.search(line)]
                if "forbid" in check:
                    found.extend((rel, number, "") for number in hits)
                elif not hits:
                    found.append((rel, 1, "沒有一定要有的寫法"))
            return found
        command = [sys.executable if part in ("python", "python3") else part for part in check["run"]]
        try:
            done = subprocess.run(command + [os.path.abspath(root)], cwd=self.folder, capture_output=True,
                                  timeout=COMMAND_TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise NotEvaluated("檢查程式無法執行：%s" % error)
        if done.returncode != 0:
            tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
            raise NotEvaluated("檢查程式的結束碼是 %d：%s" % (done.returncode, tail[0]))
        wanted, found = set(files), []
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            if not line.strip():
                continue
            matched = re.match(r"(.+?):(\d+)(?::[ \t]*(.*))?$", line.strip())
            if not matched:
                raise NotEvaluated("檢查程式印了看不懂的一行：%s" % line.strip())
            rel = matched.group(1).replace("\\", "/")
            if rel in wanted:
                found.append((rel, int(matched.group(2)), matched.group(3) or ""))
        return sorted(found)

    def check_samples(self):
        """違規樣本一定要被指出來，合格樣本一定不能。"""
        for kind, label in (("bad", "違規"), ("good", "合格")):
            root = os.path.join(self.folder, "samples", kind)
            if not os.path.isdir(root) or not self.targets(root):
                self.problems.append("samples/%s 沒有符合 files 的%s樣本" % (kind, label))
                continue
            try:
                found = self.violations(root)
            except NotEvaluated as error:
                self.problems.append("拿%s樣本測檢查時：%s" % (label, error))
                continue
            if kind == "bad":
                missed = sorted(set(self.targets(root)) - {rel for rel, _, _ in found})
                for rel in missed:
                    self.problems.append("規則壞了：違規樣本 samples/bad/%s 沒有被指出來" % rel)
            else:
                for rel, number, _ in found:
                    self.problems.append("規則壞了：合格樣本 samples/good/%s:%d 被當成違規" % (rel, number))


def register_files(path):
    """登記檔和它旁邊「一筆裁決一個檔案」的那幾份：<登記檔>.d/D-<編號>.txt（0.26.0）。回傳存在的檔案。"""
    found = [path] if os.path.isfile(path) else []
    folder = os.path.splitext(path)[0] + ".d"
    if os.path.isdir(folder):
        found += [os.path.join(folder, name) for name in sorted(os.listdir(folder))
                  if re.match(r"^D-\d+\.txt$", name)]
    return found


def load_known(path):
    """回傳（{(規則, 檔案): 行數}, 問題）。登記檔與旁邊目錄裡的每一份都讀。"""
    counts, problems = {}, []
    for part in register_files(path):
        shown = KNOWN_NAME if part == path else "%s.d/%s" % (os.path.splitext(KNOWN_NAME)[0], os.path.basename(part))
        for number, line in enumerate(read(part).splitlines(), 1):
            text = line.split("#", 1)[0].strip()
            if not text:
                continue
            parts = text.split()
            if len(parts) != 2 or not RULE_ID.match(parts[0]):
                problems.append("%s 第 %d 行：要寫成「R-01  檔案路徑」" % (shown, number))
                continue
            key = (parts[0], parts[1].replace("\\", "/"))
            counts[key] = counts.get(key, 0) + 1
    return counts, problems


def run(repo, rules_rel, manifest_rel, escapes_path, principles_rel="law/principles"):
    if yaml is None:
        raise NotEvaluated("需要 PyYAML（pip install PyYAML）")
    rules_dir = os.path.join(repo, rules_rel)
    if not os.path.isdir(rules_dir):
        raise NotEvaluated("找不到規則的目錄 %s" % rules_rel)
    known_decisions, known_escapes = decisions(repo, manifest_rel), escapes(escapes_path)
    principles_root = os.path.join(repo, principles_rel)
    known_principles = set(os.listdir(principles_root)) if os.path.isdir(principles_root) else None
    known, known_problems = load_known(os.path.join(rules_dir, KNOWN_NAME))
    known_folder = os.path.splitext(KNOWN_NAME)[0] + ".d"      # 登記照裁決分開的目錄，不是規則
    names = sorted(d for d in os.listdir(rules_dir) if os.path.isdir(os.path.join(rules_dir, d)) and d != known_folder)
    report, notes, failed = [], set(), bool(known_problems)
    for name in names:
        where = "%s/%s" % (rules_rel, name)
        if not RULE_ID.match(name):
            report += ["", "%s：問題 1 個" % where, "  [問題] 目錄名稱要是規則的編號，例如 R-01"]
            failed = True
            continue
        rule = Rule(os.path.join(rules_dir, name), name)
        broken = bool(rule.problems)
        if not broken:
            rule.check_sources(known_decisions, known_escapes, notes, known_principles)
            rule.check_samples()
        lines, waived = [], 0
        if not rule.problems:
            try:
                found = rule.violations(repo, skip=(os.path.normpath(rules_dir), os.path.normpath(principles_root)))
            except NotEvaluated as error:
                rule.problems.append(str(error))
                found = []
            by_file = {}
            for rel, number, message in found:
                by_file.setdefault(rel, []).append((number, message))
            for rel in sorted(set(by_file) | {f for (r, f) in known if r == name}):
                actual, allowed = by_file.get(rel, []), known.get((name, rel), 0)
                if len(actual) == allowed:
                    waived += allowed
                elif len(actual) < allowed:
                    lines.append("  [問題] %s：登記了 %d 處已知違規，實際 %d 處。修好的要從 %s 刪掉"
                                 % (rel, allowed, len(actual), KNOWN_NAME))
                else:
                    for number, message in actual:
                        lines.append("  [違規] %s:%d%s" % (rel, number, "　" + message if message else ""))
                    if allowed:
                        lines.append("  [問題] %s：登記了 %d 處已知違規，實際 %d 處，分不出哪些是新的，全部列出"
                                     % (rel, allowed, len(actual)))
            if lines:
                lines.append("  怎麼改：%s" % " ".join(str(rule.doc["fix"]).split()))
        lines = ["  [問題] %s" % p for p in rule.problems] + lines
        failed = failed or bool(lines)
        report += ["", "%s %s：%s，已知違規 %d 處" % (where, rule.doc.get("title") if isinstance(rule.doc.get("title"), str) else "",
                                                 "未通過" if lines else "通過", waived)] + lines
    for key in sorted(k for k in known if k[0] not in names):
        known_problems.append("%s 登記了不存在的規則 %s" % (KNOWN_NAME, key[0]))
        failed = True
    header = ["程式寫法的規則：%d 條" % len(names)]
    if not names:
        header.append("注意：%s 底下還沒有任何規則" % rules_rel)
    header += ["注意：%s" % note for note in sorted(notes)]
    header += ["  [問題] %s" % problem for problem in known_problems]
    return not failed, header + report + ["", "結果：%s" % ("未通過" if failed else "通過")]


def main(argv=None):
    use_utf8()
    parser = argparse.ArgumentParser(description="程式寫法的規則")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--rules", default="law/rules", help="規則的目錄（預設 law/rules）")
    parser.add_argument("--manifest", default="law/manifest.txt", help="律法清冊，用它找裁決紀錄")
    parser.add_argument("--escapes", help="漏網紀錄；給了才核對 E-xx 的出處")
    parser.add_argument("--principles", default="law/principles", help="原則的目錄，用來核對 P-xx 的出處")
    args = parser.parse_args(argv)
    try:
        passed, report = run(args.repo, args.rules, args.manifest, args.escapes, args.principles)
    except NotEvaluated as error:
        print("無法執行：%s" % error)
        return 2
    print("\n".join(report))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
