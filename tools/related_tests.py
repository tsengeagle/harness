#!/usr/bin/env python3
"""依這次改到的檔案，挑出有關的測試檔。

  python tools/related_tests.py                 # 和 origin/main 比，印出要跑哪些測試檔
  python tools/related_tests.py --run           # 印完接著跑（只跑 Python 的；node 的印出指令）
  python tools/related_tests.py --base <別的分支>

全部的測試由 CI 跑（每一張 PR 都會跑）。這支工具只是讓本機不用每次等全部跑完；
CI 沒有綠不算完成。對照不到的檔案 → 跑全部。

對照表在下面的 RULES：由上往下，第一條符合的規則決定那個檔案要跑哪些測試檔。
新增程式檔時要加一條，否則 tools/tests/test_related_tests.py 會失敗。
只用 Python 標準函式庫。
"""
import argparse
import os
import subprocess
import sys

CORE_TESTS = "harness-core/tests"
TOOL_TESTS = "tools/tests"

# 每一次都跑：很快，而且它檢查共用的資料夾裡有沒有內部位址、skill 提到的檔案存不存在
ALWAYS = ["test_skill"]

# node 的測試：名稱 → 指令（要 node；後兩個要相依套件，CI 會裝）
NODE = {
    "manual": "node --test harness-core/manual/manual.test.js",
    "contract": "node --test harness-core/contract/",
    "ui-rules": "node --test harness-core/ui-rules/ui-rules.test.js",
}

# (路徑或以 / 結尾的目錄, 要跑的測試檔, 說明)。測試檔是空的清單時，說明寫為什麼沒有測試。
RULES = [
    # harness-core 的程式
    ("harness-core/law_check.py", ["test_law_check", "test_law_sign", "test_gitlab_template", "test_law_tools",
                                   "test_preflight"], ""),
    ("harness-core/law_approve.py", ["test_law_check", "test_law_sign"], ""),
    ("harness-core/law_sign.py", ["test_law_sign"], ""),
    ("harness-core/principle_check.py", ["test_principle_check", "test_rule_check", "test_rule_templates",
                                         "test_preflight"], ""),
    ("harness-core/rule_check.py", ["test_rule_check", "test_rule_templates", "test_preflight"], ""),
    ("harness-core/pytest_gate.py", ["test_pytest_gate"], ""),
    ("harness-core/spec_lint.py", ["test_spec_lint", "test_spec_format", "test_preflight"], ""),
    ("harness-core/spec_runner.py", ["test_spec_runner", "test_apidoc"], ""),
    ("harness-core/apidoc.py", ["test_apidoc", "test_spec_runner"], ""),
    ("harness-core/directions.yaml", ["test_principle_check", "test_rule_templates"], ""),
    ("harness-core/SPEC-FORMAT.md", ["test_spec_format"], ""),
    ("harness-core/APPROVING.md", [], "文件；只有每一次都跑的那個"),
    ("harness-core/README.md", [], "文件；只有每一次都跑的那個"),
    ("harness-core/VERSION", [], "沒有測試讀它"),
    ("harness-core/ci/gitlab/", ["test_gitlab_template"], ""),
    ("harness-core/ci/github/", [], "沒有測試；GitHub 版的 CI 只能在 GitHub 上跑"),
    ("harness-core/manual/", ["node:manual"], ""),
    ("harness-core/contract/", ["node:contract"], ""),
    ("harness-core/ui-rules/", ["node:ui-rules"], ""),
    # harness-core 的測試與測試資料
    ("harness-core/tests/test_law_check.py", ["test_law_check", "test_law_sign"], "test_law_sign 借用它的準備工作"),
    ("harness-core/tests/fixtures/", ["test_spec_lint"], ""),
    ("harness-core/tests/", ["<自己>"], ""),
    # tools 的程式
    ("tools/escapes.py", ["test_escapes", "test_principle_check", "test_rule_check"], ""),
    ("tools/join_law.py", ["test_law_tools"], ""),
    ("tools/leak_scan.py", ["test_law_tools"], ""),
    ("tools/replay.py", ["test_law_tools"], ""),
    ("tools/mutate.py", ["test_mutate"], ""),
    ("tools/mutate_watch.py", ["test_mutate", "test_long_run"], "long_run 借用它的小工具"),
    ("tools/long_run.py", ["test_long_run", "test_preflight"], "preflight 借用它算時間"),
    ("tools/time_travel.py", ["test_time_travel"], ""),
    ("tools/clock_shift.py", ["test_time_travel"], ""),
    ("tools/preflight.py", ["test_preflight"], ""),
    ("tools/ruling_id.py", ["test_ruling_id", "test_preflight", "test_law_tools"], ""),
    ("tools/related_tests.py", ["test_related_tests"], ""),
    ("tools/tests/fixtures/", ["test_escapes"], ""),
    ("tools/tests/", ["<自己>"], ""),
    # 其他
    ("rule-templates/", ["test_rule_templates"], ""),
    ("principle-templates/", ["test_rule_templates"], ""),
    ("examples/library/", ["test_spec_runner", "test_apidoc", "test_spec_format"], ""),
    ("examples/", [], "只有每一次都跑的那個"),
    ("skill/", [], "只有每一次都跑的那個"),
    ("projects/", [], "文件；只有每一次都跑的那個"),
    (".github/", [], "沒有測試；改了之後看 CI 本身"),
    (".gitignore", [], "沒有測試"),
]

# 根目錄的文件
ROOT_DOCS = (".md",)


def test_path(name):
    """測試檔的名稱 → repo 裡的路徑。"""
    for folder in (CORE_TESTS, TOOL_TESTS):
        if os.path.exists(os.path.join(repo_root(), folder, name + ".py")):
            return "%s/%s.py" % (folder, name)
    return None


def repo_root():
    return os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def all_tests(root=None):
    root = root or repo_root()
    found = []
    for folder in (CORE_TESTS, TOOL_TESTS):
        for name in sorted(os.listdir(os.path.join(root, folder))):
            if name.startswith("test_") and name.endswith(".py"):
                found.append(name[:-3])
    return found


def match(path):
    """回傳 (測試檔的清單, 說明)，對照不到時回傳 None。"""
    for pattern, tests, note in RULES:
        if path == pattern or (pattern.endswith("/") and path.startswith(pattern)):
            if tests == ["<自己>"]:
                name = os.path.basename(path)
                if name.startswith("test_") and name.endswith(".py"):
                    return [name[:-3]], note
                return None                       # 測試資料夾裡不認得的檔案（例如共用的小工具）
            return list(tests), note
    if "/" not in path and path.endswith(ROOT_DOCS):
        return [], "文件；只有每一次都跑的那個"
    return None


def select(paths, root=None):
    """回傳 (每個檔案的結果 [(路徑, 測試檔或 None, 說明)], 要跑的 Python 測試檔, 要跑的 node 測試, 是不是跑全部)。"""
    rows, python, node, everything = [], [], [], False
    for path in sorted(set(paths)):
        found = match(path)
        if found is None:
            rows.append((path, None, "對照不到（還沒有加進對照表）"))
            everything = True
            continue
        tests, note = found
        rows.append((path, tests, note))
        for name in tests:
            target = node if name.startswith("node:") else python
            if name not in target:
                target.append(name)
    if everything:
        python = all_tests(root)
        node = ["node:" + name for name in NODE]
    else:
        python = [name for name in ALWAYS if name not in python] + python if paths else []
    return rows, python, node, everything


def changed_paths(repo, base):
    def git(*args):
        done = subprocess.run(["git", "-C", repo, *args], capture_output=True)
        if done.returncode != 0:
            raise SystemExit("git %s 失敗：%s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()))
        return [line for line in done.stdout.decode("utf-8", "replace").split("\0") if line]
    start = git("merge-base", base, "HEAD")[0].strip()
    return git("diff", "--name-only", "-z", start) + git("ls-files", "--others", "--exclude-standard", "-z")


def report(rows, python, node, everything, total):
    lines = ["這次改到 %d 個檔案：" % len(rows)]
    width = max([len(path) for path, _, _ in rows] or [0])
    for path, tests, note in rows:
        if tests is None:
            what = note
        else:
            what = "、".join(name[5:] + "（node）" if name.startswith("node:") else name for name in tests) or "—"
            if note:
                what += "（%s）" % note
        lines.append("  %s → %s" % (path.ljust(width), what))
    if not rows:
        lines.append("沒有改到檔案，不用跑。")
    elif everything:
        lines.append("跑全部的測試。")
    else:
        lines.append("要跑 %d 個測試檔（全部有 %d 個）：%s。全部的測試由 CI 跑。"
                     % (len(python), total, "、".join(python)))
    for name in node:
        lines.append("node 的測試（這支工具不跑）：%s" % NODE[name[5:]])
    return lines


def run_tests(root, python, out=print):
    """一個一個跑。回傳失敗的測試檔。"""
    failed = []
    for name in python:
        folder = CORE_TESTS if os.path.exists(os.path.join(root, CORE_TESTS, name + ".py")) else TOOL_TESTS
        out("== %s" % name)
        sys.stdout.flush()
        done = subprocess.run([sys.executable, "-m", "unittest", name], cwd=os.path.join(root, folder))
        if done.returncode != 0:
            failed.append(name)
    return failed


def main(argv=None):
    parser = argparse.ArgumentParser(description="依這次改到的檔案，挑出有關的測試檔")
    parser.add_argument("--base", default="origin/main", help="和哪一條分支比（預設 origin/main）")
    parser.add_argument("--run", action="store_true", help="印完接著跑 Python 的測試檔")
    args = parser.parse_args(argv)
    root = repo_root()
    rows, python, node, everything = select(changed_paths(root, args.base), root)
    for line in report(rows, python, node, everything, len(all_tests(root))):
        print(line)
    sys.stdout.flush()
    if not args.run or not python:
        return 0
    failed = run_tests(root, python)
    print("結果：%s" % ("全部通過" if not failed else "失敗：" + "、".join(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
