# 原則的樣板：前端的共通原則

不分頁面種類都適用的。和方向 G-11 一起看；每一種頁面各自的作法在 [page-types.md](page-types.md)。

不放視覺樣式（顏色、字級、間距、圖示、對比），那些跟著專案用的元件庫走。

出處是 2027-01-01 用工具打開看的，工具回來的是網頁的摘要。寫「沒有查證」的是打不開或沒有看到那一句。

## 怎麼用

這一份**不強制回答**。寫示意圖或規格時拿來對一遍；專案覺得哪一項要當成自己的原則，就寫成 `law/principles/P-xx`，用自己的例子，走修法。

哪一項在專案出過[漏網](../skill/escape.md)，回到 harness 提出來，可以變成新的方向。

## Nielsen 的十條

主幹是 [Nielsen 的十條可用性原則](https://www.nngroup.com/articles/ten-usability-heuristics/)。

| Nielsen 的原則 | harness 現有的方向 | 沒有對應時的建議 | 其他出處 |
|---|---|---|---|
| 1 Visibility of System Status | G-05 | | |
| 2 Match Between the System and the Real World | 沒有 | 用使用者平常講的詞，不用資料表的欄位名稱 | |
| 3 User Control and Freedom | 沒有 | 做到一半可以取消；取消之後回到原來的地方 | |
| 4 Consistency and Standards | G-03 | | |
| 5 Error Prevention | 沒有 | 不能復原的操作先確認；影響大的要多一步 | [Cloudscape 的 delete patterns](https://cloudscape.design/patterns/resource-management/delete/)：刪除先用對話框確認，後果嚴重或不能復原的要使用者輸入文字確認 |
| 6 Recognition Rather than Recall | G-12 | | |
| 7 Flexibility and Efficiency of Use | 沒有 | 不放建議，由專案決定 | |
| 8 Aesthetic and Minimalist Design | 沒有 | 屬於視覺樣式的部分不放；「用不到的資訊不放」由 G-11 各種類的「不要做」處理 | |
| 9 Help Users Recognize, Diagnose, and Recover from Errors | G-05 只管顯示在哪裡 | 錯誤訊息寫發生什麼、可以怎麼做 | GOV.UK 的 [error message](https://design-system.service.gov.uk/components/error-message/) |
| 10 Help and Documentation | 沒有 | 不放建議，由專案決定 | |

## 十條以外的兩項

| 項目 | 建議 | 出處 |
|---|---|---|
| 沒有資料、載入中、失敗 | 三種各有畫面。沒有資料時寫為什麼沒有、接下來可以做什麼。和 G-01 的「查不到就說查不到」一起看 | [Cloudscape](https://cloudscape.design/patterns/general/empty-states/)、[Carbon](https://carbondesignsystem.com/patterns/empty-states-pattern/)、[PatternFly](https://www.patternfly.org/components/empty-state/design-guidelines) 的 empty state |
| 鍵盤操作 | 能按的東西用鍵盤也按得到；看得出焦點在哪裡 | WCAG 2.2 的 [2.1.1 Keyboard](https://www.w3.org/WAI/WCAG22/Understanding/keyboard.html)（A 級）、[2.4.7 Focus Visible](https://www.w3.org/WAI/WCAG22/Understanding/focus-visible.html)（AA 級） |

## 沒有查證的出處

- Cloudscape 的 delete patterns：有「先確認」；沒有看到明確要求在對話框裡寫後果。
- PatternFly 的刪除確認：沒有看。
