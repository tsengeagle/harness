"""pytest 的外掛：已知失敗的登記，以及 CI 不跑的測試。用法見 harness-core/README.md「pytest 的閘門」。

  PYTHONPATH=harness-core python -m pytest -p pytest_gate

已知失敗（ci/known-failures.txt）：修法時先寫好、還沒有建構所以現在會失敗的測試。一行一個：

  tests/test_loan_guards.py::test_cannot_borrow_twice  D-012

- 登記的測試照樣執行，失敗算預期。通過了就是錯誤：建構完成要把那一行刪掉。
- 只有「還沒有建構」的失敗算預期：比對不符、模組或名稱還不存在。測試自己寫錯（例如 NameError）照樣是紅燈。
- 登記了不存在的測試、或 CI 不跑的測試，是錯誤。
- 只執行一部分檔案、或指定單一測試時，不判斷沒有收集到的。

CI 不跑的測試，數量會印在結果裡，清單寫進 ci-excluded.txt，不會悄悄消失：

- ci/unit-excluded.txt 列的檔案（一行一個，# 之後是註解）。沒有這個檔案就是沒有排除。
- 用到共用 fixture 的測試：名稱列在設定的 harness_excluded_fixtures，而且是 conftest.py 定義的。
  測試檔自己定義同名的 fixture 不受影響。

設定寫在 pytest.ini 的 [pytest]（都可以不寫）：

  harness_known_failures = ci/known-failures.txt
  harness_excluded_files = ci/unit-excluded.txt
  harness_excluded_fixtures = client
  harness_excluded_report = ci-excluded.txt

這三個檔案與 pytest.ini 都要列進清冊：已知失敗是 baseline（建構只能刪），其他是 gate。
已知失敗也讀旁邊的目錄 <登記檔>.d/D-<編號>.txt：一筆裁決一個檔案，寫法相同（0.26.0）。
"""
import os
import re

import pytest

# 「還沒有建構」只會是這幾種
NOT_BUILT = (AssertionError, ImportError, AttributeError, pytest.fail.Exception)
LINE = re.compile(r"(\S+\.py::.+?)\s+(D-\d+)")


def pytest_addoption(parser):
    parser.addini("harness_known_failures", "已知失敗的登記", default="ci/known-failures.txt")
    parser.addini("harness_excluded_files", "CI 不跑的檔案", default="ci/unit-excluded.txt")
    parser.addini("harness_excluded_fixtures", "用到這些共用 fixture 的測試，CI 不跑", type="args", default=[])
    parser.addini("harness_excluded_report", "被排除的測試寫到哪裡", default="ci-excluded.txt")


def _path(config, name):
    return os.path.join(str(config.rootpath), config.getini(name))


def _lines(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                yield line


def _excluded_files(config):
    path = _path(config, "harness_excluded_files")
    return set(_lines(path)) if os.path.exists(path) else set()


def _known_failures(config):
    name, path = config.getini("harness_known_failures"), _path(config, "harness_known_failures")
    if not os.path.exists(path):
        raise pytest.UsageError("沒有 %s。沒有已知失敗時，放一個只有註解的檔案" % name)
    found = {}
    folder = os.path.splitext(path)[0] + ".d"       # 一筆裁決一個檔案：<登記檔>.d/D-<編號>.txt（0.26.0）
    parts = [os.path.join(folder, part) for part in sorted(os.listdir(folder))
             if re.match(r"^D-\d+\.txt$", part)] if os.path.isdir(folder) else []
    for part in [path] + parts:
        with open(part, encoding="utf-8") as f:     # 測試的名稱裡可以有 #，不能當成註解切掉
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                match = LINE.fullmatch(line)
                if not match:
                    raise pytest.UsageError("%s 要寫成「<檔案>.py::<測試>  D-<編號>」：%s" % (name, line))
                found[match[1]] = match[2]
    return found


def _uses_shared_fixture(item, names):
    info = getattr(item, "_fixtureinfo", None)
    for name in names if info else ():
        defs = info.name2fixturedefs.get(name)
        if defs and not defs[-1].baseid.endswith(".py"):    # 測試檔自己定義的，baseid 是那個檔案
            return True
    return False


_ignored = set()


def pytest_ignore_collect(collection_path, config):
    rel = os.path.relpath(str(collection_path), str(config.rootpath)).replace(os.sep, "/")
    if rel in _excluded_files(config):
        _ignored.add(rel)
        return True
    return None


@pytest.hookimpl(tryfirst=True)  # 在 -k、-m 挑選之前，才看得到全部的測試
def pytest_collection_modifyitems(config, items):
    files = _excluded_files(config)
    missing = sorted(f for f in files if not os.path.exists(os.path.join(str(config.rootpath), f)))
    if missing:
        raise pytest.UsageError("%s 列了不存在的檔案：%s" % (config.getini("harness_excluded_files"), missing))
    shared = config.getini("harness_excluded_fixtures")
    keep, drop = [], []
    for item in items:
        (drop if _uses_shared_fixture(item, shared) else keep).append(item)

    known = _known_failures(config)
    kept = {item.nodeid: item for item in keep}
    collected = {item.nodeid.split("::")[0] for item in items}
    single = any("::" in str(arg) for arg in config.args)
    wrong = []
    for nodeid, decision in known.items():
        rel = nodeid.split("::")[0]
        if nodeid in kept:
            kept[nodeid].add_marker(pytest.mark.xfail(reason=decision, strict=True, raises=NOT_BUILT))
        elif not os.path.exists(os.path.join(str(config.rootpath), rel)) or rel in files or (rel in collected and not single):
            wrong.append(nodeid)
    if wrong:
        raise pytest.UsageError("%s 列了不存在、或 CI 不跑的測試：%s" % (config.getini("harness_known_failures"), wrong))

    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep
    config._harness_excluded = len(drop)
    if files or shared:
        with open(_path(config, "harness_excluded_report"), "w", encoding="utf-8") as f:
            f.write("# 整個檔案不跑（%s）\n" % config.getini("harness_excluded_files"))
            f.write("".join(name + "\n" for name in sorted(_ignored)))
            f.write("# 用到共用的 fixture：%s\n" % "、".join(shared))
            f.write("".join(item.nodeid + "\n" for item in drop))


def pytest_terminal_summary(terminalreporter, config):
    count = getattr(config, "_harness_excluded", 0)
    if _ignored or count:
        terminalreporter.write_line("CI 範圍：略過 %d 個檔案、%d 個用到共用 fixture 的測試，清單見 %s"
                                    % (len(_ignored), count, config.getini("harness_excluded_report")))
