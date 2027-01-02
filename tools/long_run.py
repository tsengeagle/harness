#!/usr/bin/env python3
"""跑很久的指令要有人看著。

  python tools/long_run.py run  --name <名稱> [--expect <秒>] -- <指令…>   # 照常跑，同時記下狀況
  python tools/long_run.py wait --name <名稱>                              # 跑完、超過預期、或看起來卡住時結束
  python tools/long_run.py status --name <名稱>                            # 現在的狀況
  python tools/long_run.py stop --name <名稱>                              # 停掉（只停這一條指令和它啟動的程序）

用法（AI）：run 放在背景；wait 也放在背景。wait 一結束就會被通知：
  結束代碼 0 跑完而且成功；1 跑完但失敗；3 超過預期（指令還在跑）；4 看起來卡住（指令還在跑，除非加 --stop-on-stall）；
  2 沒有這個名稱的紀錄，或執行的程序不見了。
收到 3 或 4 就告訴負責人，然後再執行一次 wait 繼續等。

預期時間：有給 --expect 就用它（這一次跑的東西和上一次不一樣時要給）；沒給就用同一個名稱上一次成功花的時間；
都沒有就只看有沒有卡住。
超過預期：超過預期的 1.5 倍、而且至少多 60 秒時回報一次；之後每再多一個預期時間回報一次。
看起來卡住：5 分鐘沒有輸出，也幾乎沒用 CPU（沒有安裝 psutil 時只看輸出）。

紀錄放在 <專案的 .git>/harness-long-run/，不進版控：
  <名稱>.json          現在的狀況（run 每 2 秒寫一次）
  <名稱>.log           指令的輸出
  <名稱>.history.json  上一次成功花多久
  <名稱>.wait.json     wait 已經回報過什麼（不會重複回報同一件事）

只用 Python 標準函式庫；看 CPU 要 psutil。
"""
import argparse
import os
import re
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mutate_watch import BUSY_SHARE, alive, cpu_seconds, kill_tree, read_json, write_json  # noqa: E402

FOLDER = "harness-long-run"
TICK = 2.0                 # run 多久寫一次狀況、wait 多久看一次
OVERDUE_FACTOR = 1.5       # 超過預期的幾倍算超過
OVERDUE_AT_LEAST = 60      # 而且至少多幾秒
STALL_SECONDS = 300        # 多久沒有動算卡住
LAST_LINE_LENGTH = 200
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

DONE_OK, DONE_FAILED, NO_RECORD, OVERDUE, STALLED = 0, 1, 2, 3, 4


def state_folder(repo):
    """專案的 .git 底下（每個工作目錄自己一份）。不在 git 的工作目錄裡就放在目前的目錄。"""
    done = subprocess.run(["git", "-C", repo, "rev-parse", "--absolute-git-dir"], capture_output=True)
    top = done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else os.path.abspath(repo)
    return os.path.normpath(os.path.join(top, FOLDER))


def paths(folder, name):
    base = os.path.join(folder, name)
    return {"state": base + ".json", "log": base + ".log", "history": base + ".history.json", "wait": base + ".wait.json"}


def minutes(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return "%d 秒" % seconds
    if seconds % 60 == 0 or seconds >= 600:
        return "%d 分鐘" % round(seconds / 60.0)
    return "%d 分 %02d 秒" % (seconds // 60, seconds % 60)


def exact(seconds):
    seconds = int(round(seconds))
    return "%d 秒" % seconds if seconds < 60 else "%d 分 %02d 秒" % (seconds // 60, seconds % 60)


def expected_text(state):
    expect = state.get("expect")
    if not expect:
        return "沒有預期時間"
    return "預期約 %s" % minutes(expect)


def overdue_after(expect, reported):
    """已經回報過 reported 次之後，跑到第幾秒要再回報。沒有預期時間時回傳 None。"""
    if not expect:
        return None
    return max(expect * OVERDUE_FACTOR, expect + OVERDUE_AT_LEAST) + reported * expect


# ---------- run ----------

class Reader(threading.Thread):
    """把指令的輸出寫進紀錄檔與自己的輸出，記下行數、最後一行、最後一次有輸出的時間。"""

    def __init__(self, stream, log, echo, clock):
        super().__init__(daemon=True)
        self.stream, self.log, self.echo, self.clock = stream, log, echo, clock
        self.lines = 0
        self.tail = b""
        self.last_output = None

    def run(self):
        while True:
            chunk = os.read(self.stream.fileno(), 65536)
            if not chunk:
                return
            self.log.write(chunk)
            self.log.flush()
            if self.echo is not None:
                try:
                    self.echo.write(chunk)
                    self.echo.flush()
                except (OSError, ValueError):
                    self.echo = None
            self.lines += chunk.count(b"\n")
            self.tail = (self.tail + chunk)[-4096:]
            self.last_output = self.clock()

    def last_line(self):
        text = self.tail.decode("utf-8", "replace").replace("\r", "\n")
        for line in reversed(text.split("\n")):
            if line.strip():
                return line.strip()[-LAST_LINE_LENGTH:]
        return ""


def run(args, clock=time.time, sleep=time.sleep, out=print, echo=None):
    folder = state_folder(args.repo)
    os.makedirs(folder, exist_ok=True)
    files = paths(folder, args.name)
    previous = read_json(files["state"])
    if previous and not previous.get("finished") and alive(previous.get("runner")):
        out("%s 已經在跑（程序 %s）。先等它跑完，或用 stop 停掉。" % (args.name, previous.get("runner")))
        return NO_RECORD
    history = read_json(files["history"]) or {}
    # 有給就用給的：同一個名稱這一次跑的東西可能不一樣，上一次的時間（例如一開始就出錯、幾秒就結束）不能蓋過它
    expect = args.expect or history.get("seconds")
    source = "你給的" if args.expect else "依上一次成功的時間" if history.get("seconds") else None
    for stale in (files["wait"],):
        if os.path.exists(stale):
            os.remove(stale)
    started = clock()
    state = {"name": args.name, "command": args.command, "runner": os.getpid(), "started": started,
             "expect": expect, "expect_source": source, "finished": False}
    out("開始：%s（%s）" % (args.name, "%s，%s" % (expected_text(state), source) if expect else "沒有預期時間，只看有沒有卡住"))
    out("狀態：%s" % files["state"])
    sys.stdout.flush()
    with open(files["log"], "wb") as log:
        kwargs = {"start_new_session": True} if os.name != "nt" else {}
        try:
            child = subprocess.Popen(args.command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=args.repo, **kwargs)
        except OSError as error:
            out("執行不了：%s" % error)
            return NO_RECORD
        reader = Reader(child.stdout, log, echo, clock)
        reader.start()
        state["pid"] = child.pid
        cpu_before, busy_at = cpu_seconds(child.pid), started
        while True:
            code = child.poll()
            now = clock()
            cpu_now = cpu_seconds(child.pid) if code is None else None
            if cpu_now is not None and cpu_before is not None and cpu_now - cpu_before > BUSY_SHARE * TICK:
                busy_at = now
            if cpu_now is not None:
                cpu_before = cpu_now
            state.update({"updated": now, "lines": reader.lines, "last_line": reader.last_line(),
                          "last_output": reader.last_output, "busy_at": busy_at, "cpu_seen": cpu_now is not None or
                          state.get("cpu_seen", False)})
            if code is not None:
                reader.join(timeout=10)
                child.stdout.close()
                state.update({"finished": True, "returncode": code, "seconds": now - started,
                              "lines": reader.lines, "last_line": reader.last_line()})
                write_json(files["state"], state)
                break
            write_json(files["state"], state)
            sleep(TICK)
    if state["returncode"] == 0:
        write_json(files["history"], {"seconds": state["seconds"], "at": clock()})
    for line in describe(state, files, clock()):
        out(line)
    return state["returncode"]


# ---------- 看狀況 ----------

def quiet_for(state, now):
    """多久沒有動：沒有輸出，也幾乎沒用 CPU。"""
    marks = [state.get("started") or now]
    if state.get("last_output"):
        marks.append(state["last_output"])
    if state.get("cpu_seen") and state.get("busy_at"):
        marks.append(state["busy_at"])
    return now - max(marks)


def progress_lines(state, now):
    lines = ["  輸出到第 %d 行，最後一行：%s" % (state.get("lines", 0), state.get("last_line") or "（還沒有輸出）")]
    if state.get("last_output"):
        activity = "最近一次有輸出：%s前。" % exact(now - state["last_output"])
    else:
        activity = "還沒有輸出。"
    if state.get("cpu_seen"):
        activity += "最近一次用到 CPU：%s前。" % exact(now - state.get("busy_at", now))
    else:
        activity += "看不到 CPU（沒有安裝 psutil）。"
    lines.append("  " + activity)
    return lines


def describe(state, files, now):
    name = state["name"]
    if state.get("finished"):
        return ["跑完：%s 花了 %s（%s），結束代碼 %s" % (name, exact(state["seconds"]), expected_text(state),
                                                state["returncode"]),
                "  輸出：%s" % files["log"]]
    elapsed = now - state["started"]
    if not alive(state.get("runner")):
        return ["執行的程序不見了：%s 跑到 %s 的時候（%s），沒有留下結果" % (name, exact(elapsed), expected_text(state)),
                "  輸出：%s" % files["log"]] + progress_lines(state, state.get("updated", now))
    return ["還在跑：%s 已經跑 %s（%s）" % (name, exact(elapsed), expected_text(state))] + progress_lines(state, now)


def check(state, waited, now, stall_seconds=STALL_SECONDS):
    """回傳 (結果代碼或 None, 要印的行)。waited 記著已經回報過什麼，會被更新。"""
    name = state["name"]
    if state.get("finished"):
        return (DONE_OK if state["returncode"] == 0 else DONE_FAILED), None
    if not alive(state.get("runner")):
        return NO_RECORD, None
    elapsed = now - state["started"]
    threshold = overdue_after(state.get("expect"), waited.get("overdue", 0))
    if threshold is not None and elapsed > threshold:
        waited["overdue"] = waited.get("overdue", 0) + 1
        return OVERDUE, ["超過預期：%s 已經跑 %s（%s）" % (name, exact(elapsed), expected_text(state)), "  還在跑。"
                         ] + progress_lines(state, now)
    quiet = quiet_for(state, now)
    mark = state.get("last_output") or state.get("started")
    if quiet > stall_seconds and waited.get("stalled_at") != mark:
        waited["stalled_at"] = mark
        what = "也幾乎沒用 CPU" if state.get("cpu_seen") else "看不到 CPU（沒有安裝 psutil），只看輸出"
        return STALLED, ["看起來卡住：%s 已經 %s沒有輸出，%s" % (name, minutes(quiet), what),
                         "  已經跑 %s（%s）。最後一行：%s" % (exact(elapsed), expected_text(state),
                                                      state.get("last_line") or "（還沒有輸出）")]
    return None, None


def wait(args, clock=time.time, sleep=time.sleep, out=print):
    files = paths(state_folder(args.repo), args.name)
    while True:
        state = read_json(files["state"])
        if state is None:
            out("沒有 %s 的紀錄（%s）。先用 run 開始。" % (args.name, files["state"]))
            return NO_RECORD
        waited = read_json(files["wait"]) or {}
        code, lines = check(state, waited, clock(), args.stall)
        if code is None:
            sleep(TICK)
            continue
        if code in (OVERDUE, STALLED):
            write_json(files["wait"], waited)
            for line in lines:
                out(line)
            if code == STALLED and args.stop_on_stall:
                kill_tree(state.get("pid"))
                out("  已經停掉它（--stop-on-stall）。")
            elif code == STALLED:
                out("  沒有停掉它。要停：python tools/long_run.py stop --name %s" % args.name)
            return code
        for line in describe(state, files, clock()):
            out(line)
        return code


def status(args, clock=time.time, out=print):
    files = paths(state_folder(args.repo), args.name)
    state = read_json(files["state"])
    if state is None:
        out("沒有 %s 的紀錄（%s）。" % (args.name, files["state"]))
        return NO_RECORD
    for line in describe(state, files, clock()):
        out(line)
    return 0


def stop(args, out=print):
    files = paths(state_folder(args.repo), args.name)
    state = read_json(files["state"])
    if state is None or state.get("finished") or not alive(state.get("runner")):
        out("%s 沒有在跑。" % args.name)
        return NO_RECORD
    kill_tree(state.get("pid"))
    out("已經停掉 %s（程序 %s 和它啟動的程序）。" % (args.name, state.get("pid")))
    return 0


def name_type(value):
    if not NAME.match(value):
        raise argparse.ArgumentTypeError("名稱只能用英數字、點、底線、減號")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="跑很久的指令要有人看著")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("run", "wait", "status", "stop"):
        sub = commands.add_parser(action)
        sub.add_argument("--name", required=True, type=name_type, help="這條指令的名稱；同一個名稱共用預期時間")
        sub.add_argument("--repo", default=".", help="專案的位置（預設目前的目錄）")
        if action == "run":
            sub.add_argument("--expect", type=float, help="預期幾秒；沒給就用上一次成功花的時間")
            sub.add_argument("command", nargs=argparse.REMAINDER, help="-- 之後是要跑的指令")
        if action == "wait":
            sub.add_argument("--stall", type=float, default=STALL_SECONDS, help="多少秒沒有動算卡住（預設 300）")
            sub.add_argument("--stop-on-stall", action="store_true", help="看起來卡住時停掉它")
    args = parser.parse_args(argv)
    if args.action == "run":
        if args.command[:1] == ["--"]:
            args.command = args.command[1:]
        if not args.command:
            parser.error("-- 之後要有指令")
        return run(args, echo=getattr(sys.stdout, "buffer", None))
    return {"wait": wait, "status": status, "stop": stop}[args.action](args)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
