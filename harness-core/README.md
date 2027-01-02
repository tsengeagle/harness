# harness-core

修法機制的核心：判斷一次修改有沒有動到律法、有沒有照程序留下修法紀錄。不分程式語言，也不含任何專案專屬的設定。

版本見 `VERSION`。它做兩件事：分類與結構檢查（一定會做），以及核准簽章的驗證（清冊有要求時才做）。

## 這個目錄守的規則

這裡是正本，各專案複製過去使用。

1. 裡面的程式不得引用目錄外的任何路徑。專案專屬的設定一律從專案的律法清冊讀。
2. 測試只測自己，在暫存的 git repo 裡進行，不依賴所在專案的內容。

文件與註解裡的 `D-<編號>`，是第一個專案的裁決編號，只用來追溯來源，和你的專案的編號無關。「所在專案」指安裝它的專案。

## 內容

| 檔案 | 用途 |
|---|---|
| `law_check.py` | 判決程式。只用 Python 標準函式庫與 git |
| `law_sign.py` | 核准的入口。給它 PR／MR 的編號，它做完同步、顯示全部差異（一次一頁，看完才能簽）、簽章、推上核准檔。只用 Python 標準函式庫與 git |
| `law_approve.py` | 核准工具。核准者在自己的電腦上執行，對修法的內容雜湊簽章。`law_sign.py` 簽章時用的是它 |
| `APPROVING.md` | 核准者指引：準備金鑰（實體金鑰與替代的做法）、登記公鑰、每次怎麼核准 |
| `spec_lint.py` | 規格格式的檢查程式。需要 PyYAML |
| `rule_check.py` | 程式寫法的規則：先用樣本測檢查本身，再掃專案。需要 PyYAML |
| `principle_check.py` | 設計的原則：原則的格式、出處與例子、文件裡的原則對照表，以及 harness 的每個方向專案有沒有回答。需要 PyYAML |
| `directions.yaml` | harness 的方向：原則與規則的大方向，專案逐一回答採用或不採用 |
| `contract/` | 契約工具（Node）：由 `http.yaml` 產生前端的 TypeScript 型別，檢查前端有沒有跟上。說明在 [contract/README.md](contract/README.md) |
| `spec_runner.py` | 規格範例的執行器（Python）：專案只寫接上的部分。說明在 [SPEC-FORMAT.md](SPEC-FORMAT.md) 第 8 節。需要 PyYAML |
| `apidoc.py` | API 文件：從規格產生 OpenAPI 與給人讀的網頁，例子取自執行範例時錄下來的真實請求與回應。說明在 [SPEC-FORMAT.md](SPEC-FORMAT.md) 第 9 節。需要 PyYAML |
| `SPEC-FORMAT.md` | 規格的格式：怎麼寫規則、範例與設定檔 |
| `tests/` | 判決程式、核准工具、核准入口的測試 |
| `pytest_gate.py` | pytest 的外掛：已知失敗的登記、CI 不跑的測試。需要 pytest |
| `manual/` | 操作手冊、示意圖、說明書網站的檢查與產生。需要 Node；示意圖與截圖另外需要 Playwright |
| `ui-rules/` | 前端頁面規則的格式檢查、出處檢查與測試資料產生。需要 Node 與 js-yaml |
| `ci/github/law-check.yml` | GitHub Actions 的 workflow 範本 |
| `ci/gitlab/law-check.yml` | GitLab 的 pipeline 主檔範本 |
| `VERSION` | 版本號 |

## 專案要自己準備的東西

| 檔案 | 內容 |
|---|---|
| 律法清冊（預設 `law/manifest.txt`） | 哪些路徑是律法、屬於哪一類；修法紀錄放哪個目錄；裁決紀錄是哪個檔案 |
| 修法紀錄的目錄（清冊裡用 `@amendments` 指定） | 每次修法一個 JSON 檔 |

清冊的格式：

```
@decision-log <裁決紀錄的檔案>
@decision-dir <裁決的目錄>/          （可以不寫。寫了之後一筆裁決一個檔案，見「裁決編號」）
@amendments <修法紀錄的目錄>/
@allowed-with-amendment <修法 PR 可以一起改的路徑樣式>

<路徑樣式>  <類別>
```

- 類別：`ruling`、`spec`、`gate`、`tradition`、`baseline`。只有 `baseline` 的規則不同：只刪除行的修改免修法。
- 路徑樣式：`*` 比對一層目錄內的任意字元，`**` 可跨目錄，結尾是 `/` 表示整個目錄。一個路徑符合多行時以最後一行為準。
- **清冊必須把 `harness-core/`（或安裝後的位置）、CI 設定、清冊自己列為律法。** 否則 PR 可以直接改掉它們。

實際的例子見所在專案的 `law/manifest.txt` 與 `law/README.md`。

## 封閉的範例

`spec-profile.yaml` 有 `closed_output_roles` 時，`spec_lint.py` 要求這些角色讀得到的每一支查詢都有封閉的範例（`only` 封閉輸出的最外層與第一層的物件欄位）。沒有寫這一項就不檢查。規則與限制見 `SPEC-FORMAT.md`。

範例斷言的 `output`、`only` 與步驟的 `save` 用到的第一層欄位，必須寫在那支 use case 的 `output.fields` 或 `output.variants`；`absent` 不檢查（D-133）。規則與限制見 `SPEC-FORMAT.md`。

查詢有 `output.visible_to`、而目錄的 `http.yaml` 對這支查詢只有一種形狀時，角色看不到的第一層欄位在契約裡必須可以沒有值，否則要用 `variants` 寫出那個角色的形狀（D-147）。規則與限制見 `SPEC-FORMAT.md`。

目錄的 `http.yaml` 每個端點 `data` 第一層的欄位，要等於那支 use case 的輸出欄位表；名稱不同時端點寫 `output_names`，`data` 直接是陣列時寫 `output_from`（D-148）。規則與限制見 `SPEC-FORMAT.md`。

`spec-profile.yaml` 有 `role_denied_code` 時，每支查詢與命令（`kind: query`、`kind: command`）要有授權的範例（查詢 D-152，命令 D-156）：`guards` 裡錯誤代碼屬於 `denied` 分類的每一條，要有一個範例是這支 use case 被那個代碼拒絕；`actor.roles` 的每個角色，要有一個範例是只有那個角色的操作者成功執行。成功的情形到不了的 use case，在 `examples.yaml` 的 `not_covered` 用 `kind: unreachable` 的項目的 `usecases` 登記，就不要求成功的範例。沒有寫這一項就不檢查。規則與限制見 `SPEC-FORMAT.md`。

`spec-profile.yaml` 有 `not_covered_kind_required: true` 時，擋下的 v2 目錄 `not_covered` 每一筆要有 `kind`（D-155）：`gap`（規則存在、範例驗不了）、`unreachable`（照規格的操作到不了）、`note`（說明，不能有 `rules`）。各類的筆數列在報告裡。寫了 `kind` 的項目不論有沒有這一項都檢查值。分類對不對不檢查。

`spec-profile.yaml` 有 `output_values` 時，擋下的 v2 目錄每支 use case 的輸出欄位表（含 `variants`，照 `output_types` 展開到最底層）的每個欄位，至少要有一個成功的範例斷言它的值（D-160）。`list` 只列出，`required` 擋下。`save` 存下而且後面有用到的欄位算斷言；`only`、`absent` 與只斷言到上層的不算。欄位上寫 `unasserted: <理由>` 就不要求；寫了卻有範例斷言它，兩種模式都擋。

## 合併衝突的標記

`spec_lint.py` 每次都會另外掃一次整個專案（不只規格目錄），文字檔裡留著合併衝突的標記時判定未通過，報告列出檔案與行號。

| 項目 | 規則 |
|---|---|
| 掃哪些檔案 | git 追蹤的檔案裡副檔名是 `.md`、`.yaml`、`.yml`、`.json`、`.txt`、`.java`、`.ts`、`.html`、`.scss`、`.gradle`、`.py` 的。不是 git 的工作目錄時掃整個目錄，跳過名稱以 `.` 開頭的資料夾與 `node_modules` |
| 什麼算標記 | 行首七個 `<` 加一個空白、行首七個 `>` 加一個空白；整行剛好七個 `=` 只有同一個檔案也有前兩者之一時才算 |
| 例外 | 沒有例外清單。只認行首，寫在行內（反引號、表格）的不算 |

## 規格檢查要的設定

`spec_lint.py` 不寫死任何專案路徑：

| 設定 | 來源 |
|---|---|
| 裁決紀錄 | 清冊的 `@decision-log`（`--manifest` 指定清冊，預設 `law/manifest.txt`） |
| 設計決策（`design_decision` 出處）所在的目錄 | `--design-docs` |
| 驗收範例與情境（`example`、`scenario` 出處）所在的目錄 | `--testing-docs` |
| 禁用的實作詞彙 | 規格目錄裡的 `forbidden-vocabulary.txt`，缺少時判定無法評估 |
| 操作者的欄位、錯誤分類、guard 順序的說明 | 規格目錄裡的 `spec-profile.yaml`，缺少時判定無法評估 |
| 預設的時鐘起始時間、不帶時區的時間用哪個時區 | `spec-profile.yaml` 的 `clock_start`、`local_time_zone`（`profile_version: 2`）。有 `spec_version: 2` 的規格時才需要 |

沒有設定 `--design-docs` 或 `--testing-docs` 時，用到該類出處的規則一律算問題，不會略過。

## 核准簽章

清冊加上下列指示之後，修法 PR 除了結構檢查，還要有核准者的簽章才會通過：

```
@approval-schemes ssh
@approvers-ssh <核准者清單的檔案>
@approvals-required 1
```

| 指示 | 說明 |
|---|---|
| `@approval-schemes` | 接受哪些簽章方案，用逗號分隔。目前支援 `ssh`。沒有這一行就不檢查簽章，報告會把它列為沒有評估的項目 |
| `@approvers-<方案>` | 那個方案的核准者清單在 repo 裡的路徑。`ssh` 用 OpenSSH 的 allowed_signers 格式 |
| `@approvals-required` | 需要幾個不同核准者的有效簽章，預設 1 |

運作方式：

- 判決程式為每次修法算一個**內容雜湊**：修法紀錄本身，加上每個被改動的律法檔案的內容與檔案模式（一般檔案、可執行檔、符號連結）。修法紀錄宣告夾帶建構時（見下一節），夾帶的程式也算在內。報告會印出這個值。
- 核准者用 `law_approve.py` 對這個值簽章，產生 `<修法紀錄的 id>.<核准者名稱>.approval.json`，和修法紀錄放在同一個目錄。
- 核准檔的欄位：`amendment`（修法紀錄 id）、`scheme`、`signer`、`digest`（被簽的內容雜湊）、`reviewed_commit`（核准者檢查的 commit）、`signature`。
- `reviewed_commit` 不在簽章裡，但必填，判決程式驗證它是存在的 commit（不是 tag）、在這次修改的歷史裡，而且在它上面重新認定的修法內容算出的雜湊等於 `digest`。
- 簽完之後，紀錄或律法檔案再有任何修改，雜湊就不同，簽章失效。
- 核准者清單和清冊一樣，讀的是 base 上的版本。**清冊必須把核准者清單列為律法。**

## 修法 PR 夾帶建構（D-184）

修法 PR 原則上不能夾帶律法與文件以外的修改（P4）。例外：**修改既有的規格**時，規格新寫的列要等程式改了才會通過；律法與程式分兩張 PR 的話，中間那張一定是紅的。這時修法 PR 可以把這次的建構一起帶上。

宣告寫在修法紀錄：

```json
{
  "id": "…",
  "decision": "D-<編號>",
  "reason": "…",
  "paths": ["…"],
  "carries_build": "<為什麼要夾帶：哪些既有的列在程式改之前會紅>"
}
```

宣告之後，P4 換成下面三項檢查，其餘照修法 PR：

| 檢查 | 不通過的情況 |
|---|---|
| 夾帶建構的理由（`carries_build`） | 不是非空的字串（`null`、空白、陣列、布林都不算） |
| 夾帶建構時修改了既有的規格 | 沒有修改任何 base 上已經存在、分類為 `spec` 的檔案（只新增或刪除規格不算：新的範圍照修法、建構、修法三張 PR） |
| 夾帶建構的提交標題以 `law+build:` 開頭並寫出裁決 | 範圍內沒有一個非 merge 提交的標題以 `law+build: ` 開頭並寫出紀錄的裁決編號；`decision` 是 `none` 時一律不通過 |

- 夾帶的程式**算進內容雜湊**：簽完之後程式再改一個字、或多加一個程式檔，簽章就失效。允許和修法放在一起的文件（`@allowed-with-amendment`）照舊不算。
- 報告會另外列出「夾帶的建構」。核准工具（`law_approve.py`、`law_sign.py`）列出的「簽章涵蓋的檔案」也包含它們。
- 問題側涵蓋清單照樣檢查夾帶的程式。
- 標題的規定是讓人在 PR／MR 清單上就看得出這張同時是律法與建構。PR／MR 的標題也用同樣的開頭（判決程式讀不到 PR 標題，這一條由開 PR 的人遵守）。
- 沒有宣告時，雜湊的算法與以前相同，已經簽過的修法不必重簽。

## 問題側涵蓋清單

清冊加上 `@coverage <清單檔案>` 之後，每個 PR（建構 PR 也一樣）都會檢查問題側的修改是否在清單內。清單讀 base 上的版本，所以清單本身要列為律法。

```
@problem-side <路徑樣式>                 問題側的範圍，可以有多行
<路徑樣式>  legislated     <規格>         已立法：規格（目錄或檔案）必須存在於 base
<路徑樣式>  grandfathered  <說明>         未立法但暫准
```

| 修改的檔案 | 判決 |
|---|---|
| 不在 `@problem-side` 範圍內 | 不檢查 |
| 刪除 | 不檢查 |
| 符合 `legislated` | 規格存在就通過。規格可以是目錄（aggregate），也可以是檔案（跨 aggregate 的共用層，例如 `specs/http-common.yaml`，D-061） |
| 符合 `grandfathered` | 通過；報告列出「未立法範圍的修改」，在 GitHub Actions 上另外輸出 `::warning` |
| 不符合任何一行 | 未通過：未立法的新範圍 |

路徑樣式的寫法與清冊相同，一個路徑符合多行時以最後一行為準。樣式是目錄時，目錄裡之後新增的檔案也算符合，不會被擋下；要讓新檔案先經過修法，就一個檔案寫一行（本專案的清單全部逐檔登記，D-127）。清單格式錯誤、缺少 `@problem-side`、或 base 上沒有清單檔案時，判定無法評估。

新增簽章方案的方式：在 `law_check.py` 的 `VERIFIERS` 登記一個驗證函式，輸入是核准者清單、核准者名稱、被簽的訊息、簽章。

`ssh` 方案不限定金鑰的種類：實體金鑰、電腦內建的驗證器、由 agent 保管的金鑰、有密碼保護的私鑰檔都能簽，判決程式只看簽章對不對得上核准者清單裡的公鑰。各種做法的強度與限制見 `APPROVING.md` 第七節。核准工具會拒絕沒有密碼保護的私鑰檔，以及已經載入 ssh-agent 的有密碼私鑰；這是防不小心，判決程式分不出來。

核准者的操作步驟見 `APPROVING.md`。

## 建構依據的裁決

清冊加上 `@build-ruling required` 之後，建構 PR 要宣告它依據的裁決，而且那個裁決已經在 **base** 的決策紀錄（`@decision-log`）裡生效。沒有這一行時不檢查。

修法 PR 還沒合併時，它新增的裁決不在 base，依據它的建構 PR 就過不了；修法合併之後自動放行。這擋的是「依據還沒生效的裁決所做的建構先併進主線」。

宣告寫在提交訊息：

| 寫法 | 意思 |
|---|---|
| 提交的**標題**裡有 `D-<編號>` | 依據這個裁決。可以有好幾個；位數要與決策紀錄裡的編號相同，位數不同的代號（例如批次「D-1」）不算 |
| 提交訊息裡有一行 `Ruling: none — <理由>` | 沒有裁決可指（清理、純重構、升級相依套件）。理由必填；分隔符號可以是 `—`、`-`、`:` |

判決：

| 情況 | 判決 |
|---|---|
| 差異裡沒有程式（只改文件、只縮短基線） | 不檢查 |
| 修法 PR | 不檢查（修法 PR 不能夾帶程式；宣告夾帶建構的，改由「修法 PR 夾帶建構」一節的標題檢查要求寫出裁決） |
| 範圍內的非 merge 提交都沒有宣告 | 未通過 |
| `Ruling: none` 沒有寫理由 | 未通過 |
| 宣告的裁決不在 base 的決策紀錄 | 未通過 |
| 宣告的裁決狀態不是 `accepted`，或讀不到狀態 | 未通過 |
| 有 `Ruling: none` 而且有理由 | 通過；報告列出「沒有對應裁決的建構」，在 GitHub Actions 上另外輸出 `::warning` |

- 以 PR 為單位：`merge-base..head` 之間所有非 merge 提交的宣告合起來看，不要求每一個提交都有。
- 裁決的狀態：決策紀錄裡該裁決的段落中，`Status` 標題之後第一個非空行開頭用反引號括起來的字。
- 這項檢查只看程序。宣告了不相干但存在的裁決、把有依據的建構寫成 `Ruling: none`，判決程式分不出來；後者會出現在提醒裡，由負責人在合併前看。

## 裁決編號（0.14.0）

修改到決策紀錄（`@decision-log`）的 PR，不論修法或建構，另外檢查兩項：

| 檢查 | 不通過的情況 |
|---|---|
| 裁決編號沒有重複 | 同一個編號有兩個標題。base 上早就重複的不算這次的問題 |
| 新增的裁決編號還沒有人用 | 分支建立之後，base 上已經有同編號、不同標題的裁決 |

- 只認最高層的裁決標題，內文裡提到編號的小標題不算。

### 一筆裁決一個檔案（0.25.0）

每一張修法都在同一個裁決紀錄的檔尾加一段時，同時開的兩張修法一定衝突，簽過的還要重簽。清冊加上 `@decision-dir <目錄>/` 之後：

- 新的裁決寫成 `<目錄>/D-<編號>.md`，一個檔案一筆，內容和原本裁決紀錄裡的一段相同。
- 原本的裁決紀錄（`@decision-log`）不搬、照樣有效，但是**凍結**：不可以再加新的裁決。修改舊裁決的內文（例如狀態改成 `superseded`）可以。
- 所有讀裁決的檢查（這裡、`spec_lint.py`、`rule_check.py`、`principle_check.py`）兩邊都讀。
- 目錄要列在清冊裡當成律法（通常是 `ruling`），裡面其他檔名的檔案不算裁決。

多兩項檢查：

| 檢查 | 不通過的情況 |
|---|---|
| 新的裁決寫在裁決的目錄 | 這次在裁決紀錄裡新增了裁決 |
| 裁決的檔名與編號一致 | 目錄裡的 `D-<編號>.md` 不是剛好一筆裁決，或裡面的編號和檔名不同 |

「裁決編號沒有重複」同時看兩邊：同一個編號出現在裁決紀錄與目錄、或兩個檔案，都不通過。

導入的那一張修法只加清冊的這一行與目錄的分類。清冊取自合併目標，所以新的檢查從下一張修法開始生效。

### 登記檔也照裁決分開（0.26.0）

已知失敗、已知違規這類「只能刪」的登記（清冊的 `baseline`），兩張修法都登記時也會在同一個檔案相撞。清冊把登記檔旁邊的目錄也列為 `baseline` 之後：

```
ci/known-failures.txt     baseline
ci/known-failures.d/      baseline
```

- 新的登記寫成 `<登記檔去掉 .txt>.d/D-<編號>.txt`，一筆裁決一個檔案，每一行的寫法和舊檔相同。
- 舊的登記檔不搬、照樣有效，但是**凍結**：只能刪，修法也不可以再加。
- 建構把登記清掉時刪掉那幾行；一個檔案清空了就整個刪除，都不用修法。
- 讀登記的檢查兩邊都讀：`rule_check.py`、`principle_check.py`（`known-violations.d/`）、`pytest_gate.py`（設定的登記檔旁邊的 `.d/`）、`manual/manual.js`（`manual/known-failures.d/`）。專案自己讀登記的程式要自己改。

多三項檢查，不通過時才列出來：

| 檢查 | 不通過的情況 |
|---|---|
| 登記只能刪 | 沒有修法紀錄，卻新增了登記（新的檔案或新的行） |
| 新的登記寫在登記的目錄 | 目錄已經列進清冊，這次卻在舊的登記檔加了行（改寫既有的行也算） |
| 登記檔的檔名是這次的裁決 | 新增的 `D-<編號>.txt` 不是這次修法紀錄指向的裁決 |

- **守不到的**：登記檔裡每一行寫的裁決和檔名一不一樣，沒有檢查。沒有把目錄列進清冊的登記檔，照舊。

- **看不到還沒合併的其他 PR。** 兩個 PR 取了同一個編號時，先合併的會過，後合併的要等檢查重跑才會擋。推送前用 `tools/ruling_id.py` 可以提早發現。


### 別的修法先合併，不會讓簽章失效（0.28.0）

兩張修法改到同一個檔案的不同位置（例如由規則產生的檔案），一張先合併。後合併的那一張，合併後的內容和簽章時不同，內容雜湊也就不同。

合併之後的檢查（base 是合併前的目標分支、head 是 merge commit）遇到這種情形會再看一步，三件事都成立才通過：

1. head 只有兩個上游，第一個就是 base。
2. 合併進來的那一邊，相對於 base 恰好是這一筆修法，它的內容雜湊等於簽的。
3. head 的整個內容和 `git merge-tree --write-tree` 算出來的自動合併結果相同（要 git 2.38 以上）。

通過時報告會列出哪些檔案和簽章時不同。合併時有人另外改過、手動解過衝突、squash 或 rebase 合併，照舊不通過。PR 上（合併之前）的檢查不變。

## pytest 的閘門

修法時先寫好的測試，建構完成之前會失敗。`pytest_gate.py` 讓這些測試登記之後算預期，其他的照樣要通過。

```
PYTHONPATH=harness-core python -m pytest -p pytest_gate
```

| 檔案 | 內容 | 清冊的類別 |
|---|---|---|
| `ci/known-failures.txt` | 一行一個：`tests/<檔案>.py::<測試>  D-<編號>`。沒有已知失敗時，放只有註解的檔案 | `baseline`：建構只能刪 |
| `ci/unit-excluded.txt`（可以沒有） | CI 不跑的測試檔，一行一個，`#` 之後寫原因 | `gate` |
| `pytest.ini` | 位置不同、或要排除共用 fixture 時才要寫，寫法在 `pytest_gate.py` 的開頭 | `gate` |

- 登記的測試通過了、不存在、或 CI 不跑它，都是錯誤。
- 只有「還沒有建構」的失敗算預期：比對不符、模組或名稱還不存在。測試自己寫錯照樣是紅燈。
- CI 不跑的測試會印出數量，清單寫進 `ci-excluded.txt`，建議存成 CI 的產物。
- CI 的指令要寫在 MR 改不到的地方，或把 CI 設定列進清冊。拿掉 `-p pytest_gate` 就沒有閘門。

## 程式寫法的規則（0.19.0）

規格與範例守的是「系統做了什麼」。`rule_check.py` 守的是程式的寫法，例如「呼叫外部服務要有等候上限」。

一條規則是 `law/rules/<編號>/` 這個目錄：

| 檔案 | 內容 |
|---|---|
| `rule.yaml` | 編號、標題、出處（漏網 `E-xx`、裁決 `D-xxx` 或原則 `P-xx`，至少一個）、為什麼、怎麼改、檢查哪些檔案、檢查的方式 |
| `samples/bad/` | 違規的樣本。檢查一定要指出來 |
| `samples/good/` | 合格的樣本。檢查一定不能指出來 |
| `check.py` 之類 | 檢查的方式是 `command` 時，專案自己的檢查程式 |

- 檢查有兩種：`pattern`（某種寫法不能出現，或一定要出現）與 `command`（自己的程式，每一處違規印一行「路徑:行號: 說明」）。都是固定的程式，不用 AI 判斷。
- **每次執行先拿樣本測檢查本身。** 違規樣本沒有被指出來，結果是「規則壞了」，不會去掃專案。
- 規則建立之前就有的違規登記在 `law/rules/known-violations.txt`，一行一處（`R-01  app/x.py`）。登記的比實際多或少都不通過。清冊把它列成 `baseline`，建構就只能刪、不能加。
- `law/` 在清冊裡是 `gate`，所以規則、樣本與檢查程式的修改都要修法與簽章。
- 欄位的寫法見 `rule_check.py` 開頭的說明。

```
python harness-core/rule_check.py --repo . [--escapes <漏網紀錄>]
```

沒有給 `--escapes` 時，`E-xx` 的出處不核對，報告會寫明。CI 要多一個 job 執行它。

## 執行

```bash
python3 harness-core/law_check.py --base <合併的目標 commit> --head <要檢查的 commit>
```

| 參數 | 說明 |
|---|---|
| `--base` | 合併的目標。清冊讀這個 commit 上的版本 |
| `--head` | 要檢查的 commit |
| `--repo` | git 工作目錄，預設是目前目錄 |
| `--manifest` | 清冊在 repo 裡的路徑，預設 `law/manifest.txt` |

結束代碼：`0` 通過，`1` 未通過，`2` 無法評估。無法評估不算通過。

需求：Python 3.8 以上、git。清冊要求 SSH 簽章時，另外需要 OpenSSH 8.2 以上的 `ssh-keygen`。

## 安裝到另一個專案

目前只能複製：

1. 把整個 `harness-core/` 複製到專案裡。
2. 寫專案自己的律法清冊。
3. 用 GitHub 時，把 `ci/github/law-check.yml` 複製到專案的 `.github/workflows/`。GitLab 見下面的「GitLab」。
4. 在專案的 CI 裡執行 `python3 -m unittest discover -s harness-core/tests`（要先安裝 PyYAML）。

複製的做法收不到之後的修正，要自己比對 `VERSION` 更新。複製過去之後它就是那個專案的律法，更新也要修法。

`spec_lint.py` 檢查的規格格式見 `SPEC-FORMAT.md`。只用律法檢查與簽章時，不需要它。

### GitLab

GitLab 的 MR 執行的是來源分支的 `.gitlab-ci.yml`，MR 可以把檢查刪掉。所以主檔要放在 MR 改不到的地方：

1. 另外開一個專案，只有負責人能推送。使用者至少要能讀它，不然 pipeline 建不起來。
2. 把 `ci/gitlab/law-check.yml` 複製過去，照檔頭改三個地方。
3. 確認被檢查的專案，目標分支上已經有 `law/manifest.txt` 與 `harness-core/law_check.py`。沒有的話，每條 pipeline 都會失敗。
4. 在被檢查的專案設定（要 Maintainer）：

| 位置 | 設定 |
|---|---|
| Settings → CI/CD → General pipelines | CI/CD configuration file 填 `<檔名>.yml@<群組>/<主檔的專案>` |
| Settings → Merge requests | 勾 Pipelines must succeed，不勾 Skipped pipelines are considered successful |
| Settings → Repository → Protected branches | 目標分支：Allowed to push 選 No one，不允許強制推送 |

## CI 上的兩個要點

- **判決程式不能取自被檢查的那一方。** 範本用 `pull_request_target`，再用 `git show` 從 base 的 commit 把判決程式抽出來執行，所以 PR 改不到判決自己的程式。
- **不執行 PR 的任何程式。** 工作目錄裡是 PR 的檔案，job 只用 git 讀它們。

## 測試

```bash
python3 -m unittest discover -s harness-core/tests -v
```

## 設計的原則（0.20.0）

規格與規則都是建構之後由機器檢查。原則是**設計的時候**讀的：寫需求書、畫示意圖、寫規格之前。例如「清單頁的工具列固定，只有表格自己捲」。

一條原則是 `law/principles/<編號>/` 這個目錄：

| 檔案 | 內容 |
|---|---|
| `principle.yaml` | 編號、標題、從哪一天開始算數、適用範圍、要求什麼、為什麼、出處、一個是非題、系統裡照做的例子、對應的規則 |
| `bad/` | 不合格的例子，至少一個檔案：模擬畫面、圖、程式片段都可以 |
| `good/` | 合格的例子，至少一個檔案 |

- 出處至少一個：裁決（`D-xxx`）、漏網（`E-xx`），或負責人的原話 `{said: …, date: …}`。
- 例子寫的是路徑時，檔案要存在，而且不可以登記了已知違規：不合格的程式不能當範本。
- 原則與規則要互相指到：原則的 `rules` 列出規則，規則的 `sources` 寫原則的編號。只有一邊寫是未通過。
- `rule_check.py` 不掃原則的目錄，不合格的例子不會算成專案的違規。

設計的文件（示意圖的說明、需求書、規格的說明）附一節原則對照表：

```markdown
## 原則對照

適用範圍：畫面
對照日期：2026-12-30

| 原則 | 結果 | 說明 |
|---|---|---|
| P-02 工具列固定 | 照做 | 圖 r07：搜尋與「確認」在表格上方 |
| P-04 單一入口 | 不照做 | 理由……，見題目 2 |
```

- 適用範圍符合、而且對照日期當天已經算數的原則，每一條都要有一列。之後才加的原則不會讓舊文件變紅。
- 結果是「照做」「不照做」「不適用」，說明不可以空白。
- 用 `--docs <目錄>` 指定去哪裡找，只檢查有「## 原則對照」這個標題的 `.md`。

```
python harness-core/principle_check.py --repo . --docs docs
```

**檢查不到的**：對照表寫「照做」，設計其實沒有照做。機器看不懂圖，這個要負責人看。文件根本沒有附對照表，也檢查不到。

## harness 的方向（0.21.0）

harness 定大方向，各專案定自己的原則與規則。`directions.yaml` 是方向的清單（`G-01` 起），每個方向有一句話、為什麼、導入時專案要回答的問題、別的專案怎麼做的。

**方向不能直接當原則用**：它沒有例子、沒有出處。專案要寫成自己的 `law/principles/P-xx`，用自己的畫面與程式當例子，由自己的負責人裁決。

專案在 `law/principles/directions.yaml` 回答每一個方向（這個檔案是律法）：

```yaml
directions:
  G-06: { adopt: [P-06] }                                    # 採用：指到原則或規則
  G-02: { decline: 後端沒有畫面，由前端採用, decision: D-066 }   # 不採用：理由與裁決
```

- 採用的原則要寫 `from: [G-06]` 指回方向；原則寫了 `from` 的方向，答案也要列它。只有一邊寫是未通過。
- 一個方向可以對到好幾條，一條原則也可以來自好幾個方向。只有規則、沒有原則的，`adopt` 直接寫規則的編號。
- **少回答一個是未通過。** harness 多一個方向時，專案更新 harness-core 的那一次修法要補上答案。
- 專案沒有複製 `directions.yaml` 時不檢查，報告會寫「harness 的方向沒有核對」。

規則的樣板在 harness repo 的 `rule-templates/`，依技術分資料夾，可以複製去改，不會自動生效。

原則的樣板（0.29.0）在 harness repo 的 `principle-templates/`：頁面的種類、後端工作的種類、前後端的共通原則。方向的 `principle_templates` 欄位指到它們，只是給人看的指路，檢查不讀這個欄位。樣板不跟著 harness-core 複製；專案複製之後要改成自己的原則，用自己的例子。

0.29.0 多了三個方向：G-11（先決定畫面是哪一種）、G-12（要人處理的畫面先寫要處理什麼、按哪裡）、G-13（先決定後端的工作是哪一種）。G-02 多問一題「哪幾種頁面適用」。專案更新到這一版時要補上三個答案。

0.29.1 只改 `directions.yaml` 的一個欄位：G-13 的 `seen_in` 補上第二個專案的後端 P-08。檢查不讀這個欄位，專案不用為了這一版更新。

**檢查不到的**：專案寫「採用 P-06」，而 P-06 的內容其實和這個方向無關。
