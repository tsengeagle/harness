# 契約工具：前端的型別跟上 API 的契約

由 `http.yaml`（格式見 [SPEC-FORMAT.md](../SPEC-FORMAT.md) 第 5 節）產生前端的 TypeScript 型別，並檢查前端有沒有跟上。需要 Node 18 以上與 `js-yaml`（3.x 或 4.x）；測試另外需要 `typescript`。

## 產生型別

```
node harness-core/contract/generate.js --specs <specs 目錄> --out <前端>/src/app/contract/http-contract.generated.ts
```

產生的檔案有：每個列舉的值與型別、回應的外殼（`ApiSuccess<T>`、`ApiError`）、每個端點的 `<操作>Data`，以及端點表 `HttpContract`（鍵是「方法 路徑」，路徑包含前綴）。

| 契約的寫法 | 產生的型別 |
|---|---|
| `id`、`text`、`zh`、`datetime` | `string` |
| `int`、`decimal` | `number` |
| `object` | `Record<string, unknown>` |
| `enum 名稱`、`enum 目錄.名稱` | 列舉的型別。同名而值不同的，各自在前面加上目錄 |
| `literal OK` | `"OK"` |
| 結尾的 `?` | `T \| null` |
| 欄位名稱結尾的 `?` | 欄位可以不給：`name?: T \| null` |
| 一個端點幾種形狀 | 每種形狀一個型別，端點的型別是聯集 |
| 成功時是檔案或轉址 | 只列進端點表（`file: true`、`redirect: true`），沒有 `Data` 型別 |

對應表是封閉的：測試裡的假回應多一個欄位、少一個欄位、給了列舉以外的值，TypeScript 編譯就會失敗。

## 檢查前端有沒有跟上

```
node harness-core/contract/check.js --specs <specs 目錄> --frontend <前端的目錄> [--types <型別檔>]
```

| 檢查 | 怎麼算 | 例外登記在 |
|---|---|---|
| 落後 | 提交的型別檔，和用現行契約重新產生的不一樣 | `<前端>/contract-lag.txt` |
| 假回應的涵蓋 | 正式的程式引用了某個端點的 `Data` 型別，測試裡卻沒有這個端點的假回應 | `<前端>/contract-coverage-gaps.txt` |

兩份清單一行一項（例如 `GET /api/loans/{loanId}`），後面可以寫造成它的裁決。清單要和實際的完全相同：多了、少了都不通過。清單是律法，修法時登記，建構時只能刪。

假回應要經過這四個函式其中一個，而且端點寫成字串，檢查才認得：`contractResponse('GET /路徑', …)`、`contractData(…)`、`contractVariantResponse('GET /路徑', '形狀', …)`、`contractVariant(…)`。這四個函式由前端自己寫，讓參數的型別取自 `HttpContract`。

## 還做不到的

- 端點或目錄自己的回應外殼（`envelope`）不產生型別，只有共用層的。
- 同一個端點在兩個規格目錄各寫了一次時，端點表的型別是兩邊的聯集，並印出「注意」。哪一邊才對，要由專案決定。
- 只檢查成功的回應，不產生錯誤代碼的型別。
- 「前端呼叫了哪些端點」是看有沒有引用 `Data` 型別。沒有用型別、直接寫網址的呼叫，看不到。
