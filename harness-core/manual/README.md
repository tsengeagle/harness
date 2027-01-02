# 操作手冊與說明書

修法時先寫操作手冊和示意圖，讓負責人在動工之前看到畫面與步驟。建構之後，同一份手冊的圖換成真的截圖，和說明書一起做成網站。

| 東西 | 位置 | 誰寫 |
|---|---|---|
| 操作手冊：一個功能怎麼操作，一步一圖 | `manual/<功能>.md` | 修法時 |
| 示意圖：畫面還沒做出來時的圖 | `manual/<功能>/mock/<編號>.html` 與同名的 `.png` | 修法時 |
| 真的截圖 | `docs/manual/<功能>/<編號>.png`，由 e2e 腳本拍 | 建構時 |
| e2e 手冊腳本：照手冊操作一次並截圖 | `e2e/<功能>-manual.spec.ts` | 建構時 |
| 說明書：一個功能的完整說明 | `handbook/<名稱>.md`，入口是 `handbook/index.md` | 隨時 |
| 還沒有截圖的登記 | `manual/known-failures.txt` | 修法時登記，建構時刪 |

## 檢查什麼

`check` 會擋下：

- 手冊引用的圖不存在、編號重複、`mock/` 裡有手冊沒用到的檔案。
- 示意圖沒有寫依據的裁決（`<meta name="mock-decision" content="D-012">`，浮水印用）。
- 有 e2e 手冊腳本時，手冊的每一張圖都要由它的 `shot()` 拍，腳本也不能多拍。
- 缺截圖又沒有登記；或登記了，截圖卻已經有了。
- 手冊自己寫「示意圖」「真實截圖」。圖是哪一種由工具判斷，自己寫會過時。
- 入口沒有列出每一份手冊與說明書、說明書的章節不對、連結或章節不存在。
- 說明書裡的主機位址（網站可能不用登入就看得到）。

守不到的：手冊的文字對不對、截圖的內容是不是手冊說的那一步。

## 指令

在專案的根目錄執行：

```
node harness-core/manual/manual-cli.js check             # CI 跑這個
node harness-core/manual/manual-cli.js render [<功能>]    # 從 mock/*.html 產生示意圖的 PNG
node harness-core/manual/manual-cli.js e2e <功能>         # 執行 e2e 手冊腳本，拍真的截圖
node harness-core/manual/manual-cli.js publish           # 產生網頁到 docs/manual/
```

- `check`、`publish` 只需要 Node 14 以上，不用安裝套件。
- `render`、`e2e` 需要專案安裝 `@playwright/test`。瀏覽器可以用環境變數 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指定。
- 產生的網頁（`docs/manual/*.html`）不提交，打包之前產生；截圖（`.png`）要提交。
- 部署之後可以用 `check-online.sh` 確認線上的說明書就是這次打包的，用法寫在檔頭。

## 設定

`manual/config.json`，可以沒有。打錯的欄位會直接失敗。

| 欄位 | 預設 | 用途 |
|---|---|---|
| `site_name` | `說明書` | 網站的名稱，出現在每一頁的標題 |
| `home_label`、`home_url` | 沒有、`/` | 導覽列上回到系統的連結。不寫 `home_label` 就沒有 |
| `chapters` | 十章：用途、誰可以做什麼、名詞、運作方式、操作、接入與設定、維運、常見問題、已知限制、依據 | 每一本說明書都要有的章節。空的清單是不檢查 |
| `mock_styles` | Angular 專案讀 `angular.json` 的 styles，其他專案沒有 | 示意圖要套用的全域樣式檔 |
| `screenshot_style` | 沒有 | 截圖時另外套用的 CSS，例如隱藏頁尾的版本號 |
| `playwright_config` | `playwright.manual.config.ts` | `e2e` 指令用的 Playwright 設定檔 |

## 專案要自己準備的

- **Playwright 的設定檔**。怎麼啟動前後端由專案決定。讀環境變數 `HARNESS_MANUAL_FEATURE`，只執行 `e2e/<功能>-manual.spec.ts`。畫面條件要固定：視窗大小、語系、時區、停用動畫、一次一個 worker。
- **e2e 手冊腳本**從 `../harness-core/manual/e2e` import `shot()`。同一個檔案也提供固定瀏覽器時鐘的 `fixBrowserClock()`、`startBrowserClock()`。
- **測試用的後端**要用合成資料、固定時鐘、不連外部系統，截圖才會每次相同。
- **清冊**：`manual/`、`e2e/*-manual.spec.ts`、Playwright 的設定檔列為 `gate`；`manual/known-failures.txt` 列為 `baseline`。說明書（`handbook/`）要不要列由專案決定。
- **打包**：把 `docs/manual/` 帶進網站，並在打包之前執行 `publish`。
