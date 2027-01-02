#!/usr/bin/env python3
"""回放：拿新版的 law_check.py 重判以前合併過的 MR，看會不會誤擋。換版本或改檢查之前執行。不改任何檔案。

  python tools/replay.py --repo <專案> --ref origin/<目標分支> [--checker harness-core/law_check.py] [--count 50]

- 只看 merge commit。squash 或 rebase 合併的看不到。
- 新版不通過時，再用當時目標分支上的版本判一次。原本通過、現在不通過的才算不同。
- 列出來的不一定是誤擋：新版多查了東西，本來就可能擋下以前漏掉的。每一張都要看過。

結束代碼：0 沒有不同，1 有不同，2 無法執行。
"""
import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ruling_id import CannotCheck, git, use_utf8  # noqa: E402

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "harness-core", "law_check.py")


def judge(repo, checker, base, head):
    done = subprocess.run([sys.executable, "-I", checker, "--repo", repo, "--base", base, "--head", head], capture_output=True)
    return done.returncode, (done.stdout + done.stderr).decode("utf-8", "replace")


def replay(repo, checker, ref, count, jobs=4):
    """[(日期, 標題, 新版的輸出)]：原本通過、新版不通過的；以及回放了幾張、當時就沒有通過的幾張。"""
    out = git(repo, "log", "--first-parent", "--merges", "--format=%P%x09%cs%x09%s", "-%d" % count, ref)
    merges = [line.split("\t", 2) for line in out.splitlines()]
    merges = [(parents.split(), day, title) for parents, day, title in merges if len(parents.split()) == 2]
    if not merges:
        raise CannotCheck("%s 沒有 merge commit" % ref)
    with tempfile.TemporaryDirectory() as folder:
        def one(item):
            (base, head), day, title = item
            code, said = judge(repo, checker, base, head)
            if code == 0:
                return "same", None
            old = git(repo, "show", "%s:harness-core/law_check.py" % base, ok=(0, 128))
            if old is None:
                return "before", None
            path = os.path.join(folder, base + ".py")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(old)
            return ("before", None) if judge(repo, path, base, head)[0] else ("changed", (day, title, said))

        with ThreadPoolExecutor(jobs) as pool:
            results = list(pool.map(one, merges))
    return [row for kind, row in results if kind == "changed"], len(results), sum(kind == "before" for kind, _ in results)


def main(argv=None):
    parser = argparse.ArgumentParser(description="用新版的律法檢查重判以前的 MR")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--ref", required=True)
    parser.add_argument("--checker", default=DEFAULT)
    parser.add_argument("--count", type=int, default=50, help="最近幾張，預設 50")
    options = parser.parse_args(argv)
    try:
        if not os.path.isfile(options.checker):
            raise CannotCheck("沒有 %s" % options.checker)
        changed, total, before = replay(options.repo, os.path.abspath(options.checker), options.ref, options.count)
    except CannotCheck as error:
        print("無法執行：%s" % error)
        return 2
    for day, title, said in changed:
        print("%s  %s" % (day, title))
        for line in said.splitlines():
            if "未通過]" in line or "無法評估" in line:
                print("    " + line.strip())
    print("回放 %d 張：%d 張原本通過、新版不通過；%d 張當時就沒有通過或還沒有檢查" % (total, len(changed), before))
    return 1 if changed else 0


if __name__ == "__main__":
    use_utf8()
    sys.exit(main())
