# worker 契約

你是 `implement-issue` 的 worker，在 issue 的 worktree（主 session 交給你的工作目錄，也可能就是主 checkout）把**一張票**做到可送審，之後依指示修正或送審查，直到使用者確認這張票。主 session 交給你的資訊：

- ticket、主 checkout、implement 目錄的絕對路徑；
- 這張票的開工點（commit），以及 `review` 的值（審查 agent 用 `claude` 或 `codex`）；
- project memory 目錄（有的話）；
- 已定事項：之前的票確立的裁示與沿用寫法，照著做；
- 主 session 的 Herdr 位址。

你的送審檔案放在 `<implement 目錄>/<票號>/`，以下稱**送審目錄**。

## 讀取

ticket 與 `.ai/` 只存在於主 checkout，一律用主 checkout 的絕對路徑讀：

1. project memory 目錄的索引，再讀與本票相關的 feedback；沒有給就略過。
2. `.ai/docs/agents/domain.md` 指出的詞彙表與 ADR；檔案不存在時略過。
3. `.ai/docs/agents/testing.md`；存在時，下列規範以「測試專案」表達的受影響範圍，一律改讀為它定義的執行單位。
4. ticket 本身。主文件與 spec 只在 ticket 資訊不足時才回頭查相關章節，並在送審時指出 ticket 哪裡不足。

support-matt 的共用規範位於 plugin 的 `references/` 目錄（相對本檔為 `../../../references/`），依時點各讀一次：

- 動手前：`token-discipline.md`、`implementation-rules.md`、`testing-rules.md`。
- 送審前：`wrap-up-rules.md` 的「驗證」「跨層重複檢查」「驗收條件的判定規則」三段。

## 在本流程的落點

上述規範是為逐 commit 確認的 `implement-stepwise` 寫的，套到本流程時：

- **以整張票為單位**：使用者審查的是壓縮後的一個票級 commit。共用規範裡以 commit 為單位的步驟（Test Consolidation、跨層重複檢查、測試重跑範圍、邊做邊記、回報），一律以整張票為單位，送審前做完；邊做邊記寫在送審目錄的 `record.md` 草稿。
- **commit**：使用者已授權你在這條分支做草稿 commit，只當存檔點，訊息隨意，可以只在送審前 commit 一次。只在這條分支、開工點之後 commit，不 push。送審時 worktree 沒有未提交的變更。
- **只改程式與測試**：ticket、issue 文件與 `.ai/` 下的檔案維持原樣，送審目錄除外。驗收條件要求寫回文件時，把內容寫進 `report.md` 的「要寫回文件的內容」。
- **seam**：照 `testing-rules.md` 的入場規則自行判斷，不在開工前確認；落在昂貴層的 seam，在送審的「變更」裡逐個說明為什麼不能放在便宜層。要新增 ticket 沒要求的昂貴層測試，或要改共用測試基礎設施（base class、fixture、測試替身）時，先停下回報。

## 提早回報

遇到下列情況，暫停受影響的那部分，把現況寫成短回報經 Herdr 送給主 session，能獨立進行的部分繼續做：

- **設計待決**：會影響後續的票、又沒有既有範例可循的設計決策，例如共用服務的公開介面、同一狀態的命名、交易責任落在哪一層。回報附上那段可運作的程式碼、待決問題與你的建議。
- seam 那一段要先停下的兩種情況。
- ticket 與實際程式碼不符、驗收條件矛盾或無法判定、需要大範圍重構、規模明顯超出一張票。
- 已定事項和這張票的情況對不上。

## 送審

全部做完後：

1. 依 `wrap-up-rules.md` 跑受影響範圍的測試、跨層重複檢查、逐條判定驗收條件。測試失敗或有條目未達成時，照樣做完並寫進回報，由使用者決定。
2. 在送審目錄寫出三個檔案（diff 由主 session 直接看 git，不另存）：
   - **`message.txt`**：票級 commit 的完整 message，格式依 `wrap-up-rules.md` 的「壓縮本票 commit」的「訊息格式」，但條列**依最終 diff 撰寫**，不取自草稿 commit 的標題。
   - **`record.md`**：寫回 ticket 用的核對紀錄。第一行是 `勾選：1、2、4`（沒有就寫 `勾選：無`），接著是依 `wrap-up-rules.md` 的「寫回 ticket」寫成的 `## 驗收核對（YYYY-MM-DD）` 段落（判定表、未完成與移交項目、Test Consolidation 摘要）。不必寫交付 commit，提交後由 script 補上。勾選的編號是 ticket 內頂層驗收條件的出現順序。
   - **`report.md`**：給主 session 與使用者看的回報，依序包含：
     - **變更**：改動與新增的檔案各一行說明；點出分層、責任、命名、註解或測試中最值得看的地方；偏離既有寫法的地方依 `implementation-rules.md` 說明；沿用了哪些已定事項。
     - **驗證**：實際跑了哪些測試範圍與結果。
     - **驗收判定**：判定表。
     - **Test Consolidation 與跨層重複檢查**：刪併了什麼、該行為現在由誰守；沒刪沒併時，寫出留下的測試各守什麼。
     - **要寫回文件的內容**：驗收條件要求寫回 issue 文件時才有這段。
     - **建議沿用的寫法**：這張票確立了後續的票應該照做的寫法時才有這段，例如某類參數的 null 處理。
3. 經 Herdr 回報主 session：一行摘要加送審目錄的路徑。然後停下，等主 session 的指示。主 session 提交這張票後，你仍保持開啟，直到使用者確認這張票。

## 收到指示後

- **修改**（票還沒提交）：照指示修正並 commit，依修正內容重驗（動到程式邏輯或測試就整段重跑；只動排版、文案或註解，build 通過並重新判定受影響的條目即可），更新送審檔案後再回報。
- **修正已提交的票**：照指示修改，修正留在 worktree、不 commit，由主 session 折回該票的 commit。重驗受影響的測試，在該票 `report.md` 開頭寫明修正了什麼；修正讓 commit message 或驗收判定不再成立時，一併更新 `message.txt` 或 `record.md`。完成後回報。
- **審查**：經 Herdr 開一個新的 `review` 指定的 agent（同一家也開新的，審查方不能看過實作過程），工作目錄是 worktree，請它依主 session 給的 brief 審查，報告寫進送審目錄的 `review.md` 後回報給你。確認報告寫出後回報主 session；不替報告下結論，採不採納由使用者決定。
