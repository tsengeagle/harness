# 原則的樣板：頁面的種類

方向 G-11「先決定畫面是哪一種，再照那一種設計」的起點。**不會自動生效，也不能直接當原則用**：專案複製之後要改成自己的。

前八種是從作者的第二個專案歸納的（內部的維運系統，沒有對外的網站與行動版），第九種「表單」是從業界的資料加的。

出處是 2027-01-01 用工具打開看的，工具回來的是網頁的摘要。寫「沒有查證」的是打不開或沒有看到那一句。

## 怎麼用

1. 照方向 G-11 問的問題，先盤點專案自己的畫面。
2. 把下面的表複製到專案的原則（`law/principles/P-xx/`），刪掉專案沒有的種類，加上專案才有的，名稱可以改。
3. 每一種填上專案自己的例子：不合格的與合格的各一個。沒有自己的出處與例子，原則的檢查不會通過。
4. 每一種都不像的：寫明不像在哪裡，列成題目給負責人決定，不要勉強套一種。
5. 走修法：裁決、修法紀錄、簽章。

## 種類

「要做到」「不要做」是 harness 的建議，不是右邊那些網頁的原文。「業界的例子」是這一種畫面看得到的地方。

| 種類 | 使用者來做什麼 | 要做到 | 不要做 | 業界的例子 | 後端要配合（種類見 [backend-types.md](backend-types.md)） |
|---|---|---|---|---|---|
| 資源清單 | 從很多筆裡找到一筆 | 搜尋、篩選、欄位標題一直看得到；一筆一列；按名稱打開 | 一直往下加長、每一筆一個大卡片 | [Cloudscape 的 table view](https://cloudscape.design/patterns/resource-management/view/table-view/)、[GitLab 弱點報告](https://docs.gitlab.com/user/application_security/vulnerability_report) | 清單查詢 |
| 左右兩欄 | 連續看好幾筆的內容 | 一邊選、一邊看，各自捲；換一筆時清單不動 | 內容多到要分頁時還擠在一邊 | [PatternFly 的 primary-detail](https://www.patternfly.org/patterns/primary-detail/design-guidelines) | 清單查詢 |
| 單一資源頁 | 了解一個東西 | 名稱與摘要固定；內容多時分頁，一個分頁做一件事；最常用的放第一個 | 把要互相對照的內容拆到不同分頁；內容不多還分頁 | [Cloudscape 的 details page with tabs](https://cloudscape.design/patterns/resource-management/details/details-page-with-tabs/)、[Backstage 的 entity page](https://backstage.io/docs/features/software-catalog/catalog-customization) | 沒有專屬的種類 |
| 預期與實際比對 | 知道哪裡不同，讓兩邊相同 | 先寫相同、不同或比不出來；看得到差異；同步的按鈕與結果在同一個位置 | 只寫「不同」，沒有寫差在哪裡、按哪裡 | Argo CD：[Core Concepts](https://argo-cd.readthedocs.io/en/stable/core_concepts/)、[Automated Sync Policy](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) | 比對與同步 |
| 版本矩陣 | 比較各環境是哪一版 | 環境與版本一眼對得起來；不同的標出來 | 要打開很多頁才比得出來 | [Octopus Deploy 的 project dashboard](https://octopus.com/docs/projects/project-dashboard) | 彙總與總覽 |
| 流程單 | 把一件事往下推 | 最上面寫狀態、輪到誰、下一步；再來是內容；經過放最後 | 下一步的按鈕要找、狀態與按鈕隔很遠 | [Jira Service Management 的變更管理](https://www.atlassian.com/software/jira/service-management/product-guide/getting-started/change-management)（沒有查證） | 狀態流程 |
| 監控總覽 | 知道有沒有異常 | 異常的排前面，寫原因；正常的收起來或排後面 | 正常與異常混在一起 | [Airflow 的 UI](https://airflow.apache.org/docs/apache-airflow/stable/ui.html)、[ServiceNow 的 CMDB Health](https://www.servicenow.com/docs/r/servicenow-platform/configuration-management-database-cmdb/c_MonitorCMDBHealth.html) | 彙總與總覽 |
| 查詢與報表 | 給條件，看結果或留存 | 條件與結果分開；報表照文件的順序，可以整頁捲 | 改了條件，舊的結果看起來還像是新的 | [Redash 的 query parameters](https://redash.io/help/user-guide/querying/query-parameters)、[Metabase 的 SQL parameters](https://www.metabase.com/docs/latest/questions/native-editor/sql-parameters) | 清單查詢、彙總與總覽 |
| 表單 | 輸入或修改資料 | 錯誤寫在那一個欄位旁邊，寫哪裡錯、怎麼改；送出失敗時已經填的還在；不能復原的先確認 | 還沒填完就顯示錯誤；只在最上面列錯誤 | GOV.UK 的 [error message](https://design-system.service.gov.uk/components/error-message/) 與 [validation](https://design-system.service.gov.uk/patterns/validation/)、[NN/g 的表單錯誤準則](https://www.nngroup.com/articles/errors-forms-design-guidelines/) | 修改資料 |

開單的表單算「表單」，開出來之後的單子算「流程單」。issue 原本把開單的表單算在流程單裡，這裡因為多了第九種而改了。

## 每一種再回答兩件事

專案自己填：

| 種類 | 操作區固定（G-02）適用嗎 | 先列要處理的（G-12）適用嗎 | 自己系統裡的例子 |
|---|---|---|---|
| 資源清單 | 建議適用 | 有要處理的那一欄才適用 | （專案填） |
| 左右兩欄 | 建議適用（選的那一邊） | 有要處理的才適用 | （專案填） |
| 單一資源頁 | 建議不適用；分頁裡放清單時照資源清單 | 那一塊要人處理才適用 | （專案填） |
| 預期與實際比對 | 建議不適用 | 建議適用 | （專案填） |
| 版本矩陣 | 列數會隨資料增加的表格適用 | 要人處理的那一塊才適用 | （專案填） |
| 流程單 | 建議不適用，可以整頁捲 | 建議適用 | （專案填） |
| 監控總覽 | 列數會隨資料增加的表格適用 | 建議適用 | （專案填） |
| 查詢與報表 | 建議不適用 | 建議不適用 | （專案填） |
| 表單 | 欄位多到要捲時，送出的按鈕一直看得到 | 建議不適用 | （專案填） |

## 沒有查證的出處

- Jira Service Management 的變更管理：網頁打得開，沒有拿到內文。
- Metabase：看到參數會變成可以填的欄位，沒有看到「條件在上、結果在下」的文字。
- Cloudscape 的 table view：有篩選，固定標題是「建議」；「一筆一列」「按名稱打開」那一頁沒有寫，是 harness 的建議。
