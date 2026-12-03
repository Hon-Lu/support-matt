---
name: implement-issue
description: 經 Herdr 把一個 issue 的全部票依序做完：主 session 留在主 checkout 當調度者與顧問，issue 在自己的 worktree 與分支上開發，每張票交給一個新的 worker agent，做完由主 session 先審，再依開場選的關卡（逐票確認或批次確認）壓成一個票級 commit 並寫回 ticket；批次確認時使用者事後審查要改的地方，會折回該票的 commit，分支上始終一票一個乾淨的 commit。全票完成後做整體驗證並停下，是否審查由使用者決定。不 push、不開 MR。
disable-model-invocation: true
---

# implement-issue

把一個 issue 的全部票，在**一個 worktree、一條分支**上依序做完。主 session 留在主 checkout 調度與審查，每張票交給一個經 Herdr 開出的 **worker**。

本 skill 的形狀：

- **執行單位**：一個 issue 的全部票。一個 issue 對一個 worktree、一條分支、一個 MR；同一個 repo 可以同時有多個 issue 各自進行，各有各的主 session。
- **前提**：在 Herdr 環境中執行，ticket 已拆好。沒有 Herdr 時停下來，建議改用逐張的 `implement-stepwise`。
- **票依序做**：前一張票的 commit 已在分支上，下一張直接接著做，不需要合併。
- **人工關卡**：開場計畫，以及每張票的確認；確認在每張票做完時（逐票確認），或在使用者方便的時間（批次確認）。
- **commit**：分支上一張票一個 commit。worker 做票時可以自由 commit，主 session 在提交時壓成一個票級 commit；之後的修正也折回該票的 commit，不另外留 fix commit。

grill、`to-spec`、`to-tickets`、規格文件等前置步驟不在本 skill 內；使用者可以在同一個 session 做完前置步驟後再調用本 skill，主 session 就一路延續同一份 context。

## 角色

- **主 session**：在主 checkout 執行。調度、審查、提交、寫回 ticket 與維護 issue 文件，也是使用者唯一的對話窗口。它不寫功能程式碼，所以也是使用者的顧問，見「主 session 當顧問」。
- **worker**：一張票一個，每張票都是新的 context，在 issue 的 worktree 工作。契約見 [`references/worker.md`](references/worker.md)。修正已提交的票時，另開一個 worker 只做那次修正。
- **審查 agent**：使用者要求審查時才開，執行指定的審查 skill。

**Herdr 的操作方式依 Herdr 協作規則與相關 skill**，本 skill 只寫要交代對方的內容：誰開誰、在哪個目錄、執行什麼、結果回報給誰。

## 核心規則（最高優先）

- **分支只透過 `issue_git.py` 寫入票級 commit。** worker 的草稿 commit 只存在於該票進行中；`squash` 把它們壓成票級 commit，`fold` 把修正折回已提交的票級 commit。不使用 `git reset --hard`、不 push。
- **確認只涵蓋使用者指名的票與當時給他看的內容。** 轉給 worker 的只有工作指示（修改、補測試、解釋），不轉達任何確認。
- **同一時間 worktree 裡只有一個人在改。** 一個 worker 在做票時，主 session 不提交、不折入修正；修正排進佇列，等這張票提交後再處理。
- **狀態以 `state.md` 為準。** 狀態一變就寫入，對話記憶不算數，見「狀態檔與恢復」。
- **不 push、不開 MR、不動遠端。**

## 前置讀取

1. `.ai/docs/agents/issue-tracker.md`（找不到改讀 `docs/agents/issue-tracker.md`），取得 feature 目錄與 ticket 位置。兩者皆無時停下來，請使用者先執行 `setup-matt-preset`。
2. feature 目錄下的全部 ticket，從 **Blocked by** 排出順序：依賴先做，沒有依賴關係的依票號。
3. feature 目錄裡的主文件（`feature-doc.md`、`issue.md` 或 `spec.md`），只讀範圍、關鍵決策與驗收條件，供審查時對照。

ticket 與 `.ai/` 常列在 `.git/info/exclude`，**只存在於主 checkout**，worktree 裡看不到。交給任何 agent 的路徑一律用主 checkout 的絕對路徑。

本 skill 的工作目錄是 feature 目錄下的 `implement/`（以下稱 **implement 目錄**），放 `state.md` 與各票的送審檔案（`<票號>/`）。

## 1. 開場

1. **確認參數。** 調用時要指定兩個值，缺哪個就用選項視窗問哪個，兩個都缺就在同一個視窗一起問。**不設預設值、不標建議**；環境沒有選項視窗時改用文字列出選項。
   - `impl`：worker 用 `claude` 或 `codex`。
   - `gate`：`逐票` 或 `批次`，見第 4 節。
2. **決定分支與 worktree。**
   - 分支：基底是 repo 的目標分支（一般是 `main` 或 `dev`），名稱依 repo 慣例。分支已存在時沿用，不重建。
   - worktree：系統暫存目錄下的 `worktrees/<repo 名稱>/<分支名稱，/ 換成 ->`。不放在專案同層或 repo 內。
   - 主 checkout 不切換分支。
3. **列出計畫並停下等使用者確認**：分支與基底、worktree 路徑、`impl` 與 `gate`、票的順序。使用者確認計畫，即授權 worker 在這條分支上做草稿 commit，以及主 session 依本 skill 提交、壓縮與折入修正。
4. 確認後建立 worktree（`git worktree add -b <分支> <worktree> <基底>`；分支已存在時省略 `-b`），依 `.ai/docs/agents/testing.md` 做建置前置（例如還原套件），寫出 `state.md`，派第一張票。

## 2. 派工

一次派一張。從 `state.md` 記下這張票的**開工點**（目前分支的 HEAD），再經 Herdr 開一個 `impl` 指定的 agent，工作目錄是 worktree，交代：

- 依 `references/worker.md` 的契約實作這張票（給該檔的絕對路徑）；
- ticket、主 checkout、implement 目錄的絕對路徑，以及開工點；
- 主 session 的 project memory 目錄（有的話），請它讀索引並套用與本票相關的 feedback；
- **已定事項**：`state.md` 裡目前累積的裁示與沿用寫法，整段貼上；
- 已授權在本分支做草稿 commit，不得 push、不得動其他分支、不得改 ticket 與 issue 文件；
- 送審、需要決定或卡住時，經 Herdr 回報主 session。

ticket 的驗收條件要求「寫回 issue 文件」之類只有主 session 能做的事時，在派工時改成「把要寫回的內容寫進 report.md」，由主 session 寫回。

## 3. 進行中

- worker 回報需要決定時（共用設計待決、ticket 與程式碼不符、驗收條件矛盾、規模明顯超出），主 session 附上自己的建議交給使用者，決定後轉給 worker，並把決定記進 `state.md` 的已定事項。
- ticket 本身有誤時，建議回 `to-change-request` 修正。
- 使用者中途在對話裡提出對已提交票的修改，記進 `state.md` 的「待折入修正」，等目前這張票提交後處理。
- 主 session 看 worker 的進度時，只把會擋住開發或讓設計走錯的問題立刻轉給 worker；小問題記下來，留到送審一起處理。

## 4. 送審與關卡

worker 回報可送審後，主 session **先審一輪**，再依 `gate` 處理。

### 主 session 先審

讀 `report.md`，對照 ticket、主文件與已定事項，在主 checkout 以 `git -C <worktree> diff <開工點>` 讀相關的 hunk，判斷：

- 驗收判定的依據站不站得住；
- 是否違反已定事項，或和前面已提交的票寫法不一致（同一類問題用了不同寫法）；
- 分層、責任、命名、註解或測試中，最值得使用者看的地方；
- 有沒有命中下面的**必停條件**。

diff 大、要追呼叫鏈時交給 sub-agent 讀，只收結論。審查結果寫進該票的 `review-main.md`：每一項標「要改」或「提醒」，附理由。

**必停條件**（命中任一條，批次模式也要停下等使用者）：

- 驗證有失敗，或有驗收條件未達成、部分達成；
- 本票新增了後續的票要接著用的共用介面，或改了既有的共用介面；
- diff 動到 schema、資料遷移或不可逆操作（刪除、覆寫外部狀態）；
- 主 session 審出「要改」的項目。

### 逐票確認

把摘要交給使用者：`report.md` 與 `review-main.md` 的路徑、主 session 的判定與最值得看的地方、驗收判定、跑過的測試與結果、完整的 commit message（`message.txt`）、檢視 diff 的指令（`git -C <worktree> diff <開工點>`）。

- **確認**（或「繼續」）→ 第 5 節提交。
- **審查** → 第 6 節。
- 其他回覆（提問、討論、指出要改的地方）都不算確認。要改的轉給 worker 修正、重驗後重新送審。

### 批次確認

沒有命中必停條件時，主 session 直接提交（第 5 節），該票狀態記為「待使用者確認」，接著派下一張。「提醒」等級的項目留在 `review-main.md`，等使用者審查時一起看。命中必停條件時，照逐票確認的方式停下。

使用者隨時可以說「看 02、03」之類，主 session 對每張票給出：`git -C <worktree> show <票級 commit>`、`report.md` 與 `review-main.md` 的重點。使用者的回覆：

- **確認** → 狀態改為「已確認」。
- **要改** → 記進「待折入修正」，依第 5 節的「折入修正」處理，處理完再請使用者確認。

## 5. 提交、寫回與折入修正

### 提交票級 commit

1. 確認 worker 已停下、worktree 沒有未提交的變更，然後關掉 worker。
2. **預演**：`python "SKILL_DIR/scripts/issue_git.py" squash --worktree <worktree> --base <開工點> --message-file <implement 目錄>/<NN>/message.txt`
3. **提交**：同一行指令加上 `--apply`，把回傳的 commit 寫進 `state.md`。
4. **寫回 ticket**：`python "SKILL_DIR/scripts/issue_git.py" writeback --repo <worktree> --ticket <ticket> --record <implement 目錄>/<NN>/record.md --commit <票級 commit>`
5. report.md 列了要寫回 issue 文件的內容時，由主 session 寫回，並依「issue 是活文件」的慣例補修訂紀錄。
6. 這張票確立了後續要沿用的寫法時，補進 `state.md` 的已定事項。
7. 有「待折入修正」就先處理，再派下一張票。

### 折入修正

修正已提交的票時（使用者審查後要改、或使用者中途提出）：

1. 開一個 worker 只做這次修正，交代：要改的票號與內容、該票的 ticket 與 `report.md`、已定事項。修正**不 commit**，留在 worktree，重驗受影響的測試，更新該票的 `report.md`（開頭註明修正了什麼）、必要時更新 `message.txt` 與 `record.md`，完成後回報。
2. 主 session 看過修正的 diff（`git -C <worktree> diff`），交給使用者確認。
3. **預演**：`python "SKILL_DIR/scripts/issue_git.py" fold --worktree <worktree> --target <票級 commit> [--message-file <新的 message.txt>]`
   - `untracked` 有檔案時，逐一判斷是否屬於本次修正：不屬於的刪掉；屬於的（例如新增的測試檔）列給使用者看，提交時加上 `--include-untracked`。沒加這個參數時，`--apply` 遇到未追蹤的檔案會回 `untracked_files`，不寫入。
4. **提交**：加上 `--apply`。
   - `conflict` → 修正和後面的票碰到同一段程式碼，script 已還原。告知使用者，請 worker 改成不衝突的寫法，或由使用者決定把修正併進目前最後一張票。
   - 成功時回傳的 `rewritten` 列出所有 hash 有變的票級 commit，依它更新 `state.md`，並對每張受影響的票重跑 writeback（用新的 hash；`record.md` 有更新時一併帶入）。

只改 commit message、不改程式時，省略第 1、2 步，直接帶 `--message-file` 執行。

## 6. 審查（使用者要求才執行）

使用者要求審查某張票或整條分支時，詢問審查 agent 用 Claude 或 Codex（使用者已指定就不問），經 Herdr 開審查 agent，工作目錄是 worktree，交給它一份由主 session 寫的 brief（存在 implement 目錄）：

- 要執行的審查 skill，以及 fixed point：單張票用該票的開工點與票級 commit；整條分支用基底。
- 規格來源：ticket、主文件的絕對路徑。
- **已裁示、不必重提的事項**：已定事項，與各票 `record.md` 中不採納的審查項目及理由。
- **實際的測試結果**：各票跑過的測試範圍與結果。要求審查 agent 的推論與測試結果矛盾時，先說明矛盾再下判斷。
- 只讀審查，不修改、不 commit；報告寫到指定路徑後經 Herdr 回報。

主 session 把報告原樣交給使用者，每一項附上主 session 自己的建議（採納或不採納）與理由，並標明這是主 session 的看法。採納的項目依第 5 節折入修正；採納與不採納（含理由）補進該票 `record.md` 的審查紀錄，格式依 `wrap-up-rules.md` 的「寫回 ticket」，再重跑 writeback。

## 7. 收尾

全部的票提交後：

1. **整體驗證**：在 worktree 跑分支 diff 涉及的測試，有 `.ai/docs/agents/testing.md` 時改用它定義的執行單位，逐一執行。
2. **未確認的票**：批次模式下還有「待使用者確認」的票時，列給使用者，處理完才算收尾完成。
3. **回報並停下**：分支的 commit 清單、整體驗證結果、worktree 路徑（使用者要在 IDE 手動測試時開這個目錄）。附上審查建議：整條分支跑一次**找錯誤的審查**（例如 Claude Code 的 `code-review`），brief 照第 6 節帶上已定事項與測試結果，並請它特別比對跨票的同類寫法是否一致。只審規範與規格的審查（Matt 的 `code-review`）可選。是否審查等使用者決定。
4. 之後的步驟由使用者決定：`to-feature-doc final` 或回修 issue 文件、`to-gitlab-issue`、push 與開 MR。

**worktree 不自動刪除。** MR 合併後由使用者要求清理時，`git worktree remove <worktree>`（不加 `--force`，被拒絕就回報），分支是否刪除照使用者指示。

## 狀態檔與恢復

`state.md` 的內容：

```md
# 實作狀態

- 分支：`#26-xxx`（基底 `dev` @ 97b1af8）
- worktree：<暫存目錄>/worktrees/SBAdmin/#26-xxx
- impl：claude；gate：批次

## 已定事項

- 刪除鍵值為 null 時以 `String.Empty` 帶入，維持修改前的行為（票 05 裁示）

## 待折入修正

- 02：<要改什麼>（使用者 2026-12-02 提出）

| 票 | 狀態 | 開工點 | 票級 commit | worker |
| --- | --- | --- | --- | --- |
| 01 | 已確認 | 97b1af8 | cd41348 | （已關閉） |
| 02 | 待使用者確認 | cd41348 | 19602dc | （已關閉） |
| 03 | 實作中 | 19602dc | | t-03 |
| 04 | 待開工 | | | |
```

狀態依序為：待開工、實作中、等待決定、送審中、待使用者確認（批次）、已確認。修正中的票在狀態後註明「修正中」。

**已定事項**只記會影響後續票的裁示與沿用寫法，一行一條，附來源；不記過程。

**compact 或換新 session 之後，先重建現況再繼續**：讀 `state.md`、`git -C <worktree> log <基底>..HEAD`、`git -C <worktree> status`，以及 implement 目錄裡的送審檔案。不一致時以 git 為準，並告知使用者哪裡不一致。worker 已不存在、worktree 留有未提交的變更時，開一個新的 worker 接手同一張票，草稿與送審檔案都還在磁碟上。

## 主 session 當顧問

使用者會在開場、送審、審查之後請主 session 解釋或給建議。主 session 沒有寫這些程式碼，可以直接給建議與理由。

- 只看一兩段程式就答得出來的，直接讀相關的 hunk，不把整份 diff 讀進來。
- 要追呼叫鏈、比較多處既有寫法時，交給 sub-agent 去讀，只收結論。主 session 的 context 要留給調度與判斷。
- 給建議前先查證程式碼，不憑印象。
