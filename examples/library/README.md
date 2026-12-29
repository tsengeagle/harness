# 範例：圖書館借書

虛構的最小範例，示範一份規格要有哪些檔案。格式說明見 [SPEC-FORMAT.md](../../harness-core/SPEC-FORMAT.md)。

這裡只有規格，沒有程式，也沒有執行器。在這個目錄執行檢查：

```
python -I ../../harness-core/spec_lint.py --repo . --specs specs --manifest law/manifest.txt
```

| 檔案 | 看什麼 |
|---|---|
| `law/decision-log.md` | 裁決怎麼寫，規則的 `source` 指向它 |
| `specs/spec-profile.yaml` | 專案自己的角色、錯誤分類 |
| `specs/loan/model.yaml` | 狀態與轉移 |
| `specs/loan/usecases.yaml` | 誰能做、會被什麼擋下、成功後怎樣 |
| `specs/loan/examples.yaml` | 每條規則的範例 |
| `specs/loan/http.yaml` | API 的路徑與回應的形狀 |
