# harness

和 AI 一起開發的流程：**先裁決，再立法，最後建構**。人決定並簽章，AI 照著寫，機器檢查。

狀態：**試行**。

| 我要 | 看哪裡 |
|---|---|
| 了解流程，或導入到自己的專案 | [說明書](handbook.md) |
| 看現在做得到什麼、還缺什麼 | [現在的能力](#現在的能力) |
| 看填好的設定頁長什麼樣子 | [範例](projects/example.md) |
| 為新專案填設定頁 | [空白範本](projects/template.md) |
| 寫規格 | [規格格式](harness-core/SPEC-FORMAT.md)、[範例：圖書館借書](examples/library/README.md) |
| 寫操作手冊、畫示意圖、做說明書網站 | [操作手冊與說明書](harness-core/manual/README.md) |
| 寫前端頁面的規則 | [頁面行為的規則](harness-core/ui-rules/README.md) |
| 裝上律法檢查與簽章 | [harness-core](harness-core/README.md) |
| 替專案訂原則與規則 | [harness 的方向](harness-core/directions.yaml)、[原則的樣板](principle-templates/README.md)、[規則的樣板](rule-templates/README.md) |
| 準備簽章的金鑰，或核准一次修法 | [核准者指引](harness-core/APPROVING.md) |
| 讓 AI 照這個流程做 | [skill](#給-ai-用的-skill) |
| 取裁決編號、推送前檢查等工具 | [工具](#工具) |

## 工具

在自己的電腦執行，不用複製到專案。需要 Python 3.8 以上與 git，不用安裝套件。完整的用法寫在各檔案的開頭。

| 工具 | 什麼時候用 |
|---|---|
| [`ruling_id.py`](tools/ruling_id.py) | 開始一題之前看別人開著的修法、取裁決編號並佔位、每次推送之前 |
| [`preflight.py`](tools/preflight.py) | 推送之前、回報之前：一次跑完本機的檢查，列出 MR 的實際狀態；同一項連續三次沒有進展就要停下來回報。讀專案的設定檔時需要 PyYAML |
| [`join_law.py`](tools/join_law.py) | 接上目標分支，裁決紀錄這類檔案兩邊都有新增而衝突時 |
| [`mutate.py`](tools/mutate.py) | 建構做完，確認改壞程式時測試會變紅 |
| [`replay.py`](tools/replay.py) | 專案要換新版的 `law_check.py` 之前，確認不會誤擋以前的 MR |
| [`escapes.py`](tools/escapes.py) | 記了一筆漏網之後、開修法的 MR 之前，檢查紀錄並列出還沒回應的 |
| [`long_run.py`](tools/long_run.py) | 跑很久的指令（全部的測試、完整的結束前檢查）：記下跑到哪裡，超過預期或看起來卡住時提早通知 |
| [`time_travel.py`](tools/time_travel.py) | 找和日期綁在一起的測試：把測試看到的「現在」移到幾個未來的日期各跑一次，列出哪些測試會到期（假時鐘在 [`clock_shift.py`](tools/clock_shift.py)） |
| [`related_tests.py`](tools/related_tests.py) | 改 harness 自己的時候：依這次改到的檔案，只跑有關的測試檔 |
| [`leak_scan.py`](tools/leak_scan.py) | 推到公開的地方之前，找整段歷史裡的內部資訊 |

### 裁決編號

專案要有 `law/manifest.txt`。

```
python tools/ruling_id.py open    --repo <專案的目錄> --base origin/<目標分支>
python tools/ruling_id.py reserve --repo <專案的目錄> --base origin/<目標分支>
python tools/ruling_id.py check   --repo <專案的目錄> --base origin/<目標分支>
```

- `next` 印出下一個沒有人用的編號。還沒合併的分支、同一份 repo 裡還沒推送的本機分支，都會算進去。
- `check` 在推送之前執行。撞號、目標分支有新的提交、負責人已經簽章，都不通過。
- 副本只抓部分分支時（例如 `git clone --single-branch`），工具會停下來，並列出要執行的指令。
- 別台電腦上還沒推送的分支看不到，所以取號之後早點推送，並在推送前執行 `check`。

## 給 AI 用的 skill

整個 repo 就是一個 skill，主檔是 [`SKILL.md`](SKILL.md)，各階段的做法在 `skill/`。流程的正本是說明書，skill 不重寫。

安裝到 Claude Code，在自己的電腦執行一次：

```
git clone <這個 repo 的網址> ~/.claude/skills/harness
```

- 更新：在那個目錄執行 `git pull`。
- 使用：在專案裡直接說要做什麼，或輸入 `/harness`。
- 專案要先有設定頁，照[空白範本](projects/template.md)填好，放進 `projects/`。

## 現在的能力

harness-core 0.29.1，2027-01-02 整理。對照論文 [arXiv:2610.01372](https://arxiv.org/abs/2610.01372) 的十項義務：九項有做法，「修改的影響有界」只做到一部分。

做得到：

- 修法要有負責人的簽章，CI 用固定的程式判決；別的修法先合併時不會誤報簽章失效。
- 規格的檢查與執行器（Python）、契約工具、從規格產生 API 文件。
- 程式寫法的規則、設計的原則、十三個方向；Angular 與 Python Flask 的規則樣板。
- 操作手冊與說明書、頁面行為的規則、漏網紀錄。
- 結束前的檢查、裁決編號佔位、弄壞實驗、找會跟著日期到期的測試、看著跑很久的指令。

還缺：

- AI 結束時不會自動執行結束前的檢查，靠 skill 的規定。AI 沒有照做時，沒有東西會擋。
- 找會到期的測試沒有排程，要人記得跑。
- 沒有變異測試；弄壞實驗要人挑地方。
- 規格的執行器只有 Python 的，其他語言要自己寫。
- 只有作者自己的兩個專案用過，還沒有由別的負責人導入過。

其他的限制寫在[說明書](handbook.md)第 9 章。

## 修改

開 PR。推之前在自己的電腦跑**和這次改動有關的**測試：

```
pip install pyyaml pytest flask
python tools/related_tests.py --run
```

- 它和 `origin/main` 比，列出每個改到的檔案由哪些測試檔負責，再一個一個跑。對照不到的檔案會跑全部。
- 全部的測試由 CI 跑（每一張 PR 都會跑）。**CI 沒有綠不算完成。**
- 新增程式檔時，在 `tools/related_tests.py` 的對照表加一條，否則它的測試會失敗。
- CI 壞掉、或想在本機跑全部（Windows 上約半小時）：

```
python -m unittest discover -s harness-core/tests
python -m unittest discover -s tools/tests
```
