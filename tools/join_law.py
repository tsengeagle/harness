#!/usr/bin/env python3
"""接上目標分支時，解「兩邊都在同一個地方新增」的衝突，例如裁決紀錄的檔尾。只用 Python 標準函式庫與 git。

  git merge origin/<目標分支>            有衝突時停在這裡，不要 commit
  python tools/join_law.py [檔案…]      不寫檔案時，處理全部有衝突的檔案

- 兩邊新增的都留下，目標分支的在前，自己的在後。
- 有一邊修改或刪除了原有的內容、兩邊用了同一個裁決編號，就不處理，要人判斷。
- 全部能解才寫檔案，不會只解一半。不會 git add，也不會 commit：看過差異再自己做。
- 只看文字，不懂內容。解完要重跑規格檢查與測試，已經簽章的修法要重簽。

結束代碼：0 解完，1 有要人判斷的，2 無法執行。
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ruling_id import CannotCheck, git, log_path, rulings, use_utf8  # noqa: E402

HUNK = re.compile(r"^<{7} 目標\n(.*?)^\|{7} 原本\n(.*?)^={7}\n(.*?)^>{7} 自己\n", re.S | re.M)
# 接在後面的一段以這些開頭時，前面要空幾行
GAPS = {".md": (re.compile(r"#+ "), 1), ".py": (re.compile(r"(?:def |class |@|async )"), 2)}


class NeedsPerson(Exception):
    pass


def text_of(repo, spec):
    done = subprocess.run(["git", "-C", repo, "show", spec], capture_output=True)
    if done.returncode:
        raise NeedsPerson("有一邊新增或刪除了整個檔案")
    try:
        text = done.stdout.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise NeedsPerson("不是文字檔")
    return text if not text or text.endswith("\n") else text + "\n"


def merged(base, mine, theirs, extension):
    with tempfile.TemporaryDirectory() as folder:
        paths = []
        for name, text in (("theirs", theirs), ("base", base), ("mine", mine)):
            paths.append(os.path.join(folder, name))
            with open(paths[-1], "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        done = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "目標", "-L", "原本", "-L", "自己", *paths],
                              capture_output=True)
    if done.returncode > 127:
        raise CannotCheck("git merge-file：%s" % done.stderr.decode("utf-8", "replace"))

    def join(found):
        first, original, second = found.groups()
        if original.strip():
            raise NeedsPerson("有一邊修改或刪除了原有的內容：%s" % original.strip().splitlines()[0][:60])
        if first == second:
            return first
        start, lines = GAPS.get(extension, (None, 0))
        if start and start.match(second.lstrip("\n")):
            return first.rstrip("\n") + "\n" * (lines + 1) + second.lstrip("\n")
        return first + second

    return HUNK.sub(join, done.stdout.decode("utf-8").replace("\r\n", "\n"))


def solve(repo, wanted):
    """{檔案: 解完的內容}，與 {檔案: 為什麼不處理}。"""
    if git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", ok=(0, 1)) is None:
        raise CannotCheck("沒有進行中的 git merge。rebase 的兩邊是反過來的，不支援")
    conflicts = [name for name in git(repo, "diff", "--name-only", "--diff-filter=U", "-z").split("\0") if name]
    wrong = sorted(set(wanted) - set(conflicts))
    if wrong:
        raise CannotCheck("沒有衝突的檔案：%s" % "、".join(wrong))
    log, solved, left = log_path(repo, "HEAD")[0], {}, {}
    for name in wanted or conflicts:
        try:
            base, mine, theirs = (text_of(repo, ":%d:%s" % (stage, name)) for stage in (1, 2, 3))
            if name == log:
                old, ours, other = (dict(rulings(text)) for text in (base, mine, theirs))
                same = sorted((set(ours) - set(old)) & (set(other) - set(old)))
                if same:
                    raise NeedsPerson("兩邊都新增了 %s。先把自己的改成新的編號" % "、".join(same))
            solved[name] = merged(base, mine, theirs, os.path.splitext(name)[1])
        except NeedsPerson as reason:
            left[name] = str(reason)
    return solved, left


def main(argv=None):
    parser = argparse.ArgumentParser(description="解兩邊都新增的衝突")
    parser.add_argument("files", nargs="*")
    parser.add_argument("--repo", default=".")
    options = parser.parse_args(argv)
    try:
        solved, left = solve(options.repo, options.files)
    except CannotCheck as error:
        print("無法執行：%s" % error)
        return 2
    for name, reason in left.items():
        print("要人判斷  %s：%s" % (name, reason))
    if left:
        print("沒有寫入任何檔案。可以先解這幾個並 git add，再執行一次")
        return 1
    for name, text in solved.items():
        path = os.path.join(options.repo, name)
        with open(path, "rb") as f:
            crlf = b"\r\n" in f.read()
        with open(path, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as f:
            f.write(text)
        print("解完  %s" % name)
    print("接著：看 git diff 確認只多了兩邊新增的內容，git add，重跑檢查與測試，再 commit" if solved else "沒有衝突的檔案")
    return 0


if __name__ == "__main__":
    use_utf8()
    sys.exit(main())
