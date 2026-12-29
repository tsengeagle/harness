# 規格格式

規格寫「系統應該怎麼做」：誰能做、會被什麼擋下、成功後怎樣，並附上能執行的範例。這份說明給寫規格的人看。

- 這裡寫的是版本 2（`spec_version: 2`），新專案一律用它。版本 1 只為了舊專案保留，不再說明。
- 格式由 `spec_lint.py` 檢查。說明和程式不一致時，以程式為準，並修正這份說明。
- 完整而且檢查得過的例子：[圖書館借書](https://github.com/tsengeagle/harness/tree/main/examples/library)。先看它，再查這份說明。

**檢查通過只代表寫法正確、每條規則都有交代。** 規則對不對，要由負責人看；程式符不符合，要由執行器執行範例。

## 1. 檔案

一個功能（aggregate）一個目錄，名稱用小寫加連字號。

```
specs/
  spec-profile.yaml          這個專案的角色、錯誤分類、時區（第 6 節）
  forbidden-vocabulary.txt   規格裡不得出現的實作詞彙，一行一個正規表示式
  http-common.yaml           API 共用的外殼與狀態碼（第 5 節，有 API 才要）
  <功能>/
    model.yaml               狀態、轉移、不變的規則。只有這個一定要有
    usecases.yaml            每個操作的合約
    examples.yaml            範例
    http.yaml                API 的路徑與回應的形狀（有 API 才要）
    OPEN-QUESTIONS.md        還沒裁決的題目（有 proposed 的規則才要）
```

- 每個檔案開頭寫 `spec_version: 2` 與 `kind`：`aggregate`、`usecases`、`examples`、`http`。
- **每一層只能寫說明裡有的欄位**，多寫或拼錯都會被擋下。想補充說明，任何一層都可以寫 `note`。

## 2. 規則

帶 `id` 的項目都是規則：前置檢查、操作的規則與成功結果、轉移、不變的規則。

```yaml
- id: LN-BOR-01
  when: 這本書有 BORROWED 的借閱
  outcome: { result: REJECTED, code: BOOK_ALREADY_BORROWED, no_change: true }
  status: decided
  source: [{ decision: D-001 }]
```

| 規定 | 說明 |
|---|---|
| `id` 不重複、不改號 | 大寫英數，三段：`<前綴>-<分組>-<序號>`。廢止就刪掉，不拿來重用 |
| `status: decided` 要有 `source` | 指向真的存在的東西，見下表 |
| `status: proposed` 要有 `question` | 指向同目錄 `OPEN-QUESTIONS.md` 的題號，例如 `### Q-01`。引用它的範例還不能當驗收依據 |
| 一條規則一個結果 | `SUCCESS` 或 `REJECTED`。`REJECTED` 要有 `code`，並列在同檔的 `error_codes`。不能寫「A 或 B」 |
| 不寫實作 | 類別名、資料表、API 路徑都不行，由 `forbidden-vocabulary.txt` 檢查。`http.yaml` 例外 |

| `source` 的寫法 | 指向 |
|---|---|
| `{ decision: D-001 }` | 裁決紀錄裡的標題。裁決紀錄的位置讀清冊的 `@decision-log` |
| `{ rule: LN-INV-01 }` | 另一條規則 |
| `{ doc: docs/x.md, section: "§2" }` | 文件。只檢查檔案存在，不檢查章節 |
| `{ design_decision: DD-03 }` | 設計決策。執行時要用 `--design-docs` 指定目錄 |
| `{ example: EX-018 }`、`{ scenario: TS-001 }` | 既有的測試文件。執行時要用 `--testing-docs` 指定目錄 |

**檢查程式只核對有 `id` 的規則。** 屬性、列舉、錯誤代碼、輸入與輸出的欄位也可以寫 `status` 與 `source`，但沒寫或指向不存在的裁決都不會被發現，要靠人看。

## 3. `model.yaml` 與 `usecases.yaml`

下面的「規則欄位」是指 `status`、`source`、`question`。

### `model.yaml`

| 欄位 | 內容 |
|---|---|
| `name`、`term` | 英文名稱、中文用語 |
| `identity` | `name`、`type`、`assigned_by` |
| `sources[]` | 整份檔案的出處，寫法同 `source` |
| `attributes[]` | `name`、`type`、`required`、`initial`、`assigned_by`、`mutable`、`external`、規則欄位 |
| `entities[]` | `name`、`term`、`attributes` |
| `enums[]` | `name`、`values`、規則欄位 |
| `transitions[]` | `id`、`from`、`to`、`by`（哪個操作）、`when`、規則欄位。同一個 `from`、同一個操作有兩條時，`when` 必須不同 |
| `terminal_states` | 到了就不再改變的狀態 |
| `invariants[]` | `id`、`text`、規則欄位。永遠成立的規則 |
| `ports[]` | 外部系統：`name`、`term`、`operations[]`（`name`、`returns`） |
| `deferred_transitions[]` | 存在、但還沒立法的轉移：`from`、`to`、`by`、`when` |
| `deferred_attributes`、`deferred_behaviors` | 這次不處理的項目，寫成文字 |

### `usecases.yaml`

| 欄位 | 內容 |
|---|---|
| `aggregate` | `model.yaml` 的 `name` |
| `sources[]` | 同上 |
| `error_codes[]` | `code`、`category`（`spec-profile.yaml` 列出的分類）、規則欄位 |
| `guards[]` | 共用的前置檢查：`id`、`when`、`outcome`、規則欄位 |
| `input_types`、`output_types` | 名稱 → 欄位的清單，給輸入、輸出裡的物件用 |
| `usecases[]` | 每個操作，見下表 |

| 操作的欄位 | 內容 |
|---|---|
| `name`、`summary` | 名稱與一句話說明 |
| `kind` | `command`（會改變資料）或 `query`（只讀取） |
| `actor` | 誰能做，例如 `{ roles: [READER] }` |
| `input[]` | `name`、`type`、`required`、規則欄位 |
| `guards` | 前置檢查的 `id`。**順序就是檢查的順序**，檢查程式不核對 |
| `guard_exceptions[]` | 這個操作不套用某條前置檢查：`guard`、`text`、規則欄位 |
| `rules[]` | 這個操作自己的規則：`id`、`when`、`text`、`outcome`、規則欄位 |
| `success` | `state[]`（`id`、`text`、規則欄位）、`emits[]`（`event`、規則欄位） |
| `output` | `fields[]`（`name`、`type`）、規則欄位。依角色有不同的形狀時加 `variants`、`visible_to`（第 6 節） |

### 型別

| 型別 | 意思 |
|---|---|
| `id` | 識別碼。範例不能假設它的格式 |
| `text` | 文字。`required` 時不能是空白 |
| `int`、`boolean` | 整數、是否 |
| `decimal(2)` | 小數兩位。範例裡寫成文字，例如 `"0.50"` |
| `datetime` | 時間點。範例裡一定要帶時區 |
| `enum LoanStatus` | 列舉，值寫在 `model.yaml` 的 `enums` |
| `list<T>`、`set<T>` | 清單、不重複的集合 |
| `ref Book` | 另一個 aggregate 的識別碼 |
| 自訂的名稱 | `input_types` 或 `output_types` 裡的物件 |

## 4. `examples.yaml`

一個範例是「先準備什麼，做什麼，應該得到什麼」。

```yaml
- name: borrow_taken_book
  basis: [LN-BOR-01]
  given: [{ use: borrowed_by_ann }]
  when: { run: BorrowBook, as: bob, input: { bookId: book-1 } }
  then: { result: REJECTED, code: BOOK_ALREADY_BORROWED }
```

| 欄位 | 內容 |
|---|---|
| `name` | 只能用英數字與 `_` `.` `-`，同一個檔案裡不重複 |
| `basis` | 驗證哪些規則，寫 `id` |
| `given` | 準備的步驟 |
| `when` | 要驗證的那一步，只有一個 |
| `then` | 結果。`REJECTED` 時只能寫 `code` |
| `observe` | 做完之後用查詢看狀態，每一步可以有 `expect` |
| `clock` | `{ start: <時間> }`。不寫就用 `spec-profile.yaml` 的 `clock_start` |
| `matrix` | 同一個範例換不同的值，見下面 |
| `needs` | 用到還沒立法的操作時列在這裡。執行器會把這個範例算成未通過 |
| `derived_from` | 改寫自哪個舊的測試，只供追溯 |

**只透過操作準備與觀察資料，不直接讀寫資料庫。**

檔案最上層還有：`actors`（操作者）、`fixtures`（重複使用的準備步驟，寫在 `steps`，也可以有 `needs`）、`expectations`（重複使用的斷言）、`not_covered`。

### 步驟

一個步驟是下面其中一種。`when` 只能用 `run` 或 `http`。

| 寫法 | 意思 |
|---|---|
| `run: BorrowBook` | 執行操作。`as` 是操作者，`input` 是輸入，`save: { loan: loanId }` 把輸出存成變數，之後寫 `${loan}` |
| `use: borrowed_by_ann` | 展開 `fixtures` 裡的步驟，變數一起帶過來 |
| `advance: PT1H` | 時間前進一小時。一天是 `P1D` |
| `port: <埠>.<操作>`，加 `returns` | 設定外部系統回傳什麼 |
| `http: { method, path, body }` | 直接送請求，只能用在 `when`。用來驗證登入、內容的格式這類到不了操作的行為；業務規則不要寫在這裡。沒有登入寫 `as: anonymous` |

- 引用別的目錄寫 `<目錄>.<名稱>`，例如 `run: member.CreateMember`。
- 輸入要等別的規格完成才寫得出來時，在步驟寫 `input_pending: <原因>`。執行器會把這個範例算成未通過。
- `http` 步驟另有 `query`，以及原封不動送出的 `body_raw`。`body_raw` 只能用在被拒絕的範例。

### 斷言

`then` 與 `expect` 都可以用：

| 欄位 | 意思 |
|---|---|
| `result`、`code` | 成功或被拒絕，以及錯誤代碼 |
| `output` | 只比對寫出來的欄位 |
| `absent` | 這些欄位必須沒有值 |
| `only` | 這些欄位以外都不能有值。用來守「這個角色只能看到這些」 |
| `use_expect` | 引用 `expectations` 裡的斷言 |
| `emits`、`emits_include` | 發出的事件，只能用在 `then`。前者是全部，後者是其中幾個。每一項寫 `event`，要比對內容時加 `with`。事件要先寫在操作的 `success.emits` |

`output` 的鍵可以是路徑：

| 寫法 | 選到什麼 |
|---|---|
| `a.b` | 物件裡的欄位 |
| `items[*].status` | 清單的每一筆 |
| `items[loanId=${loan}].status` | 符合條件的每一筆 |
| `items[0].loanId` | 第一筆，只能用在 `save` |
| `.` | 輸出本身，只能用在 `only` |

清單一筆都沒選到時，斷言不成立。

### 矩陣

```yaml
- name: get_missing_loan
  basis: [LN-GRD-02]
  matrix:
    columns: [who]
    key: [who]
    rows: [[ann], [lib]]
  when: { run: GetLoan, as: "${who}", input: { loanId: no-such-loan } }
  then: { result: REJECTED, code: LOAN_NOT_FOUND }
```

- 每一列是一個範例，名稱加上 `key` 的值，例如 `get_missing_loan.ann`。
- 值只能是文字、數字、是否，不能是物件。`key` 的值只能用英數字與 `_` `-`。
- 變數和 `{ }` 寫在同一行時，要加引號：`"${who}"`。

### `not_covered`

每條規則要有範例，不然就要寫在這裡。

```yaml
not_covered:
  - { kind: gap, rules: [LN-INV-01], item: 同時借同一本書, reason: 範例一次只做一步，由並行的測試守 }
```

| `kind` | 什麼時候用 |
|---|---|
| `gap` | 規則存在，範例驗不了，交給別的測試。**只有這一類是真的缺口** |
| `unreachable` | 照規格做不到這個情形。成功的情形到不了的操作，寫在 `usecases` |
| `note` | 說明，不能寫 `rules` |

轉移不能只寫在 `not_covered`，每一條都要有範例。

## 5. `http.yaml` 與 `http-common.yaml`

```yaml
endpoints:
  - usecase: GetLoan
    method: GET
    path: "/loans/{loanId}"
    success: { status: 200, data: { bookId: id, reader: id, status: enum LoanStatus } }
```

- `data` 第一層的欄位要和操作的輸出相同。名稱不同時寫 `output_names: { API 的欄位: 操作的欄位 }`；`data` 直接是清單時寫 `output_from: <清單欄位>`。
- 沒有輸出寫 `'null'`。可以沒有值的欄位在型別後面加 `?`，並加引號：`"text?"`。
- 一個端點有幾種形狀時，用 `variants`（每項有 `name`、`data`）取代 `data`。
- 錯誤不用逐個寫：`http-common.yaml` 的 `status_by_category` 把錯誤分類對到狀態碼，`transport_codes` 列出不屬於任何操作的錯誤，例如沒有登入。

`spec_lint.py` 只核對 `http.yaml` 的欄位和操作的輸出。**實際的回應符不符合，要由專案的執行器比對。**

## 6. `spec-profile.yaml`

`kind: spec-profile`、`profile_version: 2`。必填的少一項就無法評估，不會用預設值。

| 必填 | 內容 |
|---|---|
| `actor_fields` | 範例的操作者有哪些欄位，型別是 `str` 或 `str_list` |
| `usecase_actor_fields` | 操作的 `actor` 有哪些欄位 |
| `error_categories` | 錯誤分類，例如 `denied`、`not_found`、`conflict` |
| `guard_order` | `text` 說明前置檢查的順序，`source` 指向裁決。只給人看 |
| `clock_start`、`local_time_zone` | 範例開始的時間（帶時區）與時區 |

| 選填 | 打開之後 |
|---|---|
| `role_denied_code` | 每個操作要有「角色不符被拒絕」的範例，允許的每個角色要有成功的範例。值是那條檢查的錯誤代碼 |
| `role_claims` | 範例的角色 → 登入憑證裡的角色名稱。用到 `http` 步驟時一定要有。寫了之後，所有角色都能用的操作不用寫「角色不符」的範例 |
| `not_covered_kind_required: true` | `not_covered` 每一筆都要有 `kind` |
| `output_values` | 每個輸出欄位都要有範例驗證它的值。`list` 只列出，`required` 會擋下。驗不了的欄位寫 `unasserted: <理由>` |
| `closed_output_roles` | 只能看一部分欄位的角色。它能用的每個查詢，都要有用 `only` 守住的範例，並在 `output.visible_to` 寫出看得到的欄位 |

新專案建議一開始就寫前四項，之後再補會比較辛苦。

## 7. 執行檢查

需要 Python 3.8 以上與 PyYAML。

```
python -I harness-core/spec_lint.py --repo . --specs specs --manifest law/manifest.txt
```

| 結束代碼 | 意思 |
|---|---|
| 0 | 通過 |
| 1 | 有問題，逐條列出 |
| 2 | 無法評估，例如缺少 `spec-profile.yaml`。不算通過 |

還在起草的規格放在另一個目錄，加上 `--report-only <目錄>`，就只列出問題、不擋。正式的規格不能引用草稿。

### 常見的錯誤

| 看到什麼 | 怎麼改 |
|---|---|
| 沒有任何範例涵蓋 | 補範例，或寫進 `not_covered`。確認範例的 `basis` 有寫這條規則 |
| 沒有範例是這支命令被 … 拒絕 | 每個操作各寫一個，別的操作的範例不算 |
| matrix 的值必須是字串、數字或布林 | 不要把整個 `input` 放進矩陣，改放裡面的值，或拆成兩個範例 |
| 不認得的欄位，實際是布林 | YAML 把 `on`、`yes`、`no` 當成布林，換一個名稱或加引號 |
| 時間沒有時區 | 寫成 `"2026-01-05T09:00:00+08:00"` |
| `given`、`when` 相同，結果卻不同 | 兩個範例不可能都通過，少寫了造成差別的準備步驟。變數名稱或 `save` 不同時看不出來 |

## 8. 專案要自己準備的

**執行器**：讀範例、實際操作程式並比對結果的測試程式。這裡沒有附，因為它跟著專案的技術走。最少要做到：

- 每個範例是一個測試，名稱是 `<目錄>/<範例名稱>`，做完之後還原資料。
- 用範例的時鐘，不用現在的時間。
- 被拒絕時，確認資料沒有改變、也沒有發出事件。
- 無法執行、被跳過，或一個範例都找不到，都算未通過。
- 每個回應都和 `http.yaml` 比對，狀態碼也要核對。

怎麼呼叫程式由專案決定：直接呼叫操作的類別，或經過 API 都可以。做法寫在專案自己的 `specs/README.md`。
