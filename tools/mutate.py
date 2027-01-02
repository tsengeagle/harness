#!/usr/bin/env python3
"""弄壞實驗：在暫存的副本裡逐一改壞程式，確認測試會變紅。不動工作目錄，只用 Python 標準函式庫與 git。

  python tools/mutate.py <實驗.json> [--repo <專案>] [--jobs 4] [--timeout 300] [--resume <狀態目錄>]

實驗檔：
  {
    "test": "python -m pytest -q tests/test_loan.py",     預設的測試指令
    "link": ["node_modules"],                              不在 git 裡、但測試要用的目錄，連過去用
    "count": "(\\d+) passed",                               怎麼從輸出讀測試總數（正規表示式，括號圈出數字）；可以不寫
    "watch": { "locks": ["node_modules/.ngcc_lock_file"], "ports": [9876], "quiet_seconds": 180 },   可以不寫
    "mutations": [
      {"name": "借走的還能借", "file": "app/loan.py",
       "old": "if loan.open:", "new": "if False:",
       "test": "...", "expect": "test_cannot_borrow_twice"}   test、expect 可以不寫
    ]
  }

- 先在沒有改壞的副本跑一次全部的測試指令（對照組），不是綠的就停下來：本來就紅的測試證明不了什麼。
- old 在檔案裡要剛好出現一次。
- 副本的內容是 git 追蹤的檔案，加上還沒提交的修改與新檔案。
- 每做完一處就印一行。結果有三種：
    抓到    測試變紅（寫了 expect 的話，輸出裡要有它）
    沒抓到  測試沒有變紅，或變紅但輸出沒有 expect
    沒跑成  逾時、卡住被停掉，或測試總數和對照組不同又沒有 expect 可以證明原因。不算抓到，也不算沒抓到
- 有觀察者看著（mutate_watch.py，自動啟動）：一處花太久、沒有在動、記憶體或磁碟不夠、專案的檔案被改過，
  它會停掉並寫下原因。門檻取自對照組：時間是對照組的 3 倍而且至少多 30 秒；沒有輸出是對照組最長沉默的 2 倍、至少 60 秒。
  watch 可以調：interval、slow_factor、slow_extra_seconds、quiet_factor、quiet_seconds、min_free_memory_mb、min_free_disk_mb。
  對照組還沒有門檻可以比，固定看「多久沒有輸出」：baseline_quiet_seconds，預設 120 秒。
  locks 是鎖定檔（相對於專案），內容是程序編號而那個程序不在時不開始；ports 被占用時不開始。
- 一處有問題只停那一處；連續 2 處沒跑成就全部停。沒跑成的最後重跑一次，一次只跑一處。
- 全部停下來、或有沒跑成的時候，結果留在狀態目錄，用 --resume 接續。實驗檔或程式改過就不能接續。

結束代碼：0 全部抓到，1 有沒抓到的，2 有沒跑成的、停下來了，或無法執行。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mutate_watch  # noqa: E402


class CannotRun(Exception):
    pass


def tracked(repo):
    done = subprocess.run(["git", "-C", repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                          capture_output=True)
    if done.returncode:
        raise CannotRun("不是 git 的工作目錄：%s" % repo)
    names = {name for name in done.stdout.decode("utf-8").split("\0") if name}
    return sorted(name for name in names if os.path.isfile(os.path.join(repo, name)))


def link(source, target):
    if os.name == "nt":     # 符號連結要權限，junction 不用
        done = subprocess.run(["cmd", "/c", "mklink", "/J", os.path.normpath(target), os.path.normpath(source)],
                              capture_output=True)
        if done.returncode:
            raise CannotRun("連不到 %s" % source)
    else:
        os.symlink(source, target)


def make_copy(repo, files, links, folder):
    for name in files:
        target = os.path.join(folder, name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(os.path.join(repo, name), target)
    for name in links:
        source = os.path.join(repo, name)
        if not os.path.isdir(source):
            raise CannotRun("link 的目錄不存在：%s" % name)
        os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
        link(os.path.realpath(source), os.path.join(folder, name))


RESULTS = ("抓到", "沒抓到", "沒跑成")
WATCH_DEFAULTS = {"interval": 5, "slow_factor": 3, "slow_extra_seconds": 30, "quiet_factor": 2, "quiet_seconds": None,
                  "baseline_quiet_seconds": 120,
                  "min_free_memory_mb": 1024, "min_free_disk_mb": 1024, "locks": [], "ports": []}
MIN_QUIET = 60          # 沒有寫 quiet_seconds 時，沒有輸出的門檻至少這麼多秒


class Stopped(Exception):
    """整個實驗要停下來。已經有結果的留著，可以接續。"""


def load(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    extra = set(plan) - {"test", "link", "mutations", "count", "watch"}
    if extra or not plan.get("mutations"):
        raise CannotRun("實驗檔要有 mutations，不認得的欄位：%s" % ("、".join(sorted(extra)) or "沒有"))
    for item in plan["mutations"]:
        item.setdefault("test", plan.get("test"))
        missing = [key for key in ("name", "file", "old", "new", "test") if not isinstance(item.get(key), str)]
        extra = set(item) - {"name", "file", "old", "new", "test", "expect"}
        if missing or extra:
            raise CannotRun("%s：缺少 %s；不認得 %s" % (item.get("name"), "、".join(missing) or "沒有", "、".join(sorted(extra)) or "沒有"))
    if "count" in plan:
        try:
            if not isinstance(plan["count"], str) or re.compile(plan["count"]).groups < 1:
                raise CannotRun("count 要是正規表示式，並用括號圈出測試總數")
        except re.error as error:
            raise CannotRun("count 不是合法的正規表示式：%s" % error)
    watch = plan.get("watch", {})
    if not isinstance(watch, dict) or set(watch) - set(WATCH_DEFAULTS):
        raise CannotRun("watch 不認得的欄位：%s" % "、".join(sorted(set(watch) - set(WATCH_DEFAULTS))) if isinstance(watch, dict)
                        else "watch 要是對應表")
    plan["watch"] = dict(WATCH_DEFAULTS, **watch)
    return plan


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def broken(text, item):
    """改壞之後的內容。換行寫法跟著檔案。"""
    crlf = "\r\n" in text
    plain = text.replace("\r\n", "\n")
    count = plain.count(item["old"])
    if count != 1:
        raise CannotRun("%s：old 在 %s 出現 %d 次，要剛好一次" % (item["name"], item["file"], count))
    if item["old"] == item["new"]:
        raise CannotRun("%s：old 和 new 相同" % item["name"])
    plain = plain.replace(item["old"], item["new"])
    return plain.replace("\n", "\r\n") if crlf else plain


def test_count(pattern, out):
    """輸出裡的測試總數：最後一個符合的地方。沒有規則、或讀不到時是 None。"""
    if not pattern:
        return None
    found = None
    for match in re.finditer(pattern, out):
        numbers = [group for group in match.groups() if group is not None]
        if numbers:
            found = numbers[0]
    try:
        return int(found)
    except (TypeError, ValueError):
        return None


def stale_locks(repo, watch):
    """鎖定檔的主人已經不在：檔案的內容是一個程序編號，而那個程序不在了。"""
    found = []
    for name in watch.get("locks") or []:
        path = os.path.join(repo, name)
        if not os.path.isfile(path):
            continue
        try:
            owner = int(read(path).strip())
        except (ValueError, OSError):
            continue
        if not mutate_watch.alive(owner):
            found.append("鎖定檔 %s 的主人（程序 %d）已經不在，要先刪掉這個檔案" % (name, owner))
    return found


def experiment_key(repo, plan, files):
    """實驗檔與程式的內容。接續時要相同：程式改過，之前的結果就對不上。"""
    digest = hashlib.sha256()
    digest.update(json.dumps({key: plan[key] for key in sorted(plan)}, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    for name in files:
        digest.update(name.encode("utf-8") + b"\0")
        with open(os.path.join(repo, name), "rb") as f:
            digest.update(hashlib.sha256(f.read()).digest())
    return digest.hexdigest()


class Experiment:
    def __init__(self, repo, plan, jobs, timeout, say, resume=None, watch=True):
        self.repo, self.plan, self.timeout, self.say = repo, plan, timeout, say
        self.mutations = plan["mutations"]
        self.watch_config = plan["watch"]
        self.use_watcher = watch
        self.lock = threading.Lock()
        self.results = {}           # 第幾處（字串）→ {"result", "detail", "seconds"}
        self.slots = {}             # 副本 → 現在在做什麼
        self.limits = {}            # 測試指令 → 門檻
        self.baseline = {}          # 測試指令 → {"seconds", "quiet", "count"}
        self.stop_reason = None
        self.unrun_in_a_row = 0
        self.printed = 0
        for item in self.mutations:      # 寫錯的先說，不要等跑到一半
            path = os.path.join(repo, item["file"])
            if not os.path.isfile(path):
                raise CannotRun("%s：沒有 %s" % (item["name"], item["file"]))
            broken(read(path), item)
        self.files, self.links = tracked(repo), plan.get("link", [])
        unknown = sorted({item["file"] for item in self.mutations} - set(self.files))
        if unknown:
            raise CannotRun("被 .gitignore 排除，不會進副本：%s" % "、".join(unknown))
        self.key = experiment_key(repo, plan, self.files)
        self.jobs = max(1, min(jobs, len(self.mutations)))
        if resume:
            earlier = mutate_watch.read_json(os.path.join(resume, "state.json"))
            if earlier is None:
                raise CannotRun("接續的目錄沒有 state.json：%s" % resume)
            if earlier.get("key") != self.key:
                raise CannotRun("實驗檔或程式改過，不能接續。之前的結果對不上現在的程式，請從頭再跑")
            self.results = {index: found for index, found in (earlier.get("results") or {}).items()
                            if found.get("result") in ("抓到", "沒抓到")}
            self.folder = resume
            for name in os.listdir(resume):
                if name.startswith("stop-") or name in ("report.txt", "watcher.json", "watcher-error.txt"):
                    os.remove(os.path.join(resume, name))
        else:
            self.folder = tempfile.mkdtemp(prefix="mutate-state-")
        self.top = None
        self.watcher = None

    # ----- 狀態檔 -----

    def path(self, name):
        return os.path.join(self.folder, name)

    def save(self, finished=False):
        mutate_watch.write_json(self.path("state.json"), {
            "key": self.key, "executor_pid": os.getpid(), "repo": self.repo, "total": len(self.mutations),
            "interval": self.watch_config["interval"], "watch": self.watch_config, "limits": self.limits,
            "stat": getattr(self, "stat", None), "slots": self.slots, "results": self.results, "finished": finished,
            "top": self.top, "linked": getattr(self, "linked", [])})

    def set_slot(self, slot, **entry):
        with self.lock:
            if entry:
                self.slots[slot] = entry
            else:
                self.slots.pop(slot, None)
            self.save()

    # ----- 觀察者 -----

    def start_watcher(self):
        if not self.use_watcher:
            return
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        self.watcher = subprocess.Popen([sys.executable, os.path.abspath(mutate_watch.__file__), self.folder],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
        deadline = time.time() + 30
        while mutate_watch.read_json(self.path("watcher.json")) is None:
            if self.watcher.poll() is not None or time.time() > deadline:
                raise CannotRun("觀察者沒有啟動起來")
            time.sleep(0.05)
        self.say("觀察者  已啟動（每 %s 秒），狀態在 %s" % (self.watch_config["interval"], self.folder))

    def check_stop(self):
        """整個實驗要不要停：觀察者說的，或觀察者自己不見了。"""
        if self.stop_reason:
            raise Stopped(self.stop_reason)
        order = mutate_watch.read_json(self.path("stop-all.json"))
        if order:
            self.stop_reason = order["reason"]
            raise Stopped(self.stop_reason)
        if self.watcher is not None:
            beat = mutate_watch.read_json(self.path("watcher.json")) or {}
            late = time.time() - beat.get("at", 0) > max(6 * self.watch_config["interval"], 15)
            if self.watcher.poll() is not None or late:
                note = ""
                if os.path.exists(self.path("watcher-error.txt")):
                    note = "：" + read(self.path("watcher-error.txt")).strip()[-300:]
                self.stop_reason = "觀察者不見了，沒有人看著，不繼續跑%s" % note
                raise Stopped(self.stop_reason)

    # ----- 跑一次測試 -----

    def run_test(self, command, folder, slot, index, name, phase):
        """回傳 (結束代碼, 輸出, 秒數, 最長沒有輸出的秒數, 被觀察者停掉的原因)。逾時的結束代碼是 None。"""
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
        log = self.path("output-%s.log" % slot)
        stop_file = self.path("stop-%s.json" % slot)
        if os.path.exists(stop_file):
            os.remove(stop_file)
        started = time.time()
        with open(log, "wb") as sink:
            process = subprocess.Popen(command, shell=True, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                       stdout=sink, stderr=subprocess.STDOUT, **options)
            self.set_slot(slot, index=index, name=name, pid=process.pid, log=log, since=started, command=command, phase=phase)
            size, changed, quiet, code = -1, started, 0.0, None
            try:
                while True:
                    try:
                        code = process.wait(timeout=0.2)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    now = time.time()
                    current = os.path.getsize(log)
                    if current != size:
                        size, changed = current, now
                    quiet = max(quiet, now - changed)
                    if now - started > self.timeout:
                        mutate_watch.kill_tree(process.pid)
                        process.wait()
                        code = None
                        break
                    self.check_stop()
            except BaseException:
                mutate_watch.kill_tree(process.pid)
                process.wait()
                raise
            finally:
                self.set_slot(slot)
        seconds = time.time() - started
        with open(log, "rb") as f:
            out = f.read().decode("utf-8", "replace")
        order = mutate_watch.read_json(stop_file)
        if order:
            os.remove(stop_file)
        return code, out, seconds, quiet, (order or {}).get("reason")

    # ----- 一處 -----

    def judge(self, item, code, out, stopped):
        """這一處算哪一種。回傳 (結果, 說明)。"""
        if stopped:
            return "沒跑成", stopped
        if code is None:
            return "沒跑成", "超過 %d 秒（--timeout）" % self.timeout
        if code == 0:
            return "沒抓到", "測試沒有變紅"
        expected = item.get("expect")
        if expected and expected not in out:
            return "沒抓到", "變紅，但輸出沒有「%s」：可能是別的原因失敗" % expected
        want = self.baseline[item["test"]]["count"]
        if want is not None:
            got = test_count(self.plan.get("count"), out)
            if got != want:
                problem = "讀不到測試總數" if got is None else "測試總數 %d，和對照組的 %d 不同" % (got, want)
                if not expected:      # 沒有 expect 可以證明是對的原因：可能是編譯失敗或中途當掉
                    return "沒跑成", "%s，也沒有寫 expect，分不出是不是對的原因" % problem
                return "抓到", "%s；輸出有「%s」" % (problem, expected)
        return "抓到", ""

    def one(self, index, folders):
        item = self.mutations[index]
        with self.lock:
            slot = folders.pop()
        folder = os.path.join(self.top, slot)
        path = os.path.join(folder, item["file"])
        original = read(path)
        try:
            write(path, broken(original, item))
            code, out, seconds, _, stopped = self.run_test(item["test"], folder, slot, index, item["name"], "執行測試")
        finally:
            write(path, original)
            clean = read(path) == original
            with self.lock:
                folders.append(slot)
        if not clean:
            self.stop_reason = "副本沒有還原：%s" % item["file"]
            raise Stopped(self.stop_reason)
        result, detail = self.judge(item, code, out, stopped)
        return {"result": result, "detail": detail, "seconds": round(seconds)}

    def record(self, index, found, rerun=False):
        with self.lock:
            self.results[str(index)] = found
            self.save()
            self.printed += 1
            self.unrun_in_a_row = self.unrun_in_a_row + 1 if found["result"] == "沒跑成" else 0
            self.say("[%*d/%d] %s  %s%s  %d 秒" % (
                len(str(len(self.mutations))), index + 1, len(self.mutations), found["result"].ljust(3, "　"),
                self.mutations[index]["name"], "：" + found["detail"] if found["detail"] else "", found["seconds"]))
            if self.unrun_in_a_row >= 2 and not rerun and not self.stop_reason:
                self.stop_reason = "連續 2 處沒跑成，先停下來看原因"

    # ----- 整個實驗 -----

    def prepare(self):
        blocked = stale_locks(self.repo, self.watch_config) + [
            "連接埠 %s 被占用" % port for port in self.watch_config["ports"] if mutate_watch.port_in_use(port)]
        if blocked:
            raise CannotRun("被擋住：%s" % "；".join(blocked))
        self.top = tempfile.mkdtemp(prefix="mutate-")
        self.linked = []
        for slot in range(self.jobs):
            folder = os.path.join(self.top, str(slot))
            os.makedirs(folder)
            self.linked += [os.path.join(folder, name) for name in self.links]
            make_copy(self.repo, self.files, self.links, folder)
        mutate_watch.write_json(self.path("files.json"), self.files)
        self.stat = mutate_watch.stat_fingerprint(self.repo, self.files)
        self.save()

    def run_baseline(self):
        config = self.watch_config
        for command in sorted({item["test"] for item in self.mutations}):
            # 對照組還沒有自己的門檻可以比：先用固定的「多久沒有輸出」看著，時間由 --timeout 管
            self.limits[command] = {"baseline": 0, "seconds": 10 ** 9, "quiet": config["baseline_quiet_seconds"]}
            self.save()
            code, out, seconds, quiet, stopped = self.run_test(command, os.path.join(self.top, "0"), "0", -1, "對照組", "對照組")
            del self.limits[command]
            if stopped or code != 0:
                hints = mutate_watch.blocked_by(self.repo, config)
                blocked = "\n現在擋著的：%s" % "、".join(hints) if hints and not stopped else ""
                if stopped:
                    raise CannotRun("對照組沒有跑完（還沒改壞就卡住）：%s\n%s" % (command, stopped))
                if code is None:
                    raise CannotRun("對照組超過 %d 秒（--timeout）沒有跑完：%s%s" % (self.timeout, command, blocked))
                raise CannotRun("還沒改壞，測試就沒有通過：%s%s\n%s" % (command, blocked, out[-2000:]))
            count = test_count(self.plan.get("count"), out)
            if self.plan.get("count") and count is None:
                raise CannotRun("count 的規則在對照組的輸出裡讀不到測試總數：%s" % command)
            self.baseline[command] = {"seconds": seconds, "quiet": quiet, "count": count}
            self.limits[command] = {
                "baseline": round(seconds),
                "seconds": max(config["slow_factor"] * seconds, seconds + config["slow_extra_seconds"]),
                "quiet": config["quiet_seconds"] if config["quiet_seconds"] is not None
                else max(config["quiet_factor"] * quiet, MIN_QUIET)}
            self.say("對照組  %s  %d 秒%s，最長 %d 秒沒有輸出" % (
                command, seconds, "，測試 %d 個" % count if count is not None else "", quiet))
        self.save()

    def run_all(self):
        todo = [index for index in range(len(self.mutations)) if str(index) not in self.results]
        if len(todo) < len(self.mutations):
            self.say("接續    已經有結果的 %d 處不重跑" % (len(self.mutations) - len(todo)))
        folders = [str(slot) for slot in range(self.jobs)]

        def job(index):
            self.check_stop()
            found = self.one(index, folders)
            self.record(index, found)

        with ThreadPoolExecutor(self.jobs) as pool:
            for future in [pool.submit(job, index) for index in todo]:
                try:
                    future.result()
                except Stopped:
                    pass
        self.check_stop()
        again = [index for index in range(len(self.mutations)) if self.results[str(index)]["result"] == "沒跑成"]
        for index in again:     # 沒跑成的最後重跑一次，一次只跑一處：多半是資源搶不過
            self.say("重跑    %s（一次只跑一處）" % self.mutations[index]["name"])
            found = self.one(index, folders)
            if found["result"] != "沒跑成":
                found["detail"] = (found["detail"] + "；" if found["detail"] else "") + "重跑後"
            self.record(index, found, rerun=True)
            self.check_stop()

    def summary(self):
        counts = {name: sum(1 for found in self.results.values() if found["result"] == name) for name in RESULTS}
        self.say("")
        self.say("弄壞 %d 處：抓到 %d、沒抓到 %d、沒跑成 %d%s" % (
            len(self.mutations), counts["抓到"], counts["沒抓到"], counts["沒跑成"],
            "、還沒跑 %d" % (len(self.mutations) - len(self.results)) if len(self.results) < len(self.mutations) else ""))
        for name in ("沒抓到", "沒跑成"):
            listed = [self.mutations[int(index)]["name"] for index, found in sorted(self.results.items(), key=lambda pair: int(pair[0]))
                      if found["result"] == name]
            if listed:
                self.say("%s：%s" % (name, "、".join(listed)))
        skipped = []
        if not self.plan.get("count"):
            skipped.append("測試總數（實驗檔沒有寫 count）")
        beat = mutate_watch.read_json(self.path("watcher.json")) or {}
        if not self.use_watcher:
            skipped.append("觀察者（--no-watch）")
        elif not beat.get("cpu"):
            skipped.append("CPU（沒有安裝 psutil，只看有沒有輸出）")
        if mutate_watch.free_memory_mb() is None:
            skipped.append("記憶體（這個系統量不到）")
        if skipped:
            self.say("沒有檢查的：%s" % "；".join(skipped))
        return counts

    def run(self):
        """回傳結束代碼：0 全部抓到，1 有沒抓到的，2 有沒跑成的或停下來了。"""
        keep = False
        try:
            for line in mutate_watch.sweep(tempfile.gettempdir()):
                self.say("清掉    以前的實驗留下的副本：%s" % line)
            self.save()
            self.start_watcher()
            self.prepare()
            self.run_baseline()
            self.run_all()
            counts = self.summary()
            if counts["沒跑成"]:
                keep = True
                self.say("結果：有沒跑成的，不算完成。接續：--resume %s" % self.folder)
                return 2
            self.say("結果：%s" % ("有沒抓到的" if counts["沒抓到"] else "全部抓到"))
            return 1 if counts["沒抓到"] else 0
        except Stopped as stop:
            keep = True
            self.summary()
            self.say("全部停：%s" % stop)
            self.say("已經有結果的留著。接續：--resume %s" % self.folder)
            self.say("結果：無法執行")
            return 2
        except BaseException:
            keep = bool(self.results)
            raise
        finally:
            self.slots = {}
            self.save()         # 副本刪完才算結束：收尾到一半被停掉的話，下一次啟動會清
            if self.top:
                for target in self.linked:
                    if os.path.lexists(target):
                        mutate_watch.unlink(target)
                shutil.rmtree(self.top, ignore_errors=True)
                self.top = None
            self.save(finished=True)
            if self.watcher is not None:
                try:
                    self.watcher.wait(timeout=max(3 * self.watch_config["interval"], 5))
                except subprocess.TimeoutExpired:
                    mutate_watch.kill_tree(self.watcher.pid)
            if not keep:
                shutil.rmtree(self.folder, ignore_errors=True)


def tell(line):
    """馬上印出來。輸出接到檔案或管線時，不這樣做的話要等到結束才看得到進度。"""
    print(line, flush=True)


def experiment(repo, plan, jobs, timeout, say=tell, resume=None, watch=True):
    return Experiment(repo, plan, jobs, timeout, say, resume, watch).run()


def main(argv=None):
    parser = argparse.ArgumentParser(description="弄壞實驗：改壞程式，確認測試會變紅")
    parser.add_argument("plan")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--jobs", type=int, default=4, help="同時跑幾份，預設 4")
    parser.add_argument("--timeout", type=int, default=300, help="每次測試最多幾秒，預設 300；觀察者的門檻通常會先到")
    parser.add_argument("--resume", metavar="狀態目錄", help="接續上一次停下來的實驗：已經有結果的不重跑")
    parser.add_argument("--no-watch", action="store_true", help="不啟動觀察者（不建議；結果會寫明沒有人看著）")
    options = parser.parse_args(argv)
    try:
        return experiment(os.path.abspath(options.repo), load(options.plan), options.jobs, options.timeout,
                          resume=options.resume, watch=not options.no_watch)
    except (CannotRun, ValueError) as error:
        tell("無法執行：%s" % error)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
