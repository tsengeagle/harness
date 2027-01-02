# 範例：圖書館借書

虛構的最小範例，示範一份規格要有哪些檔案。格式說明見 [SPEC-FORMAT.md](../../harness-core/SPEC-FORMAT.md)。

有規格、一個小程式，以及把兩者接起來的部分。在這個目錄執行：

```
python -I ../../harness-core/spec_lint.py --repo . --specs specs --manifest law/manifest.txt     # 規格的格式
python ../../harness-core/spec_runner.py --specs specs --adapters acceptance/direct.py            # 執行範例：直接呼叫程式
python ../../harness-core/spec_runner.py --specs specs --adapters acceptance/with_api.py          # 執行範例：經過 API（需要 Flask）
```

兩種接法執行的是同一份範例，9 個都要通過。把 `app/loans.py` 的任何一個判斷改壞，就會有範例變紅。

| 檔案 | 看什麼 |
|---|---|
| `law/decision-log.md` | 裁決怎麼寫，規則的 `source` 指向它 |
| `law/amendments/` | 修法紀錄怎麼寫。實際的專案還會有負責人的核准檔 |
| `specs/spec-profile.yaml` | 專案自己的角色、錯誤分類 |
| `specs/loan/model.yaml` | 狀態與轉移 |
| `specs/loan/usecases.yaml` | 誰能做、會被什麼擋下、成功後怎樣 |
| `specs/loan/examples.yaml` | 每條規則的範例 |
| `specs/loan/http.yaml` | API 的路徑與回應的形狀 |
| `app/loans.py` | 程式。每個判斷旁邊寫著對應的規則編號 |
| `app/web.py` | 同一個程式的 API |
| `acceptance/direct.py` | 最小的接法：直接呼叫程式，約四十行 |
| `acceptance/with_api.py` | 有 API 的接法：只寫怎麼送請求與操作者的身分 |
