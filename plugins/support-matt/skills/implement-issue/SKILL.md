---
name: implement-issue
description: 用子 agent 依序做完一個 issue 的全部票：開場選在 worktree 或主 checkout 開發，主 session 調度與先審，每張票由新的 worker 實作，分支上一票一個 commit。
disable-model-invocation: true
---

# implement-issue

把一個 issue 的全部票，在**一條分支**上依序做完（開場選在 worktree 或主 checkout），分支上一票一個 commit。

- **主 session**（你）：負責調度、先審、提交、寫回 ticket 與 issue 文件，並回答使用者的提問，見「回答提問」。不必在 repo 內執行，一律以主 checkout 的絕對路徑操作（例如 `git -C <主 checkout>`）。**主 checkout** 是 repo 原本的工作目錄：使用者有指定就用指定的，否則是你所在的 repo；選 worktree 時它維持原分支。
- **worker**：每張票開一個新的子 agent，在 issue 的 worktree 工作，契約見 [`references/worker.md`](references/worker.md)。保留到使用者確認該票，供修正時續接。
- **審查 agent**：收尾時審整條分支，或使用者要求審單張票時由你開，一律開新的，不能看過實作過程。

## 子 agent

用哪種子 agent 工具由你依目前環境與工具說明判斷，本 skill 只要求結果：

- 使用 `impl`、`review` 指定的那一家；做不到就告知使用者，不自行換家或改由自己實作。
- 能續接同一個子 agent，保留它的上下文。續接不了時，開新的接手，交代該票的 ticket、送審目錄與已定事項。
- 子 agent 的起始目錄不一定是 worktree。派工時給 worktree 的絕對路徑，請它動手前核對位置（worker 依 worker.md），不符就停下回報。不使用會另建 worktree 或工作區副本的隔離模式。
- 交代的內容要能獨立讀懂，不假設它看得到這段對話。
- 送出後等完成通知，不輪詢。它每次結束一輪就是回報，讀結果決定下一步。
- worker 與審查 agent 都由你直接開，不交給 worker 轉派。

## 核心規則

- **分支只透過 `issue_git.py` 寫入票級 commit**：`squash` 把 worker 的草稿 commit 壓成票級 commit，`fold` 把修正折回已提交的票級 commit。全程不 push、不開 MR。
- **確認只涵蓋使用者指名的票與當時給他看的內容。** 轉給 worker 的只有工作指示，不轉達確認。
- **worktree 同一時間只有一個人在改。** worker 做票時，修正排進 `state.md` 的「待折入修正」，等這張票提交後再處理。
- **狀態以 `state.md` 為準**，狀態一變就寫入，見「狀態檔」。

## 前置讀取

1. 主 checkout 下的 `.ai/docs/agents/issue-tracker.md`（找不到改讀 `docs/agents/issue-tracker.md`），取得 feature 目錄與 ticket 位置。兩者皆無時停下來，請使用者先執行 `setup-matt-preset`。
2. feature 目錄下的全部 ticket，依 **Blocked by** 排出順序：依賴先做，其餘依票號。
3. feature 目錄裡的主文件（`feature-doc.md`、`issue.md` 或 `spec.md`），讀範圍、關鍵決策與驗收條件，供先審時對照。

ticket 與 `.ai/` 常列在 `.git/info/exclude`，只存在於主 checkout；交給任何 agent 的路徑一律用主 checkout 的絕對路徑。工作目錄是 feature 目錄下的 `implement/`（以下稱 **implement 目錄**），放 `state.md` 與各票的送審目錄 `<票號>/`。

## 1. 開場

1. **確認參數。** 調用時要指定四個值，缺的用選項視窗一次問完，不設預設值、不標建議（沒有選項視窗時以文字列出）：
   - `impl`：worker 用 `claude` 或 `codex`。
   - `review`：審查 agent 用 `claude` 或 `codex`。
   - `gate`：`逐票` 或 `批次`，差別見第 3 節的關卡。
   - `workspace`：`worktree` 或 `主 checkout`。
2. **決定分支與工作目錄。** 分支的基底是 repo 的目標分支，名稱依 repo 慣例，已存在就沿用。worktree 放在系統暫存目錄下的 `worktrees/<repo 名稱>/<分支名稱，/ 換成 ->`。選「主 checkout」時不建 worktree，本 skill 的 `<worktree>` 就是主 checkout；開工前檢查主 checkout 沒有任何未提交的變更（`git -C <主 checkout> status --porcelain` 為空，含未追蹤檔案），且 feature 目錄已被 git 忽略（`git -C <主 checkout> check-ignore -q <feature 目錄>`），任一不符就停下告知使用者。
3. **列出計畫並停下**：主 checkout、分支與基底、`workspace`（選 worktree 時附 worktree 路徑，選主 checkout 時寫明：實作期間使用者不能在主 checkout 切分支或改檔）、`impl`、`review` 與 `gate`、票的順序，以及收尾會用 `review` 審整條分支。使用者確認計畫，即授權 worker 在這條分支做草稿 commit，以及主 session 依本 skill 壓縮與折入修正。
4. 確認後建立工作目錄：選 worktree 時 `git -C <主 checkout> worktree add [-b <分支>] <worktree> <基底或分支>`；選主 checkout 時 `git -C <主 checkout> switch [-c] <分支> [<基底>]`。之後依 `.ai/docs/agents/testing.md` 做建置前置（例如還原套件），寫出 `state.md`，派第一張票。

## 2. 派工與進行中

一次派一張。把目前分支的 HEAD 記進 `state.md` 當這張票的**開工點**，開一個 `impl` 指定的 worker，交代：

- 依 `references/worker.md`（給絕對路徑）實作這張票；
- worktree、ticket、主 checkout、implement 目錄的絕對路徑，以及分支與開工點；
- 主 session 的 project memory 目錄（有的話）；
- `state.md` 的**已定事項**，整段貼上；
- 使用者已授權在本分支做草稿 commit；
- 送審、需要決定或卡住時，結束這一輪並回報。

進行中：

- worker 回報需要決定時，附上你的建議交給使用者，決定後轉給 worker，並記進已定事項。ticket 本身有誤時，建議回 `to-change-request`。
- 你在 worker 進行中發現會擋住開發或讓設計走錯的問題，能中途傳訊就立刻轉給它；其餘記下來，留到先審一起處理。
- 使用者中途提出對已提交票的修改，記進「待折入修正」。

## 3. 先審、提交與關卡

使用者審查的單位是**一張票一個 commit**，所以先審過就提交，再依 `gate` 決定停不停。

1. **先審。** 讀 `report.md` 與 `record.md`，對照 ticket、主文件與已定事項，以 `git -C <worktree> diff <開工點>` 讀相關的 hunk，判斷：驗收判定的依據站不站得住、有沒有違反已定事項或和前面的票寫法不一致、「實作決定」合不合理、哪裡最值得使用者看。要改的轉回 worker，修正、重驗後再送審；其餘連同理由寫進送審目錄的 `review-main.md`。
2. **提交。** worktree 沒有未提交的變更後執行：
   - `python "SKILL_DIR/scripts/issue_git.py" squash --worktree <worktree> --base <開工點> --message-file <送審目錄>/message.txt`，預演沒問題再加 `--apply`，把回傳的 commit 寫進 `state.md`；
   - `python "SKILL_DIR/scripts/issue_git.py" writeback --ticket <ticket> --record <送審目錄>/record.md`；
   - `report.md` 有「要寫回文件的內容」就寫回 issue 文件並補修訂紀錄，有「建議沿用的寫法」就補進已定事項，來源註明是 worker 建議。
3. **關卡。** `逐票` 每張都停下；`批次` 只在命中下列條件時停下，其餘記為「待使用者確認」並繼續：
   - 驗證有失敗，或有驗收條件未達成、部分達成；
   - 新增後續的票要接著用的共用介面，或改了既有的共用介面；
   - 動到 schema、資料遷移或不可逆操作（刪除、覆寫外部狀態）。
4. **繼續。** 先處理「待折入修正」，再派下一張；`逐票` 等使用者確認後才派。

停下時，或使用者要看某幾張票時，每張給出：`git -C <worktree> show <票級 commit>`、`review-main.md` 的重點、驗收判定、「實作決定」、跑過的測試與結果。diff 動到權限、交易邊界、併發、資料遷移或不可逆操作時，主動建議先單獨審查這張票。使用者回覆**確認**就記為「已確認」，該票的 worker 不再續接；**要改**就依第 4 節折入修正，處理完再請他確認；**審查**就依第 5 節。

## 4. 折入修正

1. 續接該票的 worker；續接不了時，開一個新的 worker 只做這次修正，交代該票的 ticket 與送審目錄、已定事項。請它依 worker.md 的「修正已提交的票」執行，並說明要改的內容。
2. 讀修正的 diff（`git -C <worktree> diff`），交給使用者確認。只改 commit message 時跳過第 1、2 步。
3. `python "SKILL_DIR/scripts/issue_git.py" fold --worktree <worktree> --target <票級 commit> [--message-file <送審目錄>/message.txt]` 預演：
   - `untracked` 有檔案時逐一判斷：不屬於這次修正的刪掉；屬於的列給使用者看，提交時加 `--include-untracked`。
4. 加 `--apply` 提交：
   - `conflict`：修正和後面的票碰到同一段程式碼，script 已還原。告知使用者，由他決定改寫法，或把修正併進最後一張票。
   - `folded`：依 `rewritten` 更新 `state.md` 裡 hash 有變的票級 commit；`record.md` 有更新時，對該票重跑 writeback。

## 5. 審查

收尾時固定審整條分支；單張票在使用者要求時才審。

先寫一份 brief：單張票存在該票的送審目錄，整條分支存在 implement 目錄。

- 要執行的審查 skill 與 fixed point：單張票用開工點到票級 commit，整條分支用基底；
- 規格來源：ticket 與主文件的絕對路徑；
- **已裁示的事項**：已定事項中由使用者裁示的，以及各票 `record.md` 中不採納的審查項目與理由，請它不要重提；
- **要質疑的事項**：各票「驗收核對」是實作者的自評，不是證據；「實作決定」未經使用者裁示，照樣要審；
- **實際的測試結果**：各票跑過的範圍與結果；它的推論與測試結果矛盾時，請它先說明矛盾再下判斷；
- 只讀審查；報告寫到指定路徑後回報：單張票是該票送審目錄的 `review.md`，整條分支是 implement 目錄的 `review.md`。

開一個新的 `review` 指定的 agent，交給它 brief 與 worktree 的絕對路徑。

把報告原樣交給使用者，每一項附上你的建議（採納或不採納）與理由，並標明是主 session 的看法。採納的依第 4 節折入；採納與不採納的理由補進該票 `record.md` 的審查紀錄（格式依 `references/wrap-up-rules.md` 的「寫回 ticket」；審整條分支時，寫進該項所屬的票），再重跑 writeback。

## 6. 收尾

全部的票提交後：

1. **整體驗證**：在 worktree 跑分支 diff 涉及的測試，有 `testing.md` 時依它定義的執行單位逐一執行。
2. **審查整條分支**：依第 5 節做一次**找錯誤的審查**（例如 Claude Code 的 `code-review`），並請它比對跨票的同類寫法是否一致。使用者說要自己審，或只有一張票且已單獨審過時略過。有採納的修正，折入後重跑受影響的測試。
3. **確認狀態**：還有「待使用者確認」的票時列給使用者，全部確認才算收尾完成。
4. **回報並停下**：commit 清單、整體驗證與審查結果、worktree 路徑（手動測試時用 IDE 開這個目錄）。之後可接 `to-feature-doc final` 或回修 issue 文件、`to-gitlab-issue`，push 與開 MR 由使用者處理。

選 worktree 時，使用者要求清理才執行 `git -C <主 checkout> worktree remove <worktree>`（被拒絕就回報）；選主 checkout 時不執行。分支照使用者指示處理。

## 狀態檔

```md
# 實作狀態

- 分支：`#12-xxx`（基底 `dev` @ a1b2c3d）
- worktree：<暫存目錄>/worktrees/<repo>/#12-xxx
- 主 checkout：C:/code/<repo>
- impl：claude；review：codex；gate：批次；workspace：worktree

## 已定事項

- 金額欄位一律以 decimal 參數傳入（票 02）

## 待折入修正

- 02：<要改什麼>（使用者 YYYY-MM-DD 提出）

| 票 | 狀態 | 開工點 | 票級 commit | worker |
| --- | --- | --- | --- | --- |
| 01 | 已確認 | a1b2c3d | d4e5f6a | （已結束） |
| 02 | 待使用者確認 | d4e5f6a | b7c8d9e | <續接用的 ID> |
| 03 | 實作中 | b7c8d9e | | <續接用的 ID> |
```

- 狀態：待開工、實作中、等待決定、先審中、待使用者確認、已確認；修正中的票在後面註明「修正中」。
- **已定事項**：會影響後續票的裁示與沿用寫法，一行一條，附來源。

**compact 或換新 session 後先重建現況**：讀 `state.md`、`git -C <worktree> log <基底>..HEAD`、`git -C <worktree> status` 與送審目錄。不一致時以 git 為準並告知使用者。worker 續接不了、worktree 留有未提交的變更時，開新的 worker 接手同一張票。

## 回答提問

使用者在開場、先審、審查之後請你解釋或給建議時，你沒有寫這些程式碼，可以直接給建議與理由，給之前先查證程式碼。一兩段程式答得出來的直接讀相關的 hunk；要追呼叫鏈、比較多處寫法時交給 sub-agent，只收結論，把 context 留給調度與判斷。
