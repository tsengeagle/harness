# 規則的樣板

可以拿去改的規則，依技術分資料夾。**不會自動生效**：專案複製之後要改成自己的，並走修法。

| 樣板 | 擋什麼 | 方向 |
|---|---|---|
| `python-flask/outside-call-timeout` | `requests`、`Gitlab`、`JIRA`、`subprocess.run` 沒有寫 `timeout` | G-07 |
| `python-flask/route-no-database` | 路由直接用資料庫，或把資料庫當參數傳給服務 | G-06 |
| `python-flask/service-no-http-input` | 服務用 flask 的 `request`、`jsonify` | G-06 |
| `python-flask/no-upward-import` | 服務、工具 import 路由；路由互相 import | G-06 |
| `python-flask/no-verify-false` | `verify=False` | G-09 |
| `python-flask/no-print` | `print()` | G-10 |
| `python-flask/no-swallowed-errors` | `except`、`except Exception` 之後只有 `pass` | G-10 |
| `angular/component-no-httpclient` | 元件用 `HttpClient` | G-06 |
| `angular/click-on-button` | `(click)` 寫在按鈕、連結、輸入欄位以外的元素上（只看 `*.html`） | G-12 |

## 怎麼用

1. 把樣板的整個資料夾複製到專案的 `law/rules/R-<下一個編號>/`。
2. 改 `rule.yaml`：`id`（和目錄相同）、`sources`（這次修法的裁決，來自原則時加上原則的編號）、`files`（專案的目錄）。直接複製不改，`rule_check.py` 會說編號與出處不對。
3. `samples/bad/`、`samples/good/` 底下的路徑要符合新的 `files`。樣本的內容換成專案自己的寫法更好。
4. 執行 `python harness-core/rule_check.py --repo .`。既有的違規登記到 `law/rules/known-violations.txt`。
5. 走修法：裁決、修法紀錄、簽章。

## 來源

除了 `angular/click-on-button`，都是作者的第二個專案用過的。`angular/click-on-button` 是照它的前端遇到的問題寫的，還沒有專案用過；angular-eslint 的 `click-events-have-key-events` 與 `interactive-supports-focus` 可以另外打開，但是 `<div>` 加了鍵盤事件與 `tabindex` 就會通過，所以沒有拿它們當樣板。其他語言還沒有樣板；先照方向（`harness-core/directions.yaml`）自己寫，寫好可以回到這裡。

每個樣板由 `tools/tests/test_rule_templates.py` 用它自己的樣本測過：不合格的樣本要被指出來，合格的不可以。
