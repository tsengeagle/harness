#!/usr/bin/env python3
"""裁決編號：取號、佔位、看別人開著的修法、推送前檢查。只用 Python 標準函式庫與 git，不改工作目錄裡的檔案。

  python tools/ruling_id.py reserve --repo <專案> --base origin/<目標分支>
  python tools/ruling_id.py open    --repo <專案> --base origin/<目標分支>
  python tools/ruling_id.py next    --repo <專案> --base origin/<目標分支>
  python tools/ruling_id.py check   --repo <專案> --base origin/<目標分支>

reserve 取下一個編號，同時在遠端建立分支 ruling/<編號> 佔位。同名的分支只有一個人建得起來，
        所以兩個人同時取號會拿到不同的編號。裁決合併之後，下一次取號時順便刪掉它的佔位。
open    列出還沒合併的修法：哪一筆裁決、哪個分支、簽章了沒、和你改到哪些相同的檔案。
next    只印出下一個沒有人用的編號，不佔位。
check   推送前執行。撞號、目標分支有新的提交、遠端的同名分支有你沒有的提交（例如核准簽章），都不通過。

裁決在清冊 @decision-log 指的檔案裡；清冊有 @decision-dir 時，也在那個目錄（一筆裁決一個檔案 D-<編號>.md）。

兩個指令都會先 git fetch（--no-fetch 不做），並看所有的遠端分支與這份 repo 的本機分支。
這份 repo 只抓部分分支時（例如 git clone --single-branch），看不到別人用掉的編號，算無法檢查。
結束代碼：0 通過，1 不通過，2 無法檢查。無法檢查不算通過。
"""
import argparse
import re
import subprocess
import sys
import time


class CannotCheck(Exception):
    pass


def git(repo, *args, ok=(0,)):
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if done.returncode not in ok:
        raise CannotCheck("git %s：%s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


RESERVED = "ruling/"          # 佔位的分支：ruling/D-065
STALE_DAYS = 7


def log_path(repo, ref):
    """裁決在哪裡：(裁決紀錄, 裁決的目錄或 None)。寫在清冊的 @decision-log 與 @decision-dir。"""
    manifest = git(repo, "show", "%s:law/manifest.txt" % ref)
    found = re.search(r"(?m)^@decision-log[ \t]+(\S+)", manifest)
    if not found:
        raise CannotCheck("%s 的 law/manifest.txt 沒有 @decision-log" % ref)
    folder = re.search(r"(?m)^@decision-dir[ \t]+(\S+)", manifest)
    return found.group(1), folder.group(1).rstrip("/") if folder else None


def rulings(text):
    """[(編號, 標題)]。只認最高層的裁決標題，內文裡提到編號的小標題不算。"""
    found = re.findall(r"(?m)^(#+)[ \t]*(D-\d+)\b[ \t]*(.*?)[ \t\r]*$", text or "")
    top = min((len(marks) for marks, _, _ in found), default=0)
    return [(number, title) for marks, number, title in found if len(marks) == top]


def value(number):
    return int(number[2:])


def read(repo, ref, path):
    return read_all(repo, [ref], path).get(ref, [])


def is_reservation(ref):
    return re.search(r"(?:^|/)%sD-\d+$" % RESERVED, short(ref)) is not None


def all_refs(repo, live=None):
    out = git(repo, "for-each-ref", "--format=%(refname) %(symref)", "refs/remotes", "refs/heads")
    refs = [line.split()[0] for line in out.splitlines() if len(line.split()) == 1]
    return [ref for ref in refs if live is None or ref.startswith("refs/heads/") or ref in live]


def branches(repo, live=None):
    """所有的遠端與本機分支。live 是遠端現在還有的分支，已經刪掉的不算。佔位的分支不是修法，不算。"""
    return [ref for ref in all_refs(repo, live) if not is_reservation(ref)]


def reservations(repo, remote, live=None):
    """{編號: 佔了幾天}：遠端的佔位分支。"""
    prefix = "refs/remotes/%s/%s" % (remote, RESERVED)
    refs = [ref for ref in all_refs(repo, live) if ref.startswith(prefix) and is_reservation(ref)]
    if not refs:
        return {}
    out = git(repo, "for-each-ref", "--format=%(refname) %(committerdate:unix)", *refs)
    now = int(time.time())
    return {line.split()[0][len(prefix):]: max(0, (now - int(line.split()[1])) // 86400) for line in out.splitlines()}


def live_branches(repo, remote):
    out = git(repo, "ls-remote", "--heads", remote)
    return {"refs/remotes/%s/%s" % (remote, line.split("refs/heads/", 1)[1]) for line in out.splitlines()}


def require_all_branches(repo, remote, live):
    """遠端有的分支，這裡都要抓得到。少看一個，就可能給出已經被用掉的編號。"""
    missing = sorted(live - set(all_refs(repo)))
    if missing:
        raise CannotCheck("遠端有 %d 個分支沒有抓下來（例如 %s），看不到上面的裁決。先執行：\n"
                          "  git remote set-branches %s \"*\"\n  git fetch %s"
                          % (len(missing), short(missing[0]), remote, remote))


def cat(repo, names):
    """一次讀很多個物件：[內容或 None]，順序同 names。分支很多時才不會慢。"""
    feed = "".join(name + "\n" for name in names).encode("utf-8")
    done = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input=feed, capture_output=True)
    if done.returncode:
        raise CannotCheck("git cat-file：%s" % done.stderr.decode("utf-8", "replace").strip())
    data, at, found = done.stdout, 0, []
    for _ in names:
        end = data.index(b"\n", at)
        header = data[at:end].split()
        at = end + 1
        if header[-1] == b"missing":
            found.append(None)
            continue
        size = int(header[-1])
        found.append((header[0], data[at:at + size]))
        at += size + 1
    return found


def tree_files(entry):
    """目錄物件裡的裁決檔：[(檔名, 物件編號)]。"""
    if entry is None:
        return []
    width, data, at, found = len(entry[0]) // 2, entry[1], 0, []
    while at < len(data):
        space, end = data.index(b" ", at), data.index(b"\0", at)
        name = data[space + 1:end].decode("utf-8", "replace")
        if re.match(r"^D-\d+\.md$", name):
            found.append((name, data[end + 1:end + 1 + width].hex()))
        at = end + 1 + width
    return sorted(found)


def read_all(repo, refs, path):
    """{分支: 裁決}：裁決紀錄裡的，加上裁決目錄裡每個檔案的。兩邊都沒有的分支不在結果裡。"""
    log, folder = path
    logs = cat(repo, ["%s:%s" % (ref, log) for ref in refs])
    trees = cat(repo, ["%s:%s" % (ref, folder) for ref in refs]) if folder else [None] * len(refs)
    files = [tree_files(tree) for tree in trees]
    wanted = sorted({sha for listed in files for _, sha in listed})
    texts = dict(zip(wanted, cat(repo, wanted)))
    found = {}
    for ref, entry, listed in zip(refs, logs, files):
        if entry is None and not listed:
            continue
        found[ref] = rulings(entry[1].decode("utf-8", "replace")) if entry else []
        for _, sha in listed:
            found[ref] += rulings(texts[sha][1].decode("utf-8", "replace"))
    return found


def describe(path):
    return path[0] + ("、%s/" % path[1] if path[1] else "")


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
    """(下一個編號, 還沒合併就用掉的, 佔位 {編號: 天數})。佔了位的編號也算用掉。"""
    path = log_path(repo, base)
    known, found = claimed(repo, base, path, live)
    if not known:
        raise CannotCheck("%s 的 %s 沒有任何裁決" % (base, describe(path)))
    held = reservations(repo, base.split("/", 1)[0], live)
    width = max(len(number) for number in known) - 2
    taken = [value(number) for number in list(known) + list(found) + list(held)]
    return "D-%0*d" % (width, max(taken) + 1), found, held


def reserve(repo, base, live=None, out=print):
    """取號並佔位。回傳編號。

    佔位是遠端的一個分支 ruling/<編號>，指向一個空的提交（接在目標分支上，訊息帶 [skip ci]）。
    推送時要求「遠端還沒有這個分支」，所以同一個編號只有一個人佔得到。
    """
    remote = base.split("/", 1)[0]
    number, found, held = next_number(repo, base, live)
    known = dict(read(repo, base, log_path(repo, base)))
    merged = sorted((n for n in held if n in known), key=value)
    for done in merged:
        git(repo, "push", "--quiet", remote, "--delete", RESERVED + done)
    if merged:
        out("  已經合併、刪掉佔位：%s" % "、".join(merged))
    tree = git(repo, "rev-parse", base + "^{tree}").strip()
    for _ in range(20):
        commit = git(repo, "commit-tree", tree, "-p", base, "-m", "ruling: 佔位 %s [skip ci]" % number).strip()
        ref = "refs/heads/%s%s" % (RESERVED, number)
        pushed = subprocess.run(["git", "-C", repo, "push", "--quiet", "--force-with-lease=%s:" % ref, remote,
                                 "%s:%s" % (commit, ref)], capture_output=True)
        if pushed.returncode == 0:
            git(repo, "fetch", "--quiet", remote, "+%s:refs/remotes/%s/%s%s" % (ref, remote, RESERVED, number))
            return number, found, {n: d for n, d in held.items() if n not in merged}
        error = pushed.stderr.decode("utf-8", "replace")
        if "rejected" not in error and "stale info" not in error and "already exists" not in error:
            raise CannotCheck("佔位推不上去：%s" % error.strip())
        out("%s 剛被別人佔走，改取下一號" % number)
        number = "D-%0*d" % (len(number) - 2, value(number) + 1)
    raise CannotCheck("連續 20 個編號都被佔走，請看遠端的 %s 分支" % RESERVED)


def name_of(ref, remote):
    """分支的名稱：本機的 law/x 與遠端的 origin/law/x 是同一個。"""
    text = short(ref)
    return text[len(remote) + 1:] if ref.startswith("refs/remotes/%s/" % remote) else text


def open_work(repo, base, live=None):
    """還沒合併的修法：[{number, title, branch, signed, files, mine, shared}]，照編號排。"""
    remote = base.split("/", 1)[0]
    path = log_path(repo, base)
    _, found = claimed(repo, base, path, live)
    current = (git(repo, "symbolic-ref", "-q", "--short", "HEAD", ok=(0, 1)) or "").strip()

    def changed(ref):
        return set(git(repo, "diff", "--name-only", "%s...%s" % (base, ref)).splitlines())

    own = changed("HEAD")
    work = {}
    for number, titles in found.items():
        for title, refs in titles.items():
            for ref in sorted(refs, key=lambda r: r.startswith("refs/heads/")):   # 遠端的優先，本機的只補沒推過的
                key = (number, name_of(ref, remote))
                if key in work:
                    continue
                subjects = git(repo, "log", "--format=%s", "%s..%s" % (base, ref)).splitlines()
                files = changed(ref)
                mine = bool(current) and key[1] == current
                work[key] = {"number": number, "title": title, "branch": key[1], "files": files, "mine": mine,
                             "signed": any(subject.startswith("approve:") for subject in subjects),
                             "shared": sorted(files & own) if not mine else []}
    return sorted(work.values(), key=lambda item: (value(item["number"]), item["branch"]))


def print_open(repo, base, live, out=print):
    work = open_work(repo, base, live)
    mine = [item for item in work if item["mine"]]
    if len(work) == len(mine):
        out("開著的修法 %d 筆（目標 %s）%s" % (len(work), base, "：只有你的 " + "、".join(
            item["number"] for item in mine) if mine else ""))
    else:
        out("開著的修法 %d 筆（目標 %s）" % (len(work), base))
        for item in work:
            out("  %s  %s   %s   %s%s" % (item["number"], item["title"], item["branch"],
                                          "已簽章" if item["signed"] else "還沒簽章",
                                          "   ← 你在這裡" if item["mine"] else ""))
            if item["shared"]:
                out("         和你改到相同的檔案：%s" % "、".join(item["shared"]))
    used = {item["number"] for item in work}
    held = reservations(repo, base.split("/", 1)[0], live)
    idle = ["%s（%d 天）" % (number, days) for number, days in sorted(held.items(), key=lambda kv: value(kv[0]))
            if number not in used]
    if idle:
        out("佔位、還沒有分支：%s" % "、".join(idle))
    for line in advice(work):
        out(line)
    return work


def advice(work):
    """和自己改到相同檔案的修法，建議先後順序。只提醒。"""
    mine = [item for item in work if item["mine"]]
    shared = [item for item in work if item["shared"]]
    if not shared:
        return []
    signed = [item["number"] for item in shared if item["signed"]]
    unsigned = [item["number"] for item in shared if not item["signed"]]
    own = "你的 %s " % "、".join(item["number"] for item in mine) if mine else "你的修改"
    lines = []
    if signed and any(item["signed"] for item in mine):
        lines.append("建議的順序：%s 和%s都已經簽章、又改到相同的檔案，後合併的可能要重簽。請告訴負責人。" % ("、".join(signed), own.strip()))
    elif signed:
        lines.append("建議的順序：%s 已經簽章，請負責人先合併它；%s之後再接上去。" % ("、".join(signed), own))
    if unsigned:
        lines.append("%s 還沒簽章，也改到相同的檔案：先告訴負責人誰先誰後。" % "、".join(unsigned))
    return lines


def check(repo, base, live=None):
    path = log_path(repo, base)
    known, found = claimed(repo, base, path, live)
    mine = read(repo, "HEAD", path)
    if not mine:
        raise CannotCheck("HEAD 的 %s 沒有任何裁決" % describe(path))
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


def use_utf8():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description="裁決編號：取號、佔位、看開著的修法、推送前檢查")
    parser.add_argument("command", choices=["next", "reserve", "open", "check"])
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
            require_all_branches(options.repo, remote, live)
        if options.command == "open":
            print_open(options.repo, options.base, live)
            return 0
        if options.command in ("next", "reserve"):
            if options.command == "reserve":
                if options.no_fetch:
                    raise CannotCheck("reserve 要連到遠端，不能加 --no-fetch")
                number, found, held = reserve(options.repo, options.base, live)
            else:
                number, found, held = next_number(options.repo, options.base, live)
            print(number)
            if options.command == "reserve":
                print("  已佔位：遠端分支 %s%s" % (RESERVED, number))
            for used in sorted(found, key=value):
                for title, refs in found[used].items():
                    print("  %s 已被還沒合併的分支使用：%s（%s）" % (used, title, "、".join(map(short, refs))))
            for kept, days in sorted(held.items(), key=lambda kv: value(kv[0])):
                if kept not in found and kept != number:
                    late = days > STALE_DAYS
                    print("  %s 佔位 %d 天，還沒有分支使用（%s%s）%s" % (
                        kept, days, RESERVED, kept, "：超過 %d 天，請問負責人要不要放掉" % STALE_DAYS if late else ""))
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
    use_utf8()
    sys.exit(main())
