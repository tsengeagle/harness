# 原則的樣板：後端工作的種類

方向 G-13「先決定後端的工作是哪一種，再照那一種設計」的起點。**不會自動生效，也不能直接當原則用**：專案複製之後要改成自己的。

**從業界歸納的。** 用過的專案有一個：作者的第二個專案的後端（2027-01-01）。它改了哪些地方寫在最後一節「專案用過之後」，複製之前先看那一節；上面的表保留業界的說法，沒有照一個專案改掉。

出處是 2027-01-01 用工具打開看的，工具回來的是網頁的摘要。寫「沒有查證」的是打不開或沒有看到那一句。

## 怎麼用

1. 照方向 G-13 問的問題，先盤點專案自己的後端工作。
2. 把下面的表複製到專案的原則（`law/principles/P-xx/`），刪掉專案沒有的種類，加上專案才有的，名稱可以改。
3. 每一種填上專案自己的例子：不合格的與合格的各一個。沒有自己的出處與例子，原則的檢查不會通過。
4. 每一種都不像的：寫明不像在哪裡，列成題目給負責人決定，不要勉強套一種。
5. 走修法：裁決、修法紀錄、簽章。

一個功能同時是兩種時（例如排程去呼叫外部系統），兩種的「要做到」都適用。

## 種類

「對應的畫面」見 [page-types.md](page-types.md)。

「要做到」「不要做」是 harness 的建議。「出處」那一欄寫的是那個來源支持哪一句。

| 種類 | 對應的畫面 | 要做到 | 不要做 | 出處 |
|---|---|---|---|---|
| 清單查詢 | 資源清單、左右兩欄、查詢與報表 | 一開始就分頁；一次的筆數有上限；篩選與排序在後端做；排序穩定 | 整張表回給前端再篩選 | [Google AIP-158](https://google.aip.dev/158)：回傳集合的一開始就要分頁，超過上限的筆數由後端降下來。[Azure REST API Guidelines](https://github.com/microsoft/api-guidelines/blob/vNext/azure/Guidelines.md)：分頁、`filter`、`orderby` |
| 修改資料 | 表單 | 在入口驗證；一個請求一個交易；重送不會做兩次；兩個人同時改，後送的被擋下並被告知 | 驗證只做在前端；後送的蓋掉先送的 | Fowler 的 [Unit of Work](https://martinfowler.com/eaaCatalog/unitOfWork.html)、[Optimistic Offline Lock](https://martinfowler.com/eaaCatalog/optimisticOfflineLock.html)；[Stripe 的 idempotent requests](https://docs.stripe.com/api/idempotent_requests) |
| 狀態流程 | 流程單 | 允許的轉換寫在一個地方，由後端檢查；回應裡寫現在可以做哪些動作；每一步留下誰、什麼時候 | 前端自己判斷哪個按鈕可以按；直接改狀態欄位 | Fowler 的 [Richardson Maturity Model](https://martinfowler.com/articles/richardsonMaturityModel.html) 第 3 級：回應告訴呼叫的人接下來可以做什麼。「轉換寫在一個地方」是 harness 的建議，那一頁沒有寫 |
| 比對與同步 | 預期與實際比對 | 差異只在後端算一次（G-04）；先回報差異，再套用；同步重做一次結果相同 | 前端與後端各算一次差異；同步做到一半失敗時留下一半 | [Kubernetes 的 controller](https://kubernetes.io/docs/concepts/architecture/controller/)：一直把現在的狀態推向要的狀態 |
| 彙總與總覽 | 監控總覽、版本矩陣 | 回應裡寫資料是什麼時間的；什麼算異常由後端判斷；讀取用的整理和修改用的分開 | 每次打開都即時呼叫所有外部系統；前端自己判斷異常 | Fowler 的 [CQRS](https://martinfowler.com/bliki/CQRS.html)：讀取與修改用不同的模型。他也寫了大部分的系統不需要，只用在需要的那一塊 |
| 呼叫外部系統 | 沒有 | 等候上限（G-07）；重試有間隔、有次數；對方一直失敗時先停一陣子；對方的格式只在一層轉換；呼叫時不佔著資料庫的交易 | 不會成功的錯誤也重試；對方的欄位名稱散在各個服務裡 | Azure 的 [Retry](https://learn.microsoft.com/en-us/azure/architecture/patterns/retry)、[Circuit Breaker](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker)、[Anti-Corruption Layer](https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer)；Nygard 的 [Release It! 第二版](https://pragprog.com/titles/mnee2/release-it-second-edition/)的 Timeouts、Circuit Breaker、Bulkheads |
| 排程與批次 | 沒有 | 不會同時做兩次（G-08）；中斷之後可以接著做，或重做一次結果相同；每次執行留下開始、結束、結果 | 失敗了沒有人知道；重跑會重複寫入 | Azure 的 [Scheduler Agent Supervisor](https://learn.microsoft.com/en-us/azure/architecture/patterns/scheduler-agent-supervisor) |
| 做很久的工作 | 沒有（畫面上是等待中） | 先回 202 與查詢進度的位置；進度查得到；做完與失敗都查得到 | 讓請求一直等到逾時 | Azure 的 [Asynchronous Request-Reply](https://learn.microsoft.com/en-us/azure/architecture/patterns/asynchronous-request-reply)；[Google AIP-151](https://google.aip.dev/151)：回傳一個 Operation，狀態另外查 |

## 沒有查證的出處

- Azure 的 Retry、Circuit Breaker、Anti-Corruption Layer、Scheduler Agent Supervisor：只看了目錄頁上的一句說明，沒有打開各自的頁面。
- Google AIP-151：看到回傳 Operation；沒有看到「一定要輪詢」。

## 專案用過之後

作者的第二個專案的後端 2027-01-01 盤點了 260 個端點、17 個排程，照這份樣板立了自己的原則。八種它都有，每一種都找得到自己的合格與不合格的例子。它是 Python＋Flask＋MongoDB 的內部維運系統，別的技術不一定相同。

### 它改掉的

| 樣板寫的 | 它改成 | 為什麼 | 你的專案要先問 |
|---|---|---|---|
| 清單一開始就分頁 | 筆數會隨資料增加的才要分頁並有上限；固定很少的寫明為什麼不用 | 六十個清單裡很多是固定幾十筆。照樣板一半不合格，原則立了沒有人會當真 | 哪些清單會一直增加？ |
| 篩選與排序在後端做 | 加一句：全部讀出來在程式裡篩選再切頁，不算 | 回傳有上限，讀取沒有，資料變多一樣會慢 | |
| 一個請求一個交易 | 只寫一份文件最好；要寫兩份以上時，規格寫明寫到一半中斷會留下什麼、怎麼補 | 它的資料庫沒有用跨文件的交易，要求交易等於全部不合格 | 資料庫支不支援交易？現在有沒有在用？ |
| 重試有間隔、有次數 | 寫明重不重試：人在等的不重試；排程等下一次；不會成功的錯誤不重試；送出類的不自動重試 | 它幾乎都不重試，而且是刻意的。自動重試送出類的呼叫會重複送 | 哪些呼叫重送會有副作用？ |
| 對方一直失敗時先停一陣子 | 沒有列進原則，記成缺口 | 只有一個地方做到 | |
| 允許的轉換寫在一個地方 | 一個函式或一張表才算；同一個檔案裡分散在各個動作不算 | 不講清楚，這一項等於沒有要求 | |
| 做很久的工作（沒有門檻） | 預期超過 30 秒，或時間會隨資料筆數增加 | 沒有門檻每一次都要爭論 | 伺服器的逾時是多久？ |
| 會刪除或覆蓋的同步 | 預設只試算 | 它有一支清理預設直接刪 | |
| 排程失敗有人知道 | 加一句：失敗要讓排程的紀錄看得到，不可以自己接住例外而不回報 | 它有排程自己吞掉例外，紀錄永遠是成功 | |

### 它多加的兩種

八種都不像的端點有 74 個，大多是用編號讀一筆，不用立種類。下面兩類它加成自己的種類：

| 種類 | 是什麼 | 要做到 | 不要做 |
|---|---|---|---|
| 接收別的系統送來的資料 | CI、收集程式、別的工具送進來的 | 驗證是誰送的；重送不會多一筆；很快回應；一筆不合格時整批怎麼辦要寫明；後送的取代先送的可以，要寫明 | 原樣寫進資料庫；把收到的內容印出來 |
| 檔案下載與匯出 | 回傳檔案 | 筆數或大小有上限，超過就拒絕、不給半份；排序穩定；匯出資料的記下誰匯出 | 不限筆數 |

這兩種的「要做到」是從它自己做得好的端點歸納的，沒有業界的出處。

### 它的作法

- **原則只管新的與被修改的功能。** 既有的不合格另外列成一份清單（110 列），每一列先給建議：例外、靠攏、先確認、已有裁決。負責人決定先做新功能，有時間再回頭逐項處理。
- 盤點是逐一看每個端點屬於哪一種、那一種的每一項做到了沒有。先盤點才訂得出上面那些修改；沒有盤點就照抄樣板，會訂出做不到的原則。
- 它沒有為這些「要做到」立機器檢查的規則。
