# harness

和 AI 一起開發的流程：**先裁決，再立法，最後建構**。人決定並簽章，AI 照著寫，機器檢查。

狀態：**試行**。

| 我要 | 看哪裡 |
|---|---|
| 了解流程，或導入到自己的專案 | [說明書](handbook.md) |
| 看填好的設定頁長什麼樣子 | [範例](projects/example.md) |
| 為新專案填設定頁 | [空白範本](projects/template.md) |
| 寫規格 | [規格格式](harness-core/SPEC-FORMAT.md)、[範例：圖書館借書](examples/library/README.md) |
| 裝上律法檢查與簽章 | [harness-core](harness-core/README.md) |
| 準備簽章的金鑰，或核准一次修法 | [核准者指引](harness-core/APPROVING.md) |
| 取裁決編號、推送前檢查 | [`tools/ruling_id.py`](tools/ruling_id.py) |

## 裁決編號工具

需要 Python 3.8 以上與 git，不用安裝套件。專案要有 `law/manifest.txt`。

```
python tools/ruling_id.py next  --repo <專案的目錄> --base origin/<目標分支>
python tools/ruling_id.py check --repo <專案的目錄> --base origin/<目標分支>
```

- `next` 印出下一個沒有人用的編號。還沒合併的分支、同一份 repo 裡還沒推送的本機分支，都會算進去。
- `check` 在推送之前執行。撞號、目標分支有新的提交、負責人已經簽章，都不通過。
- 別台電腦上還沒推送的分支看不到，所以取號之後早點推送，並在推送前執行 `check`。

## 還沒放進來的

- 執行範例的執行器，要依專案的技術自己寫。
- GitLab CI 的範本。
- 給 AI 用的 skill。

## 修改

開 PR。測試：

```
pip install pyyaml
python -m unittest discover -s harness-core/tests
python -m unittest discover -s tools/tests
```
