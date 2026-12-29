#!/usr/bin/env python3
"""裁決編號：取下一個、推送前檢查。只用 Python 標準函式庫與 git，不改任何檔案。

  python tools/ruling_id.py next  --repo <專案> --base origin/<目標分支>
  python tools/ruling_id.py check --repo <專案> --base origin/<目標分支>

next  印出下一個沒有人用的編號，並列出還沒合併就先用掉編號的分支。
check 推送前執行。撞號、目標分支有新的提交、遠端的同名分支有你沒有的提交（例如核准簽章），都不通過。

兩個指令都會先 git fetch（--no-fetch 不做），並看所有的遠端分支與這份 repo 的本機分支。
結束代碼：0 通過，1 不通過，2 無法檢查。無法檢查不算通過。
"""
import argparse
import re
import subprocess
import sys


class CannotCheck(Exception):
    pass


def git(repo, *args, ok=(0,)):
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if done.returncode not in ok:
        raise CannotCheck("git %s：%s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def log_path(repo, ref):
    """裁決紀錄的位置，寫在清冊的 @decision-log。"""
    manifest = git(repo, "show", "%s:law/manifest.txt" % ref)
    found = re.search(r"(?m)^@decision-log[ \t]+(\S+)", manifest)
    if not found:
        raise CannotCheck("%s 的 law/manifest.txt 沒有 @decision-log" % ref)
    return found.group(1)


def rulings(text):
    """[(編號, 標題)]。只認最高層的裁決標題，內文裡提到編號的小標題不算。"""
    found = re.findall(r"(?m)^(#+)[ \t]*(D-\d+)\b[ \t]*(.*?)[ \t\r]*$", text or "")
    top = min((len(marks) for marks, _, _ in found), default=0)
    return [(number, title) for marks, number, title in found if len(marks) == top]


def value(number):
    return int(number[2:])


def read(repo, ref, path):
    return rulings(git(repo, "show", "%s:%s" % (ref, path), ok=(0, 128)))


def branches(repo, live=None):
    """所有的遠端與本機分支。live 是遠端現在還有的分支，已經刪掉的不算。"""
    out = git(repo, "for-each-ref", "--format=%(refname) %(symref)", "refs/remotes", "refs/heads")
    refs = [line.split()[0] for line in out.splitlines() if len(line.split()) == 1]
    return [ref for ref in refs if live is None or ref.startswith("refs/heads/") or ref in live]


def live_branches(repo, remote):
    out = git(repo, "ls-remote", "--heads", remote)
    return {"refs/remotes/%s/%s" % (remote, line.split("refs/heads/", 1)[1]) for line in out.splitlines()}


def read_all(repo, refs, path):
    """{分支: 裁決}。一次讀完，分支很多時才不會慢。"""
    feed = "".join("%s:%s\n" % (ref, path) for ref in refs).encode("utf-8")
    done = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input=feed, capture_output=True)
    if done.returncode:
        raise CannotCheck("git cat-file：%s" % done.stderr.decode("utf-8", "replace").strip())
    data, at, found = done.stdout, 0, {}
    for ref in refs:
        end = data.index(b"\n", at)
        header = data[at:end].split()
        at = end + 1
        if header[-1] == b"missing":
            continue
        size = int(header[-1])
        found[ref] = rulings(data[at:at + size].decode("utf-8", "replace"))
        at += size + 1
    return found


def short(ref):
    return re.sub(r"^refs/(remotes|heads)/", "", ref)


def claimed(repo, base, path, live):
    """{編號: {標題: [分支]}}：還不在目標分支、但別的分支已經用掉的編號。"""
    known = dict(read(repo, base, path))
    found = {}
    for ref, listed in read_all(repo, branches(repo, live), path).items():
        for number, title in listed:
            if number not in known:
                found.setdefault(number, {}).setdefault(title, []).append(ref)
    return known, found


def next_number(repo, base, live=None):
    path = log_path(repo, base)
    known, found = claimed(repo, base, path, live)
    if not known:
        raise CannotCheck("%s 的 %s 沒有任何裁決" % (base, path))
    width = max(len(number) for number in known) - 2
    taken = [value(number) for number in list(known) + list(found)]
    return "D-%0*d" % (width, max(taken) + 1), found


def check(repo, base, live=None):
    path = log_path(repo, base)
    known, found = claimed(repo, base, path, live)
    mine = read(repo, "HEAD", path)
    if not mine:
        raise CannotCheck("HEAD 的 %s 沒有任何裁決" % path)
    problems = []

    numbers = [number for number, _ in mine]
    for number in sorted({n for n in numbers if numbers.count(n) > 1}, key=value):
        problems.append("%s 在裁決紀錄裡出現 %d 次" % (number, numbers.count(number)))

    # 和分岔的地方比，才分得出「我用了這個編號」與「我只是還沒更新」
    fork = git(repo, "merge-base", base, "HEAD").strip()
    before = dict(read(repo, fork, path))
    added = [(number, title) for number, title in mine if number not in before]
    branch = (git(repo, "symbolic-ref", "-q", "--short", "HEAD", ok=(0, 1)) or "").strip()
    remote = base.split("/", 1)[0]
    own = {"refs/heads/" + branch, "refs/remotes/%s/%s" % (remote, branch)} if branch else set()
    for number, title in added:
        if number in known:
            if known[number] != title:
                problems.append("%s 已經被 %s 用掉：%s" % (number, base, known[number]))
            continue
        for other, refs in found.get(number, {}).items():
            others = [short(ref) for ref in refs if ref not in own]
            if other != title and others:
                problems.append("%s 也被別的分支用了（%s）：%s" % (number, "、".join(others), other))

    behind = int(git(repo, "rev-list", "--count", "HEAD..%s" % base))
    if behind:
        problems.append("%s 有 %d 個你還沒有的提交，先接上再推" % (base, behind))
    upstream = "refs/remotes/%s/%s" % (remote, branch)
    if branch and upstream in branches(repo, live):
        extra = git(repo, "log", "--format=%h %s", "HEAD..%s" % upstream).splitlines()
        if any(line.split(" ", 1)[1].startswith("approve:") for line in extra):
            problems.append("遠端的 %s 已經有核准簽章。再推會讓簽章失效，先問負責人" % branch)
        elif extra:
            problems.append("遠端的 %s 有 %d 個你沒有的提交" % (branch, len(extra)))
    return added, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description="裁決編號：取下一個、推送前檢查")
    parser.add_argument("command", choices=["next", "check"])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", required=True, help="目標分支，例如 origin/dev")
    parser.add_argument("--no-fetch", action="store_true")
    options = parser.parse_args(argv)
    try:
        live = None
        if not options.no_fetch:
            remote = options.base.split("/", 1)[0]
            git(options.repo, "fetch", "--quiet", remote)
            live = live_branches(options.repo, remote)
        if options.command == "next":
            number, found = next_number(options.repo, options.base, live)
            print(number)
            for used in sorted(found, key=value):
                for title, refs in found[used].items():
                    print("  %s 已被還沒合併的分支使用：%s（%s）" % (used, title, "、".join(map(short, refs))))
            return 0
        added, problems = check(options.repo, options.base, live)
        print("這個分支新增的裁決：%s" % ("、".join(number for number, _ in added) or "沒有"))
        for problem in problems:
            print("  [不通過] " + problem)
        print("結果：" + ("不通過，不要推送" if problems else "通過"))
        return 1 if problems else 0
    except CannotCheck as error:
        print("結果：無法檢查 — %s" % error)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
