# 規格格式

規格寫「系統應該怎麼做」：誰能做、會被什麼擋下、成功後怎樣，並附上能執行的範例。這份說明給寫規格的人看。

- 這裡寫的是版本 2（`spec_version: 2`），新專案一律用它。版本 1 只為了舊專案保留，不再說明。
- 格式由 `spec_lint.py` 檢查。說明和程式不一致時，以程式為準，並修正這份說明。
- 完整而且檢查得過的例子：harness repo 的 `examples/library`（圖書館借書）。先看它，再查這份說明。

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

屬性、列舉、錯誤代碼、輸入的欄位這類沒有 `id` 的項目，可以不寫 `status` 與 `source`；**寫了就會核對**，指向不存在的裁決會被擋下。沒寫的不會提醒，要靠人看。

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

每個 API 成功時回應的形狀。`spec_lint.py` 檢查寫法；**實際的回應符不符合，由專案的執行器比對。**

```yaml
endpoints:
  - usecase: GetLoan
    method: GET
    path: "/loans/{loanId}"
    success:
      status: 200
      data: { bookId: id, reader: id, status: enum LoanStatus, "returnedAt?": "datetime?" }
```

### 形狀

對應表是物件，欄位以外的不能多。只有一個元素的清單是陣列，元素是每一項的形狀。其他的值是下面其中一種：

| 寫法 | 意思 |
|---|---|
| `id`、`text`、`int`、`decimal`、`boolean`、`datetime` | 型別。`id` 不能是空的；`datetime` 是帶時區的 ISO 8601 |
| `zh` | 給人看的文字，一定要有中文 |
| `object` | 任意內容的物件。代表這一塊的形狀還沒有立法，檢查會列出有幾處 |
| `enum LoanStatus` | 同目錄 `model.yaml` 的列舉 |
| `enum loan.LoanStatus` | 別的目錄的列舉。不同目錄可以有同名、值不同的列舉 |
| `literal OK` | 固定的值，後面整段就是那個值 |
| `'null'`、`'true'`、`'false'` | 一定是這個值。要加引號，不然 YAML 會當成別的東西 |
| 結尾加 `?`，例如 `"text?"` | 值可以是 null。要加引號 |
| 欄位名稱結尾加 `?`，例如 `"returnedAt?"` | 可以沒有這個欄位，或值是 null |

不認得的字是錯誤，不會當成固定的值。

### 端點

| 欄位 | 內容 |
|---|---|
| `usecase`、`method`、`path` | 對到 `usecases.yaml` 的操作。`path` 不含路徑的前綴 |
| `success.status` | 成功時的狀態碼 |
| `success.data` | 形狀。沒有輸出寫 `'null'` |
| `success.variants` | 取代 `data`：一個端點有幾種形狀時，至少兩項，每項有 `name` 與 `data` |
| `success.file` | 成功時回應是檔案。可以寫 `{ media_type: text/csv }` |
| `success.redirect: true` | 成功時轉到別的網址 |
| `transition: D-012` | 寫在 `success` 或某一種形狀：這個裁決的過渡期間，新舊形狀並存 |
| `output_names` | `data` 第一層的欄位和操作的輸出名稱不同時：`{ API 的欄位: 操作的欄位 }` |
| `output_from` | `data` 直接是清單時：它是操作的哪一個清單欄位 |
| `envelope` | 這個端點自己的回應外殼 |

`data` 第一層的欄位要和操作的輸出相同。

**一個端點只寫一份契約。** 同一個方法與完整路徑（前綴加上 `path`，路徑參數的名稱不算），在全部的 `http.yaml` 裡只能出現一次，`spec_lint.py` 會擋下。兩份契約各自的範例都會通過，寫的形狀不同也不會有人發現。別的目錄的規則要用到這個端點時，範例寫 `run: <目錄>.<操作>` 引用它，規則留在自己的目錄。

### 檔案的其他欄位

| 欄位 | 在哪裡 | 內容 |
|---|---|---|
| `envelope` | 共用層；目錄也可以有自己的 | 回應的外殼，有 `success` 與 `error` 兩個形狀。`$data` 是放 `data` 的位置；`success: $data` 表示整個回應就是輸出 |
| `base_path` | 共用層；目錄也可以有自己的 | 路徑的前綴 |
| `status_by_category` | 共用層 | 錯誤分類對到狀態碼，所以錯誤不用逐個寫 |
| `transport_codes` | 共用層 | 不屬於任何操作的錯誤，例如沒有登入：`{ code, status }` |
| `unexpected_error` | 共用層 | 沒有預期到的錯誤：`{ code, status }` |
| `error_messages` | 目錄 | 回應沒有錯誤代碼時，用訊息對回代碼：`{ 代碼: 正規表示式 }` |
| `shapes` | 目錄 | 重複使用的形狀，用 YAML 的 `&名稱`、`*名稱` 引用 |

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

**執行器**：讀範例、實際操作程式並比對結果的測試程式。

Python 的專案用 [`spec_runner.py`](spec_runner.py)（0.22.0）。讀規格、矩陣與變數、時鐘、路徑、斷言的比對、`http.yaml` 的核對、執行一個範例的流程，都在它裡面。專案只寫「接上的部分」：每個規格目錄一個類別。

| 專案要寫的 | 做什麼 |
|---|---|
| `__init__` | 準備乾淨的環境。每個範例會建立一個新的 |
| `call` | 執行一支 use case，回傳 `success(輸出)` 或 `rejected(錯誤代碼)` |
| `start_clock` | 讓程式取時間的地方讀範例的時鐘 |
| `port` | 設定外部系統的替身（規格有 `port` 步驟才要） |
| `snapshot` | 資料現在的樣子。被拒絕的操作前後要相同 |

有 API 的專案改繼承 `HttpAdapter`，只寫 `send`（送出一個請求）與 `headers_for`（操作者的身分）。端點、路徑參數、外殼、狀態碼、錯誤代碼、回應的形狀，由執行器照 `http.yaml` 核對。

兩種接法的範例在 [`examples/library/acceptance/`](../examples/library/acceptance/)：`direct.py` 直接呼叫程式，`with_api.py` 經過 API。各約四十行。

```
python harness-core/spec_runner.py --specs specs --adapters tests/acceptance/adapters.py
```

- 沒有接上的規格目錄是「無法執行」，結束碼 2，不算通過。
- 用 pytest 的專案，用 `example_cases()` 與 `run_example()`，寫法在檔頭。已知失敗的登記用 [`pytest_gate.py`](pytest_gate.py)。
- 執行器是律法。接上的部分也是：它寫錯，範例就證明不了什麼。

**執行器檢查不到的**：接上的部分和真的環境不一樣（例如替身的行為和真的外部系統不同、測試用的登入和正式的不同）。

**守護測試要自己走幾步時**（照 fixture 準備資料，再送一個規格沒有寫的請求），用 `spec_runner.Steps`：

```python
steps = spec_runner.Steps(spec, adapter)
steps.start()                     # 時鐘從 clock_start 開始，也可以給時間
steps.use("borrowed_by_ann")      # 執行 fixture；save 的值在 steps.variables
outcome = steps.execute({"run": "ReturnBook", "as": "bob", "input": {"loanId": "${loan}"}})
```

**契約工具**：有前端的專案，用 [`contract/`](contract/README.md) 由 `http.yaml` 產生前端的 TypeScript 型別，並檢查前端有沒有跟上。

其他語言還沒有現成的執行器，要自己寫。最少要做到：

- 每個範例是一個測試，名稱是 `<目錄>/<範例名稱>`，做完之後還原資料。
- 用範例的時鐘，不用現在的時間。
- 被拒絕時，確認資料沒有改變、也沒有發出事件。
- 無法執行、被跳過，或一個範例都找不到，都算未通過。
- 每個回應都和 `http.yaml` 比對，狀態碼也要核對。

## 9. API 文件（0.27.0）

呼叫 API 的人也是使用者。`apidoc.py` 把規格轉成他們讀得懂的文件，不另外手寫：手寫的文件是多一份要對照的東西。

```bash
# 1. 執行範例時錄下真的送出的請求與收到的回應
HARNESS_APIDOC_RECORD=out/recorded.json python harness-core/spec_runner.py --specs specs --adapters tests/acceptance/adapters.py
# 2. 產生 openapi.json 與網頁（index.html，每個規格目錄一頁）
python harness-core/apidoc.py --repo . --out out/api --recorded out/recorded.json --title "某某 API"
```

每個端點寫的東西，與它從哪裡來：

| 內容 | 來源 |
|---|---|
| 方法與路徑、成功的狀態碼與資料的欄位 | `http.yaml` |
| 做什麼、誰可以呼叫、輸入的欄位、會回哪些錯誤與什麼時候回 | `usecases.yaml` 的 `summary`、`actor`、`input`、`guards`、`rules` |
| 錯誤的狀態碼 | `http-common.yaml` 的 `status_by_category`、`transport_codes` |
| 列舉的值 | `model.yaml` |
| 例子、錯誤訊息的文字、路徑以外的輸入放在查詢還是內容 | 錄下來的請求與回應 |

- **錄下來的不是律法。** 它只是把範例執行時發生的事寫下來。每個「目錄、操作、結果」留一筆，範例的 `when` 優先；只留通過契約核對的；登入用的標頭只留名稱；回應太大或是檔案時不留內容。
- 沒有給 `--recorded`、或某一種結果沒有錄到時，文件照樣產生，缺的地方用紅字寫明。**哪一種錯誤沒有範例，從這裡看得出來。**
- 用 pytest 執行範例的專案，一樣設環境變數：錄製在 `spec_runner.py` 裡，結束時寫出檔案。

**還沒有規格的路由**寫在一個登記裡（一行一個「方法 路徑」），用 `--unspecified` 給它，文件最後會列出來，只有方法與路徑。這個登記建議列為 `baseline`：只能減少。

**程式的路由和規格對不對得上**：`--routes <檔案>`（同樣的寫法），或在專案的測試裡呼叫 `apidoc.check_routes(路由, apidoc.Specs(repo), 登記)`。它檢查：

| 不通過的情況 | 意思 |
|---|---|
| 程式有這條路由，規格沒有、登記也沒有 | 新的路由要有規格 |
| 登記裡的路由已經有規格，或程式已經沒有 | 要從登記刪掉 |
| 規格寫了端點，程式沒有 | 規格或程式有一邊錯了 |

路徑參數的名稱與結尾的 `/` 不算。怎麼列出程式的路由是專案的事（例如從框架的路由表）。

`--check` 只檢查、不寫檔案。產生的文件裡出現看起來是登入憑證的字串或內部的位址時，不通過。

**守不到的**：

- 錄到的例子取自範例，範例的資料要是合成的。上面那項檢查只認得兩種樣式。
- 輸入放在哪裡是照錄到的請求看的，沒有寫在規格裡，所以沒有東西保證它不變。
- 規格寫的欄位只在範例走到的回應上核對過，文件不會標出哪些欄位沒有被範例走到。
