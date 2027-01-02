#!/usr/bin/env python3
"""找出和日期綁在一起的測試：把測試看到的「現在」移到幾個未來的日期，各跑一次
。

  python tools/time_travel.py --repo . -- python -m pytest -q                       # Python（pytest）
  python tools/time_travel.py --repo . --js-entry src/test.ts -- npm test -- --watch=false   # 瀏覽器裡跑的前端測試
  python tools/time_travel.py --repo . --dates 2027-01-18,2030-03-15T10:00:00+08:00 -- <指令…>
  python tools/time_travel.py restore --js-entry src/test.ts                         # 中途被中斷時，把前端的進入點還原

做的事：先用真實時間跑一次（要全部通過，不然後面分不出是誰造成的），再照日期一個一個跑，最後印出每個失敗的測試
最早在哪個日期失敗。一次只跑一個。全部通過時結束代碼 0；有日期失敗 1；真實時間就失敗、或假時鐘沒有生效 2。

怎麼換時間：
- Python：設定 CLOCK_TARGET，並用 PYTEST_ADDOPTS 載入旁邊的 clock_shift.py。指令照 CI 的寫就好，不用改。
- 前端：--js-entry 指到測試的進入點（Karma 的 src/test.ts、Jest 的 setup 檔）。跑之前在檔案最前面加一段假時鐘，
  跑完拿掉；不用提交。那一段是一般的 JavaScript，TypeScript 也收。

預設的日期：今天之後 16、31、92、200、424、1170 天（半個月、一個月、一季、半年多、一年多、三年多）。
每一次的輸出放在 <專案的 .git>/harness-time-travel/，不進版控。跑很久時用 tools/long_run.py 包起來。
查不到的：一天之內不同時段、不是測試行程看到的時間（資料庫伺服器、別的服務）、沒有被這條指令跑到的測試。
只用 Python 標準函式庫。
"""
import argparse
import datetime
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DAYS = (16, 31, 92, 200, 424, 1170)
MARK = "CLOCK-SHIFT"
BEGIN = "// ==== harness time_travel：暫時的假時鐘，不要提交 ===="
END = "// ==== harness time_travel 結束 ===="
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
# pytest 的摘要行；Karma／Jasmine 的「<瀏覽器> (<系統>) <測試名稱> FAILED」
PYTEST_LINE = re.compile(r"^(?:FAILED|ERROR) (\S+)")
KARMA_LINE = re.compile(r"^[^()\n]*\([^)]*\) (.+) FAILED$")

JS_SHIM = r"""
(function () {
  var RealDate = Date;
  var realNow = RealDate.now;
  var offset = RealDate.parse('%(target)s') - realNow.call(RealDate);
  var now = function () { return realNow.call(RealDate) + offset; };
  // 測試自己換掉 Date.now（spyOn）時，用它換的那個
  var current = function () { return RealDate.now !== realNow ? RealDate.now() : now(); };
  var Shifted = new Proxy(RealDate, {
    construct: function (target, args) { return args.length ? Reflect.construct(target, args) : new target(current()); },
    apply: function (target) { return new target(current()).toString(); },
    get: function (target, key) { return key === 'now' && target.now === realNow ? now : Reflect.get(target, key); }
  });
  var install = function () { Object.defineProperty(globalThis, 'Date', { value: Shifted, writable: true, configurable: true }); };
  install();
  // 測試框架的假時鐘（jasmine 的 mockDate）卸下後會換回真的，每個測試開始前再換一次
  if (typeof beforeEach === 'function') { beforeEach(function () { if (globalThis.Date === RealDate) { install(); } }); }
  console.log('%(mark)s 假裝現在是 ' + new Date().toISOString());
})();
"""


def clean(text):
    return ANSI.sub("", text)


def failing(text):
    """輸出裡失敗的測試名稱（照出現的順序，不重複）。認 pytest 和 Karma 的寫法；別的框架只看結束代碼。"""
    found = []
    for line in clean(text).splitlines():
        line = line.strip()
        match = PYTEST_LINE.match(line) or KARMA_LINE.match(line)
        if match and match.group(1) not in found:
            found.append(match.group(1))
    return found


def targets(args, today):
    if args.dates:
        result = []
        for item in args.dates.split(","):
            item = item.strip()
            moment = datetime.datetime.fromisoformat(item if "T" in item else item + "T10:00:00")
            result.append(moment.astimezone() if moment.tzinfo is None else moment)
        return result
    days = [int(item) for item in args.days.split(",")] if args.days else DAYS
    base = datetime.datetime.combine(today, datetime.time(10, 0)).astimezone()
    return [base + datetime.timedelta(days=count) for count in days]


def apply_shim(path, target):
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8")
    if BEGIN in text:
        raise SystemExit("%s 裡已經有假時鐘（上一次沒有還原）。先執行：time_travel.py restore --js-entry %s" % (path, path))
    newline = "\r\n" if "\r\n" in text else "\n"
    # 放在檔案最前面：import 會先做完，其他的（載入各個測試檔）都在假時鐘之後
    block = BEGIN + (JS_SHIM % {"target": target, "mark": MARK}) + END + "\n"
    with open(path, "wb") as handle:
        handle.write((block.replace("\n", newline) + text).encode("utf-8"))


def remove_shim(path):
    """拿掉 apply_shim 加的那一段；檔案回到原本一模一樣。沒有那一段時不動，回傳 False。"""
    with open(path, "rb") as handle:
        text = handle.read().decode("utf-8")
    start = text.find(BEGIN)
    if start < 0:
        return False
    newline = "\r\n" if "\r\n" in text else "\n"
    stop = text.index(END, start) + len(END) + len(newline)
    with open(path, "wb") as handle:
        handle.write((text[:start] + text[stop:]).encode("utf-8"))
    return True


def log_folder(repo):
    found = subprocess.run(["git", "-C", repo, "rev-parse", "--absolute-git-dir"], capture_output=True, text=True)
    base = found.stdout.strip() if found.returncode == 0 else os.path.abspath(repo)
    return os.path.join(base, "harness-time-travel")


def run_once(args, target, log):
    """跑一次。target 是 None 時用真實時間。回傳 (結束代碼, 輸出)。"""
    env = dict(os.environ)
    env.pop("CLOCK_TARGET", None)
    # 真實時間那一次也找得到 clock_shift（沒有 CLOCK_TARGET 時它什麼都不換），兩次的環境只差時間
    env["PYTHONPATH"] = HERE + os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else HERE
    if target is not None:
        env["CLOCK_TARGET"] = target
        env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + " -p clock_shift").strip()
        if args.js_entry:
            apply_shim(args.js_entry, target)
    try:
        with open(log, "wb") as handle:
            # Windows 上 npm 是 .cmd，要經過 shell 才找得到
            done = subprocess.run(subprocess.list2cmdline(args.command) if os.name == "nt" else args.command,
                                  cwd=args.repo, env=env, stdout=handle, stderr=subprocess.STDOUT, shell=os.name == "nt")
    finally:
        if target is not None and args.js_entry:
            remove_shim(args.js_entry)
    with open(log, "rb") as handle:
        return done.returncode, handle.read().decode("utf-8", "replace")


def travel(args, out=print, today=None):
    if not args.command:
        out("要在 -- 後面寫測試的指令。")
        return 2
    if args.js_entry:
        args.js_entry = os.path.abspath(os.path.join(args.repo, args.js_entry))
    folder = log_folder(args.repo)
    os.makedirs(folder, exist_ok=True)
    out("輸出放在：%s" % folder)
    if not args.no_baseline:
        code, _ = run_once(args, None, os.path.join(folder, "real.log"))
        if code != 0:
            out("[未通過] 真實時間：結束代碼 %s。先讓它通過；不然後面分不出是日期還是別的原因。輸出：real.log" % code)
            return 2
        out("[通過] 真實時間")
    first, unnamed, ineffective = {}, [], []
    for moment in targets(args, today or datetime.date.today()):
        target = moment.isoformat(timespec="seconds")
        name = moment.strftime("%Y-%m-%d")
        code, text = run_once(args, target, os.path.join(folder, name + ".log"))
        if MARK not in text:
            ineffective.append(name)
            out("[沒有生效] %s：輸出裡沒有「%s」，假時鐘沒有換到。這一次的結果不能算。輸出：%s.log" % (name, MARK, name))
            continue
        names = failing(text)
        for test in names:
            first.setdefault(test, name)
        if code == 0:
            out("[通過] 假裝 %s" % name)
        else:
            out("[未通過] 假裝 %s：%s。輸出：%s.log" % (
                name, "%d 個測試失敗" % len(names) if names else "結束代碼 %s，認不出是哪些測試" % code, name))
            if not names:
                unnamed.append(name)
    if first:
        out("")
        out("會跟著日期失敗的測試（最早在哪個假日期失敗；真正開始失敗的日子在它和前一個日期之間）：")
        for test, name in first.items():
            out("  %s  %s" % (name, test))
    if ineffective:
        out("")
        out("假時鐘沒有生效的日期：%s。Python 要用 pytest；前端要給 --js-entry，而且那個檔真的會被測試載入。" % "、".join(ineffective))
        return 2
    if first or unnamed:
        return 1
    out("")
    out("這幾個日期都通過。")
    return 0


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description="把測試看到的「現在」移到幾個未來的日期各跑一次，找出和日期綁在一起的測試")
    parser.add_argument("action", nargs="?", choices=["restore"], help="restore：把 --js-entry 還原（中途被中斷時用）")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--dates", help="逗號分開的日期或時間（2027-01-18 或 2027-01-18T10:00:00+08:00）；只寫日期時用當地上午 10 點")
    parser.add_argument("--days", help="逗號分開，今天之後幾天；預設 %s" % ",".join(str(count) for count in DAYS))
    parser.add_argument("--js-entry", help="前端測試的進入點（相對於 --repo）；跑之前加假時鐘，跑完拿掉")
    parser.add_argument("--no-baseline", action="store_true", help="不先用真實時間跑一次（剛跑過、確定通過時）")
    argv = list(sys.argv[1:] if argv is None else argv)
    cut = argv.index("--") if "--" in argv else len(argv)          # -- 後面整段是測試的指令，不讓它被當成選項
    args = parser.parse_args(argv[:cut])
    args.command = argv[cut + 1:]
    if args.action == "restore":
        if not args.js_entry:
            out("restore 要給 --js-entry。")
            return 2
        path = os.path.abspath(os.path.join(args.repo, args.js_entry))
        out("已還原：%s" % path if remove_shim(path) else "%s 裡沒有假時鐘，不用還原。" % path)
        return 0
    return travel(args, out=out)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
