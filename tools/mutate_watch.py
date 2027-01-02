#!/usr/bin/env python3
"""弄壞實驗的觀察者：每隔幾秒看一次實驗的狀態與電腦的狀況，有問題就停掉並寫下原因。

  python tools/mutate_watch.py <狀態目錄>

通常不用自己執行：mutate.py 啟動時會把它帶起來。它和執行者是兩個程序，靠狀態目錄裡的檔案溝通：

  state.json     執行者寫：第幾處、哪個階段、哪些程序、門檻
  watcher.json   觀察者寫：自己還在（執行者看這個，觀察者不見時執行者會停）
  stop-<n>.json  觀察者寫：停掉第 n 份副本正在跑的那一處，以及原因
  stop-all.json  觀察者寫：整個實驗停下來，以及原因
  report.txt     執行者不見時，觀察者寫下它清掉了什麼

觀察的事：
  進度            一處花的時間超過門檻（對照組的 3 倍，而且至少多 30 秒）          → 停這一處
  有沒有在動      一段時間沒有輸出，也幾乎沒用 CPU（有安裝 psutil 才看 CPU）       → 停這一處
  電腦資源        可用的記憶體或磁碟空間低於下限                                  → 全部停
  環境乾不乾淨    實驗中專案的檔案被改過                                          → 全部停
  執行者還在不在  程序不見，但實驗還沒做完                                        → 清掉留下的程序並回報

只停狀態檔記著的程序，不碰別的。只用 Python 標準函式庫。
"""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time

try:
    import psutil
except ImportError:  # 沒有安裝就不看 CPU
    psutil = None

BUSY_SHARE = 0.02      # 一段時間裡用到的 CPU 超過這個比例，算有在動


# ---------- 兩邊共用的小工具 ----------

def read_json(path, default=None):
    """讀不到（不存在、另一邊正在換檔）時回傳 default。"""
    for _ in range(5):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return default
        except (OSError, ValueError):
            time.sleep(0.05)
    return default


def write_json(path, value):
    """先寫到旁邊再換過去，另一邊不會讀到寫一半的。"""
    temporary = "%s.%d.tmp" % (path, os.getpid())
    with open(temporary, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1)
    for attempt in range(20):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:      # Windows：另一邊剛好開著
            time.sleep(0.05)
    os.replace(temporary, path)


def alive(pid):
    if not pid:
        return False
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, int(pid))    # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return code.value == 259                                # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def kill_tree(pid):
    """停掉這個程序和它啟動的程序。測試指令經過 shell，只停 shell 的話測試會留在背景。"""
    if not pid:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    else:
        try:
            os.killpg(int(pid), 9)
        except (ProcessLookupError, PermissionError):
            pass


def unlink(target):
    """只拿掉連結，不能刪到連過去的內容。"""
    if os.name == "nt":
        os.rmdir(target)
    else:
        os.unlink(target)


def remove_copies(top, linked):
    """刪掉暫存的副本。先拿掉連結（例如連到 node_modules 的），才不會刪到連過去的內容。回傳沒辦法刪的原因。"""
    if not top or not os.path.isdir(top):
        return None
    for target in linked or []:
        if os.path.lexists(target):
            try:
                unlink(target)
            except OSError as error:
                return "連結 %s 拿不掉（%s），副本留在 %s，請不要直接刪整個目錄" % (target, error, top)
    shutil.rmtree(top, ignore_errors=True)
    return None


def sweep(temp_folder, prefix="mutate-state-"):
    """清掉以前的實驗留下的副本：執行者已經不在、而副本還在的（被系統整個停掉時，沒有人收尾）。

    狀態目錄本身不刪：裡面的結果可以接續。回傳清掉的說明。
    """
    cleaned = []
    try:
        names = os.listdir(temp_folder)
    except OSError:
        return cleaned
    for name in sorted(names):
        if not name.startswith(prefix):
            continue
        state = read_json(os.path.join(temp_folder, name, "state.json"))
        if not isinstance(state, dict) or alive(state.get("executor_pid")):
            continue
        top = state.get("top")
        if not top or not os.path.isdir(top):
            continue
        for entry in (state.get("slots") or {}).values():
            if alive(entry.get("pid")):
                kill_tree(entry["pid"])
        left = remove_copies(top, state.get("linked"))
        cleaned.append(left or "%s（執行者 %s 已經不在）" % (top, state.get("executor_pid")))
    return cleaned


def free_memory_mb():
    """可用的記憶體（MB）；量不到時回傳 None。"""
    if os.name == "nt":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in
                ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended")]

        status = Status()
        status.length = ctypes.sizeof(Status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return status.available // (1024 * 1024)
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    return None


def free_disk_mb(folder):
    try:
        return shutil.disk_usage(folder).free // (1024 * 1024)
    except OSError:
        return None


def port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", int(port))) == 0


def blocked_by(repo, watch):
    """現在擋著的東西：存在的鎖定檔、被占用的連接埠。回傳說明的清單。"""
    found = ["鎖定檔 %s 存在" % name for name in watch.get("locks") or [] if os.path.exists(os.path.join(repo, name))]
    found += ["連接埠 %s 被占用" % port for port in watch.get("ports") or [] if port_in_use(port)]
    return found


def stat_fingerprint(repo, names):
    """專案的檔案現在的樣子（名稱、大小、修改時間）。內容被改過時會不同。"""
    digest = hashlib.sha256()
    for name in names:
        try:
            info = os.stat(os.path.join(repo, name))
            digest.update(("%s\0%d\0%d\n" % (name, info.st_size, info.st_mtime_ns)).encode("utf-8"))
        except OSError:
            digest.update(("%s\0gone\n" % name).encode("utf-8"))
    return digest.hexdigest()


def cpu_seconds(pid):
    """這個程序和它啟動的程序到現在用掉的 CPU 秒數；量不到時回傳 None。"""
    if psutil is None:
        return None
    try:
        root = psutil.Process(int(pid))
        total = 0.0
        for process in [root] + root.children(recursive=True):
            try:
                times = process.cpu_times()
                total += times.user + times.system
            except psutil.Error:
                pass
        return total
    except psutil.Error:
        return None


# ---------- 觀察 ----------

class Watcher:
    def __init__(self, folder, clock=time.time):
        self.folder = folder
        self.clock = clock
        self.seen = {}          # 副本 → {"index", "size", "active", "cpu"}：上一次看到的輸出大小、最後有在動的時間
        self.ticks = 0

    def path(self, name):
        return os.path.join(self.folder, name)

    def stop_slot(self, slot, entry, reason):
        write_json(self.path("stop-%s.json" % slot), {"index": entry["index"], "reason": reason})
        kill_tree(entry.get("pid"))

    def stop_all(self, state, reason):
        if os.path.exists(self.path("stop-all.json")):
            return
        write_json(self.path("stop-all.json"), {"reason": reason})
        for entry in (state.get("slots") or {}).values():
            kill_tree(entry.get("pid"))

    def quiet_for(self, slot, entry, now):
        """這一處已經多久沒有在動：沒有新的輸出，（量得到的話）也幾乎沒用 CPU。"""
        seen = self.seen.get(slot)
        if seen is None or seen["index"] != entry["index"] or seen.get("pid") != entry.get("pid"):
            seen = self.seen[slot] = {"index": entry["index"], "pid": entry.get("pid"), "size": -1,
                                      "active": entry.get("since", now), "cpu": None, "at": now}
        try:
            size = os.path.getsize(entry["log"])
        except (OSError, KeyError):
            size = seen["size"]
        if size != seen["size"]:
            seen["size"], seen["active"] = size, now
        used = cpu_seconds(entry.get("pid"))
        if used is not None:
            if seen["cpu"] is not None and now > seen["at"] and (used - seen["cpu"]) / (now - seen["at"]) > BUSY_SHARE:
                seen["active"] = now
            seen["cpu"], seen["at"] = used, now
        return now - seen["active"]

    def tick(self):
        """看一次。回傳 False 時觀察者可以結束了。"""
        self.ticks += 1
        now = self.clock()
        state = read_json(self.path("state.json"))
        if state is None:
            return os.path.isdir(self.folder)
        write_json(self.path("watcher.json"), {"pid": os.getpid(), "at": now, "cpu": psutil is not None})
        if state.get("finished"):
            return False
        watch = state.get("watch") or {}
        slots = state.get("slots") or {}
        if not alive(state.get("executor_pid")):
            killed = []
            for entry in slots.values():
                if alive(entry.get("pid")):
                    kill_tree(entry["pid"])
                    killed.append("%s（程序 %s）" % (entry.get("name"), entry["pid"]))
            time.sleep(0.5)     # 程序剛停，檔案可能還開著
            left = remove_copies(state.get("top"), state.get("linked"))
            with open(self.path("report.txt"), "w", encoding="utf-8") as f:
                f.write("執行者（程序 %s）不見了，實驗還沒做完。\n已經有結果的 %d 處留在 state.json，可以接續。\n清掉的程序：%s\n暫存的副本：%s\n" % (
                    state.get("executor_pid"), len(state.get("results") or {}), "、".join(killed) or "沒有", left or "已刪除"))
            return False
        if os.path.exists(self.path("stop-all.json")):
            return True
        memory = free_memory_mb()
        if memory is not None and memory < watch.get("min_free_memory_mb", 0):
            self.stop_all(state, "可用的記憶體 %.1f GB，低於 %.1f GB" % (memory / 1024, watch["min_free_memory_mb"] / 1024))
            return True
        disk = free_disk_mb(self.folder)
        if disk is not None and disk < watch.get("min_free_disk_mb", 0):
            self.stop_all(state, "磁碟的可用空間 %.1f GB，低於 %.1f GB" % (disk / 1024, watch["min_free_disk_mb"] / 1024))
            return True
        every = max(1, int(round(30 / max(state.get("interval", 5), 0.01))))    # 大約每 30 秒比對一次專案的檔案
        if state.get("stat") and (self.ticks % every == 0 or state.get("interval", 5) < 1):
            names = read_json(self.path("files.json"), [])
            if stat_fingerprint(state["repo"], names) != state["stat"]:
                self.stop_all(state, "實驗中專案的檔案被改過，結果對不上現在的程式")
                return True
        for slot, entry in slots.items():
            if os.path.exists(self.path("stop-%s.json" % slot)) or not entry.get("pid"):
                continue
            limit = (state.get("limits") or {}).get(entry.get("command"))
            if not limit:
                continue        # 對照組還沒有量過這條指令，沒有門檻可以比
            spent = now - entry.get("since", now)
            if spent > limit["seconds"]:
                self.stop_slot(slot, entry, "花了 %d 秒，超過門檻 %d 秒（對照組 %d 秒），停在「%s」" % (
                    spent, limit["seconds"], limit["baseline"], entry.get("phase")))
                continue
            quiet = self.quiet_for(slot, entry, now)
            if quiet > limit["quiet"]:
                hints = blocked_by(state["repo"], watch)
                self.stop_slot(slot, entry, "%d 秒沒有輸出%s，停在「%s」%s" % (
                    quiet, "、沒有用 CPU" if psutil is not None else "", entry.get("phase"),
                    "；%s" % "、".join(hints) if hints else ""))
        return True


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    if len(arguments) != 1:
        print("用法：mutate_watch.py <狀態目錄>")
        return 2
    watcher = Watcher(arguments[0])
    while True:
        state = read_json(watcher.path("state.json")) or {}
        try:
            if not watcher.tick():
                return 0
        except Exception as error:      # 觀察者自己出錯時不能默默消失：寫下來，執行者會因為它不見而停
            with open(watcher.path("watcher-error.txt"), "a", encoding="utf-8") as f:
                f.write("%s: %s\n" % (type(error).__name__, error))
            return 1
        time.sleep(state.get("interval", 5))


if __name__ == "__main__":
    sys.exit(main())
