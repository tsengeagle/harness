"""假時鐘：把這個 Python 行程看到的「現在」移到別的時間，用來找出和日期綁在一起的測試
。平常不用直接碰它，用 tools/time_travel.py。

  CLOCK_TARGET=2030-03-15T10:00:00+08:00 python -m pytest -p clock_shift …

CLOCK_TARGET 是開始執行時的假時間，之後照常往前走。沒有設定時什麼都不換。
換掉的：datetime.datetime 的 now／utcnow／today、datetime.date.today、time 的 time／time_ns／gmtime／localtime。
建出來的物件還是真的 datetime／date，isinstance 照樣成立。

限制：
- 編譯過的套件（oracledb、pandas…）匯入時只認真的類別，所以先把它們匯入再換。預設會試下面 PREIMPORT 那幾個；
  專案還有別的，用 CLOCK_PREIMPORT=套件,套件 加。
- 自己繼承 datetime 做凍結時鐘的模組（harness-core 的 spec_runner.py）拿真的類別，不受影響。
- 不是 Python 看到的時間換不到：資料庫伺服器、別的行程、檔案的時間。
只用 Python 標準函式庫（當成 pytest 外掛時才需要 pytest）。
"""
import datetime as _dt
import importlib
import os
import sys
import time as _time

PREIMPORT = ("oracledb", "numpy", "pandas", "bson", "pymongo", "mongomock", "openpyxl", "lxml.etree")
KEEP_REAL = ("spec_runner.py",)          # 這些檔名的模組自己做凍結時鐘，要繼承真的類別
MARK = "CLOCK-SHIFT"

_real_dt, _real_date = _dt.datetime, _dt.date
_real = {name: getattr(_time, name) for name in ("time", "time_ns", "gmtime", "localtime")}
_target = os.environ.get("CLOCK_TARGET")
OFFSET = (_real_dt.fromisoformat(_target).timestamp() - _real["time"]()) if _target else 0.0
_delta = _dt.timedelta(seconds=OFFSET)


class _DatetimeType(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _real_dt)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, _real_dt)


class datetime(_real_dt, metaclass=_DatetimeType):
    def __new__(cls, *args, **kwargs):
        return _real_dt(*args, **kwargs)

    @classmethod
    def now(cls, tz=None):
        return _real_dt.now(tz) + _delta

    @classmethod
    def utcnow(cls):
        return _real_dt.utcnow() + _delta

    @classmethod
    def today(cls):
        return _real_dt.now() + _delta          # 不用真的 today()：它會去呼叫已經換掉的 time.time，位移會算兩次


class _DateType(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _real_date)

    def __subclasscheck__(cls, sub):
        return issubclass(sub, _real_date)


class date(_real_date, metaclass=_DateType):
    def __new__(cls, *args, **kwargs):
        return _real_date(*args, **kwargs)

    @classmethod
    def today(cls):
        return (_real_dt.now() + _delta).date()


def rebind():
    """換掉之前就匯入的模組手上還拿著真的類別；自己做凍結時鐘的模組換回真的。"""
    for name, module in list(sys.modules.items()):
        if module is None or module is _dt or name in (__name__, "_strptime"):
            continue
        try:
            space = vars(module)
        except TypeError:
            continue
        keep = str(getattr(module, "__file__", "") or "").replace("\\", "/").rsplit("/", 1)[-1] in KEEP_REAL
        for key, value in list(space.items()):
            try:
                if keep:
                    if value is datetime:
                        space[key] = _real_dt
                    elif value is date:
                        space[key] = _real_date
                elif value is _real_dt:
                    space[key] = datetime
                elif value is _real_date:
                    space[key] = date
            except Exception:                # 有的模組的名稱不能改
                pass


def install():
    names = PREIMPORT + tuple(name.strip() for name in os.environ.get("CLOCK_PREIMPORT", "").split(",") if name.strip())
    for name in names:
        try:
            importlib.import_module(name)
        except Exception:                    # 沒有安裝，或它自己匯入失敗：都不是這裡要管的
            pass
    _dt.datetime, _dt.date = datetime, date
    _time.time = lambda: _real["time"]() + OFFSET
    _time.time_ns = lambda: _real["time_ns"]() + int(OFFSET * 1e9)
    _time.gmtime = lambda secs=None: _real["gmtime"](_time.time() if secs is None else secs)
    _time.localtime = lambda secs=None: _real["localtime"](_time.time() if secs is None else secs)
    rebind()
    # time_travel.py 靠這一行確認假時鐘真的有生效
    sys.stderr.write("%s 假裝現在是 %s\n" % (MARK, (_real_dt.now() + _delta).isoformat(timespec="seconds")))
    sys.stderr.flush()


if OFFSET:
    install()
    try:
        import pytest
    except ImportError:
        pytest = None
    if pytest is not None:
        def pytest_collection_finish(session):
            rebind()

        @pytest.fixture(autouse=True)
        def _clock_shift_rebind():
            rebind()                         # 測試執行中才匯入的模組
            yield
