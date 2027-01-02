# 頁面行為的規則

前端頁面的規則與範例：在什麼狀態、哪個角色下，看得到什麼、能不能按、送出什麼。範例由專案的前端測試執行。後端的規格看 [SPEC-FORMAT.md](../SPEC-FORMAT.md)。

## 格式

每一頁一個目錄 `specs-ui/<頁>/rules.yaml`：

```yaml
spec_version: 1
kind: ui-rules
page: UI-009                 # 頁面編號。不是單一頁面時寫專案自己的代稱
component: case-list         # 執行範例的元件
sources: [{ decision: D-012 }]
rules:
  - { id: CL-UI-01, text: 沒有資料時寫「沒有案件」, source: [{ decision: D-012 }] }
examples:
  columns: [role, count, message]
  rows:
    - [READER, 0, 沒有案件]
    - [READER, 3, null]      # null 表示沒有
```

- 三個欄位 `id`、`text`、`source` 都要寫。欄位的意思寫在檔案的註解。
- 規則只寫畫面上看得到的行為。資料怎麼算、准不准由後端的規格決定，這裡引用它的編號。
- 範例的列沒有規則編號，所以**不檢查每條規則有沒有範例**，要靠人看。

## 出處

`sources` 與 `source` 是清單，每一項寫一種，而且要存在：

| 寫法 | 核對什麼 |
|---|---|
| `{ decision: D-012 }` | 裁決紀錄裡有這個編號。位置讀清冊的 `@decision-log` |
| `{ rule: CL-UI-01 }` | 前端或後端規格裡有這條規則。後端規格不在同一個 repo 時，只核對前端的，並印出有幾個沒有核對 |
| `{ doc: docs/ui.md, section: §4 }` | 文件存在。`section` 可以不寫，不核對 |

## 執行

```
node harness-core/ui-rules/generate.js --out <產生的檔案>            # 改了規則之後
node harness-core/ui-rules/generate.js --out <產生的檔案> --check    # CI
```

| 參數 | 預設 |
|---|---|
| `--specs-ui` | `specs-ui` |
| `--specs`（後端規格） | `specs` |
| `--manifest` | `law/manifest.txt` |
| `--repo` | 目前的目錄 |

- 需要 Node 14.14 以上與 `js-yaml`（3.x 或 4.x）。工具自己的測試需要 Node 18。
- 產生的檔案匯出 `UI_RULES`。測試讀 `UI_RULES['<頁>'].rows`，逐列畫出元件後比對，不手寫期望值。
- 專案要把 `specs-ui/`、產生的檔案、執行範例的測試都列進清冊。
