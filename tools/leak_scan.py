#!/usr/bin/env python3
"""推到公開的地方之前，找內部資訊。只用 Python 標準函式庫與 git，不改任何檔案。

  python tools/leak_scan.py --repo <要公開的副本> --ref <要推的分支> --words <內部字詞.txt> [--base <已經公開的 commit>] [--allow <確認過的.txt>]

- 看的是**整段歷史**：每個 commit 的作者、訊息、檔名，以及出現過的每一份檔案內容。後來刪掉的也會被公開。
  有 --base 時，只看它之後新增的。
- 內部字詞.txt 一行一個正規表示式，不分大小寫，# 開頭是註解。寫公司、系統、主機、人名。
  這份清單本身就是內部資訊，不要放進會公開的 repo。
- 另外固定會找：電子郵件（保留給範例的網域除外）、內部網段的 IP、私密金鑰、Claude 的對話連結。
- 確認過可以公開的（例如測試用的金鑰）列在 --allow 的檔案：一行一個「<檔案>  <種類>」，照輸出的寫法，不寫行號。
  commit 的作者與訊息不能列。用到的每一行都會印出來；沒有用到的行是錯誤，要刪掉。
- 沒有命中不代表沒有內部資訊。圖片裡的字、沒有列進清單的名稱都找不到，推之前還是要人看過。

結束代碼：0 沒有命中，1 有命中，2 無法執行。
"""
import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ruling_id import CannotCheck, git, use_utf8  # noqa: E402

BYTE = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
FIXED = [
    ("電子郵件", r"[\w.+-]+@(?!(?:[\w-]+\.)*(?:example|invalid|test)\b|example\.(?:com|org|net)\b|users\.noreply\.github\.com|"
                 r"anthropic\.com|openssh\.com)(?:[a-z0-9-]+\.)+[a-z]{2,}\b"),
    ("內部網段的 IP", r"(?<![\d.])(?:10\.%s|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.%s\.%s(?![\d.])" % (BYTE, BYTE, BYTE)),
    ("私密金鑰", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("對話連結", r"claude\.ai/(?:code|chat|share)/"),
]


def load_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return [(number, line.strip()) for number, line in enumerate(f, 1) if line.strip() and not line.startswith("#")]
    except OSError as error:
        raise CannotCheck("讀不到 %s：%s" % (path, error))


def load_words(path):
    words = [line for _, line in load_lines(path)]
    if not words:
        raise CannotCheck("字詞清單是空的")
    return [("內部字詞", word) for word in words]


def compiled(rules):
    try:
        return [(name, re.compile(pattern, re.I)) for name, pattern in rules]
    except re.error as error:
        raise CannotCheck("字詞清單有寫錯的正規表示式：%s" % error)


def blobs(repo, span):
    """[(檔名, 內容)]：這段歷史裡出現過的每一份檔案。"""
    names = {}
    for line in git(repo, "-c", "core.quotePath=false", "rev-list", "--objects", *span).splitlines():
        number, _, name = line.partition(" ")
        names.setdefault(number, name)
    process = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for number, name in names.items():
            process.stdin.write(number.encode() + b"\n")
            process.stdin.flush()
            kind, size = process.stdout.readline().split()[1:3]
            data = process.stdout.read(int(size))
            process.stdout.read(1)
            if kind == b"blob":
                yield name, data.decode("utf-8", "replace")
    finally:
        process.stdin.close()
        process.wait()
        process.stdout.close()


def load_allowed(path):
    """{(檔案, 種類)}"""
    allowed = set()
    for _, line in load_lines(path):
        parts = line.rsplit(None, 1)
        if len(parts) != 2 or parts[0].startswith("commit "):
            raise CannotCheck("確認過的清單要寫成「<檔案>  <種類>」，commit 不能列：%s" % line)
        allowed.add((parts[0].strip(), parts[1]))
    return allowed


def scan(repo, ref, words, base=None):
    """[(位置, 種類, 命中的字)]"""
    rules = compiled(FIXED + words)
    if git(repo, "rev-parse", "-q", "--verify", ref + "^{commit}", ok=(0, 1, 128)) is None:
        raise CannotCheck("沒有 %s" % ref)
    if git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise CannotCheck("這份副本的歷史不完整，先執行 git fetch --unshallow")
    span = [ref] + (["^" + base] if base else [])
    found = []

    def look(where, text):
        for name, pattern in rules:
            for match in pattern.finditer(text):
                place = "%s:%d" % (where, text.count("\n", 0, match.start()) + 1)
                found.append((place, name, "（不印出）" if name == "私密金鑰" else match.group()[:60]))

    log = git(repo, "log", "--format=%h%x00%an <%ae>%n%cn <%ce>%n%B%x01", *span)
    for entry in log.split("\x01"):
        number, _, text = entry.strip("\n").partition("\0")
        look("commit " + number, text)
    seen = set()
    for name, text in blobs(repo, span):
        if name not in seen:
            seen.add(name)
            look("檔名 " + name, name)
        look(name, text)
    return sorted(set(found)), len(seen)


def main(argv=None):
    parser = argparse.ArgumentParser(description="公開之前找內部資訊")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--ref", required=True)
    parser.add_argument("--words", required=True)
    parser.add_argument("--base")
    parser.add_argument("--allow")
    options = parser.parse_args(argv)
    try:
        allowed = load_allowed(options.allow) if options.allow else set()
        found, files = scan(options.repo, options.ref, load_words(options.words), options.base)
        key = lambda row: (row[0].rsplit(":", 1)[0], row[1])
        used = {key(row) for row in found} & allowed
        if allowed - used:
            raise CannotCheck("確認過的清單有沒用到的行，要刪掉：%s" % "、".join(sorted("%s  %s" % pair for pair in allowed - used)))
        found = [row for row in found if key(row) not in allowed]
        for name, kind in sorted(used):
            print("確認過，不算  %s  %s" % (name, kind))
    except CannotCheck as error:
        print("無法執行：%s" % error)
        return 2
    for place, name, text in found:
        print("%s  %s：%s" % (place, name, text))
    print("看了 %d 個檔案的全部版本，命中 %d 處" % (files, len(found)))
    return 1 if found else 0


if __name__ == "__main__":
    use_utf8()
    sys.exit(main())
