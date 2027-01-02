#!/usr/bin/env python3
"""結束前的檢查，與修不好就停。推送之前、回報之前執行。不改工作目錄裡的任何檔案。

  python tools/preflight.py --repo <專案> [--base origin/<目標分支>] [--fast]
  python tools/preflight.py --repo <專案> --clear "負責人 2026-12-30 說可以繼續"

要跑哪些，讀專案的 law/preflight.yaml（是律法；需要 PyYAML）：

    base: origin/dev                       # 目標分支
    checks:
      - id: ruling-id                      # 內建的：ruling-id law-check rules principles spec-lint
      - id: unit-tests                     # 專案自己加的：寫指令，在專案的根目錄執行
        run: python -m pytest tests -q
        slow: true                         # --fast 不跑
        timeout: 900                       # 秒，預設 600
    state: [worktree, pushed, merge-request, base-moved, signed, others, open-requests]
    related: [group/another-repo]          # 可以不寫：同一個題目會動到的其他專案，「開著的 MR」一起列
    stall: { same: 3, total: 8 }

沒有這個檔案時用內建的五項、全部的狀態、3 與 8，目標分支要用 --base 給。
內建的檢查也可以寫 run 換成專案自己的指令。專案沒有對應的目錄時（例如沒有 law/rules），那一項寫「沒有跑」。

修不好就停：每一次未通過都記在 <git 目錄>/harness-preflight.json（不進版控，一個分支一份）。
同一項連續 same 次未通過而且訊息相同，或累計 total 次未通過，就是「停下來回報」：不要再改，把結果交給負責人。
負責人說可以繼續之後用 --clear 清掉計數，理由會記下來。通過的項目計數歸零。
律法檢查只差核准簽章時算通過（等負責人），不計數。

狀態（只提醒，不影響結束碼）：工作目錄、推送、MR、目標分支、簽章、別的修法（和這個分支改到相同檔案的）、
開著的 MR（登入的帳號在這個專案與 related 的專案裡所有還沒合併的 MR，不只這個分支的）。回報「等負責人處理」的清單要照這一行寫，
不要照抄上一次的回報：上一次列的可能已經合併了。MR 用電腦上已經登入的 glab 讀；讀不到就寫「沒有跑」。

結束碼：0 通過（或只差簽章），1 未通過，2 無法檢查，3 停下來回報。
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from long_run import exact, minutes, overdue_after  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
BUILTIN = ("ruling-id", "law-check", "rules", "principles", "spec-lint")
STATES = ("worktree", "pushed", "merge-request", "base-moved", "signed", "others", "open-requests")
CONFIG = "law/preflight.yaml"
RECORD = "harness-preflight.json"
PASS, FAIL, WAIT, SKIP = "通過", "未通過", "等簽章", "沒有跑"
DURATIONS = "@durations"    # 紀錄檔裡放每一步上一次通過花多久（不是分支的名稱）
SHOW_SECONDS = 5            # 花不到這麼久、也沒有這麼久的預期時，不印時間
ANNOUNCE_SECONDS = 60       # 預期超過這麼久的，開始時先印一行
WHERE = re.compile(r"[\w./\\-]+\.\w+:\d+")
FAIL_MARK = re.compile(r"\[(未通過|不通過|問題|失敗)\]|^\S+:\d+|FAILED|Error", re.M)


class CannotCheck(Exception):
    pass


def git(repo, *args, ok=(0,)):
    done = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if done.returncode not in ok:
        raise CannotCheck("git %s：%s" % (" ".join(args), done.stderr.decode("utf-8", "replace").strip()))
    return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else None


def load_config(repo, base):
    path = os.path.join(repo, CONFIG)
    config = {"base": base, "checks": [{"id": name} for name in BUILTIN], "state": list(STATES),
              "stall": {"same": 3, "total": 8}, "related": [], "default": True}
    if os.path.isfile(path):
        try:
            import yaml
        except ImportError:
            raise CannotCheck("讀 %s 需要 PyYAML" % CONFIG)
        try:
            with open(path, encoding="utf-8") as f:
                doc = yaml.safe_load(f)
        except (OSError, yaml.YAMLError) as error:
            raise CannotCheck("%s 讀不懂：%s" % (CONFIG, error))
        if not isinstance(doc, dict) or set(doc) - {"base", "checks", "state", "stall", "related"}:
            raise CannotCheck("%s 只能有 base、checks、state、stall、related" % CONFIG)
        config["default"] = False
        if "checks" in doc:
            config["checks"] = doc["checks"]
        if "state" in doc:
            config["state"] = doc["state"]
        if "stall" in doc:
            config["stall"] = doc["stall"]
        if "related" in doc:
            config["related"] = doc["related"]
        config["base"] = base or doc.get("base")
    checks, seen = config["checks"], set()
    if not isinstance(checks, list) or not checks:
        raise CannotCheck("%s 的 checks 至少要有一項" % CONFIG)
    for check in checks:
        if not isinstance(check, dict) or not isinstance(check.get("id"), str) \
                or set(check) - {"id", "run", "slow", "timeout"}:
            raise CannotCheck("%s 的每一項是 id，可以加 run、slow、timeout" % CONFIG)
        if check["id"] in seen:
            raise CannotCheck("%s 的 %s 重複了" % (CONFIG, check["id"]))
        seen.add(check["id"])
        if check["id"] not in BUILTIN and not (isinstance(check.get("run"), str) and check["run"].strip()):
            raise CannotCheck("%s 的 %s 不是內建的檢查，要寫 run" % (CONFIG, check["id"]))
        if "run" in check and not (isinstance(check["run"], str) and check["run"].strip()):
            raise CannotCheck("%s 的 %s：run 是一個指令" % (CONFIG, check["id"]))
        if not isinstance(check.get("slow", False), bool):
            raise CannotCheck("%s 的 %s：slow 是 true 或 false" % (CONFIG, check["id"]))
        if not (isinstance(check.get("timeout", 600), int) and check.get("timeout", 600) > 0):
            raise CannotCheck("%s 的 %s：timeout 是秒數" % (CONFIG, check["id"]))
    if not isinstance(config["state"], list) or set(map(str, config["state"])) - set(STATES):
        raise CannotCheck("%s 的 state 只能是 %s" % (CONFIG, "、".join(STATES)))
    related = config["related"]
    if not (isinstance(related, list) and all(isinstance(item, str) and re.match(r"^[\w.-]+(/[\w.-]+)+$", item)
                                               for item in related)):
        raise CannotCheck("%s 的 related 是專案路徑的清單，例如 [group/another-repo]" % CONFIG)
    stall = config["stall"]
    if not (isinstance(stall, dict) and set(stall) == {"same", "total"}
            and all(isinstance(stall[k], int) and not isinstance(stall[k], bool) and stall[k] >= 1 for k in stall)):
        raise CannotCheck("%s 的 stall 要有 same 與 total，都是 1 以上的整數" % CONFIG)
    if not (isinstance(config["base"], str) and config["base"].strip()):
        raise CannotCheck("不知道目標分支：在 %s 寫 base，或用 --base 給" % CONFIG)
    return config


def builtin_command(name, repo, base):
    """內建檢查的指令；專案沒有對應的東西時回傳（None, 原因）。"""
    def core(script):
        return os.path.join(repo, "harness-core", script)

    python = [sys.executable, "-I"]
    if name == "ruling-id":
        return [sys.executable, os.path.join(HERE, "ruling_id.py"), "check", "--repo", repo, "--base", base], None
    if name == "law-check":
        if not os.path.isfile(core("law_check.py")):
            return None, "沒有 harness-core/law_check.py"
        return python + [core("law_check.py"), "--repo", repo, "--base", base, "--head", "HEAD"], None
    if name == "rules":
        if not os.path.isdir(os.path.join(repo, "law", "rules")) or not os.path.isfile(core("rule_check.py")):
            return None, "沒有 law/rules"
        return python + [core("rule_check.py"), "--repo", repo], None
    if name == "principles":
        if not os.path.isdir(os.path.join(repo, "law", "principles")) or not os.path.isfile(core("principle_check.py")):
            return None, "沒有 law/principles"
        return python + [core("principle_check.py"), "--repo", repo], None
    if not os.path.isdir(os.path.join(repo, "specs")) or not os.path.isfile(core("spec_lint.py")):
        return None, "沒有 specs"
    return python + [core("spec_lint.py"), "--repo", repo, "--specs", "specs", "--manifest", "law/manifest.txt"], None


def failing_lines(output):
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    marked = [line for line in lines if FAIL_MARK.search(line)]
    return marked or lines[-5:]


def fingerprint(lines):
    """比對「訊息相同」用：拿掉每次都不同的時間與秒數。"""
    text = "\n".join(lines)
    text = re.sub(r"\d+(\.\d+)?\s*(秒|s\b|ms\b)", "", text)
    return re.sub(r"\d{2}:\d{2}(:\d{2})?", "", text)


def run_check(check, repo, base):
    """回傳（結果, 一行說明, 訊息的指紋）。"""
    if "run" in check:
        command, shell = check["run"], True
    else:
        command, reason = builtin_command(check["id"], repo, base)
        shell = False
        if command is None:
            return SKIP, reason, None
    try:
        done = subprocess.run(command, shell=shell, cwd=repo, capture_output=True, timeout=check.get("timeout", 600))
    except subprocess.TimeoutExpired:
        return FAIL, "超過 %d 秒" % check.get("timeout", 600), "timeout"
    except OSError as error:
        return FAIL, "執行不了：%s" % error, "oserror"
    output = (done.stdout + done.stderr).decode("utf-8", "replace")
    if done.returncode == 0:
        return PASS, "", None
    lines = failing_lines(output)
    if check["id"] == "law-check" and "run" not in check:
        failed = [line for line in lines if "[未通過]" in line]
        if failed and all("核准簽章" in line for line in failed):
            return WAIT, "只差核准簽章（等負責人，不算沒有進展）", None
    located = [line for line in lines if WHERE.search(line)]
    first = (located or lines or ["結束碼 %d，沒有輸出" % done.returncode])[0]
    more = "；另外 %d 行" % (len(lines) - 1) if len(lines) > 1 else ""
    label = "無法檢查：" if done.returncode == 2 else ""
    return FAIL, label + first[:160] + more, fingerprint(lines)


def record_path(repo):
    folder = git(repo, "rev-parse", "--git-dir")
    return os.path.join(folder if os.path.isabs(folder) else os.path.join(repo, folder), RECORD)


def load_record(path):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)
    except (OSError, ValueError):
        raise CannotCheck("%s 讀不懂。確認之後刪掉它再執行" % path)
    if not isinstance(record, dict):
        raise CannotCheck("%s 讀不懂。確認之後刪掉它再執行" % path)
    return record


def save_record(path, record):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)


def stalled(entry, stall):
    """回傳停下來的原因，沒有就 None。entry：{"fails": [{at, print, message}], "total": n}"""
    fails = entry.get("fails", [])
    same = 0
    for item in reversed(fails):
        if item["print"] != fails[-1]["print"]:
            break
        same += 1
    if fails and same >= stall["same"]:
        return "連續 %d 次沒有進展" % same, fails[-same:]
    if entry.get("total", 0) >= stall["total"]:
        return "累計 %d 次未通過" % entry["total"], fails[-stall["total"]:]
    return None


def read_merge_requests(repo, branch):
    """用已經登入的 glab 讀這個分支的 MR。讀不到回傳 None。測試會換掉這個函式。"""
    try:
        url = git(repo, "remote", "get-url", "origin")
    except CannotCheck:
        return None
    found = re.match(r"(?:https?://|ssh://)?(?:[^@/]+@)?([^/:]+)[:/](?:\d+/)?(.+?)(?:\.git)?/?$", url)
    if not found:
        return None
    host, project = found.group(1), urllib.parse.quote(found.group(2), safe="")
    query = "projects/%s/merge_requests?state=all&per_page=20&source_branch=%s" % (
        project, urllib.parse.quote(branch, safe=""))
    try:
        done = subprocess.run(["glab", "api", query], capture_output=True, timeout=60,
                              env=dict(os.environ, GITLAB_HOST=host))
        return json.loads(done.stdout.decode("utf-8", "replace")) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def remote_project(repo):
    """origin 指到哪一台主機、哪個專案：(主機, 專案路徑)。認不出來回傳 None。"""
    try:
        url = git(repo, "remote", "get-url", "origin")
    except CannotCheck:
        return None
    found = re.match(r"(?:https?://|ssh://)?(?:[^@/]+@)?([^/:]+)[:/](?:\d+/)?(.+?)(?:\.git)?/?$", url)
    return (found.group(1), found.group(2)) if found else None


def read_open_requests(repo, related):
    """登入的帳號在這個專案與 related 的專案裡還開著的 MR：[{project, iid, title, conflicts}]。讀不到回傳 None。

    看的是整個帳號，不只這個分支：回報「等負責人處理」的清單要以它為準。同一個帳號有好幾個 session 時，別的 session 開的也在裡面。
    測試會換掉這個函式。
    """
    where = remote_project(repo)
    if not where:
        return None
    host, own = where

    def api(path):
        done = subprocess.run(["glab", "api", path], capture_output=True, timeout=60,
                              env=dict(os.environ, GITLAB_HOST=host))
        return json.loads(done.stdout.decode("utf-8", "replace")) if done.returncode == 0 else None

    try:
        me = api("user")
        if not isinstance(me, dict) or "id" not in me:
            return None
        found = []
        for project in [own] + [item for item in related if item != own]:
            listed = api("projects/%s/merge_requests?state=opened&author_id=%s&per_page=100" % (
                urllib.parse.quote(project, safe=""), me["id"]))
            if listed is None:
                return None
            found += [{"project": project, "iid": item.get("iid"), "title": str(item.get("title", "")),
                       "conflicts": bool(item.get("has_conflicts"))} for item in listed]
        return found
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def open_requests_line(repo, related):
    requests = read_open_requests(repo, related)
    if requests is None:
        return "沒有跑：glab 沒有登入或讀不到。「等負責人處理」的清單要自己逐張查過再寫"
    if not requests:
        return "這個帳號沒有開著的 MR"
    where = remote_project(repo)
    own = where[1] if where else None
    parts = []
    for item in sorted(requests, key=lambda r: (r["project"] != own, r["project"], r["iid"] or 0)):
        name = ("" if item["project"] == own else item["project"].rsplit("/", 1)[-1] + " ") + "!%s" % item["iid"]
        title = item["title"] if len(item["title"]) <= 40 else item["title"][:40] + "…"
        parts.append("%s %s%s" % (name, title, "（有衝突）" if item["conflicts"] else ""))
    return "這個帳號有 %d 張還沒合併：%s" % (len(requests), "；".join(parts))


def state_lines(repo, base, branch, wanted, related=()):
    lines, summary, merged = [], [], False
    upstream = None
    if branch:
        upstream = git(repo, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch, ok=(0, 1)) or None
    if "worktree" in wanted:
        dirty = [line for line in git(repo, "status", "--porcelain").splitlines() if line.strip()]
        text = "有 %d 個還沒提交的修改" % len(dirty) if dirty else "沒有還沒提交的修改"
        lines.append(("工作目錄", text))
        if dirty:
            summary.append(text + "。")
    if "pushed" in wanted:
        if not branch:
            text = "不在分支上"
        elif not upstream:
            text = "還沒有推上去"
        else:
            ahead = len(git(repo, "rev-list", "origin/%s..HEAD" % branch).split())
            behind = len(git(repo, "rev-list", "HEAD..origin/%s" % branch).split())
            text = "已經推上去，和遠端相同"
            if ahead:
                text = "有 %d 個提交還沒有推上去" % ahead
            if behind:
                text = (text + "；" if ahead else "") + "遠端有 %d 個你沒有的提交（可能是核准簽章），不要推" % behind
        lines.append(("推送", text))
        if text != "已經推上去，和遠端相同":
            summary.append("分支%s。" % text)
    if "merge-request" in wanted:
        requests = read_merge_requests(repo, branch) if branch else None
        if not branch:
            text = "沒有跑：不在分支上"
        elif requests is None:
            text = "沒有跑：glab 沒有登入或讀不到"
        elif not requests:
            text = "這個分支沒有 MR"
        else:
            latest = max(requests, key=lambda item: item.get("iid", 0))
            name = "!%s" % latest.get("iid")
            if latest.get("state") == "merged":
                merged = True
                left = git(repo, "rev-list", "--no-merges", "%s..HEAD" % base).split()
                text = "%s 已經合併（%s）" % (name, str(latest.get("merged_at", ""))[:16].replace("T", " "))
                if left:
                    text += "。這個分支有 %d 個提交不在目標分支裡：%s" % (len(left), "、".join(c[:7] for c in left[:5]))
            elif latest.get("state") == "opened":
                text = "%s 開著，還沒合併" % name
            else:
                text = "%s 的狀態是 %s" % (name, latest.get("state"))
        lines.append(("MR", text))
        summary.append("MR：%s。" % text)
    if "base-moved" in wanted:
        moved = len(git(repo, "rev-list", "HEAD..%s" % base).split())
        lines.append(("目標分支", "有 %d 個這個分支沒有的提交" % moved if moved else "沒有新的提交"))
    if "signed" in wanted:
        tip = "origin/" + branch if upstream else "HEAD"
        subjects = git(repo, "log", "--format=%s", "%s..%s" % (base, tip)).splitlines()
        signed = [s for s in subjects if s.startswith("approve:")]
        text = "已經簽章（%s）。不要再推這個分支" % signed[0][:60] if signed else "還沒有"
        if merged and not signed:
            text = "MR 已經合併，不用看"
        else:
            summary.append("簽章：%s。" % ("已經簽章" if signed else "還沒有"))
        lines.append(("簽章", text))
    if "others" in wanted:
        lines.append(("別的修法", others_line(repo, base)))
    if "open-requests" in wanted:
        text = open_requests_line(repo, list(related))
        lines.append(("開著的 MR", text))
        summary.append("開著的 MR：%s。" % text)
    return lines, summary


def others_line(repo, base):
    """別人開著的修法有沒有和這個分支改到相同的檔案。只提醒：改到同一個檔案不一定會衝突。"""
    sys.path.insert(0, HERE)
    import ruling_id
    if git(repo, "cat-file", "-e", "%s:law/manifest.txt" % base, ok=(0, 1, 128)) is None:
        return "沒有跑：%s 沒有 law/manifest.txt" % base
    try:
        shared = [item for item in ruling_id.open_work(repo, base) if item["shared"]]
    except ruling_id.CannotCheck as error:
        return "沒有跑：%s" % str(error).splitlines()[0]
    if not shared:
        return "沒有別的修法和你改到相同的檔案"
    parts = []
    for item in shared:
        files = item["shared"][:3] + (["…共 %d 個" % len(item["shared"])] if len(item["shared"]) > 3 else [])
        parts.append("%s（%s）也改到 %s" % (item["number"], "已簽章" if item["signed"] else "還沒簽章", "、".join(files)))
    return "%s：它先合併時，改到同一個位置（有衝突）這一張才要接上去重簽；沒有衝突不用。先告訴負責人" % "；".join(parts)


def timing(elapsed, expect):
    """一步花的時間要怎麼寫；不用寫時回傳空字串。"""
    if elapsed < SHOW_SECONDS and (expect or 0) < SHOW_SECONDS:
        return ""
    text = exact(elapsed)
    if expect:
        text += "（預期約 %s）" % minutes(expect)
        if elapsed > overdue_after(expect, 0):
            text += "，比預期慢"
    return text


def run(repo, base=None, fast=False, clear=None, now=None, out=print, clock=time.monotonic):
    repo = os.path.abspath(repo)
    now = now or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    branch = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", ok=(0, 1)) or None
    key = branch or "(不在分支上)"
    path = record_path(repo)
    record = load_record(path)
    mine = record.setdefault(key, {"checks": {}, "cleared": []})
    if clear is not None:
        if not clear.strip():
            raise CannotCheck("--clear 要寫理由，例如「負責人 2026-12-30 說可以繼續」")
        mine["checks"] = {}
        mine.setdefault("cleared", []).append({"at": now, "reason": clear.strip()})
        save_record(path, record)
        out("已經清掉 %s 的計數。理由：%s" % (key, clear.strip()))
        return 0
    config = load_config(repo, base)
    base = config["base"]
    git(repo, "rev-parse", "--verify", "--quiet", base + "^{commit}")
    out("結束前的檢查（%s → %s）" % (key, base))
    if config["default"]:
        out("沒有 %s，用預設" % CONFIG)
    out("本機的規定")
    counts, skipped, stops, failed = {PASS: 0, FAIL: 0, WAIT: 0, SKIP: 0}, [], [], False
    durations = record.setdefault(DURATIONS, {})
    for check in config["checks"]:
        name = check["id"]
        if fast and check.get("slow"):
            result, detail, mark = SKIP, "--fast 不跑慢的", None
        else:
            expect = durations.get(name)
            if (expect or 0) >= ANNOUNCE_SECONDS:
                out("  … %s 開始，預期約 %s" % (name, minutes(expect)))
            started = clock()
            result, detail, mark = run_check(check, repo, base)
            elapsed = clock() - started
            took = timing(elapsed, expect)
            if result == PASS:
                durations[name] = round(elapsed, 1)
        counts[result] += 1
        entry = mine["checks"].get(name)
        if result == FAIL:
            failed = True
            entry = mine["checks"].setdefault(name, {"fails": [], "total": 0})
            entry["fails"] = (entry["fails"] + [{"at": now, "print": mark, "message": detail}])[-20:]
            entry["total"] += 1
            reason = stalled(entry, config["stall"])
            same = sum(1 for item in entry["fails"] if item["print"] == mark)
            detail += "（第 %d 次%s）" % (entry["total"], "，訊息相同" if same > 1 and entry["fails"][-2]["print"] == mark else "")
            if reason:
                stops.append((name, reason))
        elif result in (PASS, WAIT) and entry:
            del mine["checks"][name]
        elif result == SKIP:
            skipped.append("%s：%s" % (name, detail))
        if result != SKIP and took:
            detail = "%s　%s" % (detail, took) if detail else took
        out("  [%s] %-12s %s" % (result if result != WAIT else FAIL, name, detail))
    save_record(path, record)
    out("狀態")
    lines, summary = state_lines(repo, base, branch, config["state"], config["related"])
    for label, text in lines:
        out("  %-8s %s" % (label, text))
    out("")
    for name, (why, items) in stops:
        out("停下來回報：%s %s。" % (name, why))
        previous = None
        for number, item in enumerate(items, 1):
            out("  第 %d 次 %s　%s" % (number, item["at"], "同上" if item["message"].split("（第")[0] == previous else item["message"]))
            previous = item["message"].split("（第")[0]
    if stops:
        out("不要再改。把這幾次的結果交給負責人。負責人說可以繼續之後，執行 --clear 並寫明是誰同意的。")
        out("")
    out("回報用的摘要")
    parts = ["通過 %d" % counts[PASS]]
    if counts[FAIL]:
        parts.append("未通過 %d" % counts[FAIL])
    if counts[WAIT]:
        parts.append("等簽章 %d" % counts[WAIT])
    if counts[SKIP]:
        parts.append("沒有跑 %d（%s）" % (counts[SKIP], "；".join(skipped)))
    out("  本機的規定 %d 項：%s。" % (len(config["checks"]), "、".join(parts)))
    for line in summary:
        out("  " + line)
    out("")
    if stops:
        out("結果：停下來回報")
        return 3
    if failed:
        out("結果：未通過")
        return 1
    out("結果：通過（等簽章）" if counts[WAIT] else "結果：通過")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="結束前的檢查，與修不好就停")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--base", help="目標分支，例如 origin/dev；沒有給就讀 %s" % CONFIG)
    parser.add_argument("--fast", action="store_true", help="不跑標成 slow 的檢查")
    parser.add_argument("--clear", metavar="理由", help="負責人說可以繼續之後，清掉目前分支的計數")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run(args.repo, args.base, args.fast, args.clear)
    except CannotCheck as error:
        print("無法檢查：%s" % error)
        return 2


if __name__ == "__main__":
    sys.exit(main())
