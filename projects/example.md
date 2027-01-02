# 設定頁範例

流程看 [harness 說明書](../handbook.md)，這一頁只寫專案自己的部分。內容改寫自實際的專案，名稱已經換掉。

更新日期：2027-01-02

## 1. repo 與分支

| repo | 有沒有律法 | 目標分支 | 裁決編號 |
|---|---|---|---|
| 後端 `backend` | 有 | `dev` | 自己的 D-001 起 |
| 前端 `frontend` | 有 | `master` | 自己的 D-001 起，和後端無關 |
| 文件 `docs` | 沒有。放需求書與流程文件 | `master` | — |
| `law-ci` | CI 的主檔，MR 改不到 | `main` | — |

提到裁決時要寫是前端或後端的，兩邊的同一個編號是不同的決定。

## 2. 角色

| 角色 | 誰 |
|---|---|
| 負責人與核准者 | 專案負責人，一位 |
| AI 使用的帳號與權限 | 專用的帳號。前後端可以推分支，不能合併；`law-ci` 只能讀 |

## 3. 律法範圍

| 類別 | 後端 | 前端 |
|---|---|---|
| 清冊 | `law/manifest.txt` | `law/manifest.txt` |
| 裁決紀錄 | `law/decision-log.md` | `law/decision-log.md` |
| 規格 | `specs/` | `specs-ui/`、`manual/` |
| 執行器與守護測試 | `tests/acceptance/`、`tests/test_*_guards.py` | `*.ui-rules.spec.ts`、`e2e/*-manual.spec.ts` |
| 結束前的檢查 | `law/preflight.yaml` | `law/preflight.yaml` |
| 設計的原則、harness 的方向 | `law/principles/` | `law/principles/` |
| 程式寫法的規則 | `law/rules/` | `law/rules/` |
| 已知失敗的登記 | `tests/acceptance/known-failures.txt`、`ci/known-failures.txt` | `specs-ui/known-failures.txt`、`manual/known-failures.txt` |

漏網紀錄在 `docs` 的 `harness-escapes.yaml`，不是律法。回應的裁決寫在前後端各自的裁決紀錄。

## 4. 指令

在各 repo 的根目錄執行。

| 要做的事 | 指令或文件 |
|---|---|
| 結束前的檢查（推送之前、回報之前） | `python <harness>/tools/preflight.py --repo . [--fast]`。要跑哪些寫在各 repo 的 `law/preflight.yaml` |
| 取裁決編號、推送前檢查 | `python <harness>/tools/ruling_id.py next` 或 `check`，加上 `--repo . --base origin/<目標分支>` |
| 檢查後端規格 | `python -I harness-core/spec_lint.py --repo . --specs specs --manifest law/manifest.txt` |
| 執行後端範例 | `python -m pytest tests/acceptance` |
| 檢查畫面規則有沒有同步 | `node tools/ui-rules/generate.js --check` |
| 檢查手冊與說明書 | `node tools/manual/manual-cli.js check` |
| 執行前端測試 | `npm test -- --watch=false` |
| 找會跟著日期到期的測試（後端） | `python <harness>/tools/time_travel.py --repo . -- python -m pytest` |
| 律法檢查 | `python harness-core/law_check.py --base origin/<目標分支> --head HEAD` |
| 簽章 | 看 `harness-core/APPROVING.md` |

格式說明在後端的 `specs/README.md`，前端的 `specs-ui/README.md` 與 `manual/README.md`。

## 5. 部署

負責人按，後端先、前端後。安全掃描要先通過。前端部署後，CI 會確認線上的版本與說明書。

## 6. 這個專案另外的規定

- **每個面向只呈現自己查到的資訊**，不拿別的來源補空格。需要比對時並排顯示。
- 每個功能都要有操作手冊與說明書，和系統一起部署。說明書固定十章。
- 連到其他系統的主機或資料庫、修改正式環境的設定，都要先問負責人。
- 說明書不可以寫主機位址、人名、帳號與密碼。

## 7. 和通用流程不同的地方

| 通用流程 | 這個專案 | 原因 |
|---|---|---|
| 示意圖與操作步驟 | 另外加上操作手冊與說明書的草稿，手冊跟規格一起簽 | 說明書常常忘記更新 |
| 一份律法 | 前後端各一份，新功能各送一張修法 | 兩個 repo 各自有 CI |

## 8. 還沒有的

- 前後端欄位的自動比對。
- 前端沒有用契約工具。
- `docs` 沒有 CI，那裡的文件要手動檢查。
