# support-matt

- 套件版本：`v0.44.0`
- 更新時間：2026-12-11
- 安裝教程：[INSTALL.md](./INSTALL.md)
<!-- 版本對齊 plugins/support-matt/.claude-plugin/plugin.json 與 .codex-plugin/plugin.json，發版時三處版本與此處日期一併更新 -->

---

## 介紹

> [!NOTE]
> 目前 Plugin 僅支持 **Claude Code** 與 **Codex** 安裝

強化 [Matt Pocock 的 skills](https://github.com/mattpocock/skills)，提供更完整的落地開發工作流與規格文件生成。

本 plugin 不取代 Matt 的任何 skill，需搭配該套 skill 使用。

## 目前收錄的 skill

| Skill | 用途 |
| --- | --- |
| `setup-matt-preset` | 以個人慣例初始化 Matt skills 的 per-repo 設定：local issue tracker、產物一律放 `.ai/`，並確認該 repo 的測試情境。取代直接調用 `setup-matt-pocock-skills`。 |
| `to-feature-doc` | **自己開發時**產出貼上主 Issue 的 `feature-doc.md`，分雙模式：<br>• `brief`：拆票前跑，只寫約束（範圍、關鍵決策、驗證條件 `VC-xx`）。<br>• `final`：branch 做完跑，由既成事實組裝成以功能為主軸的文件。 |
| `to-handoff-doc` | **交給不使用 Matt 的人實作時**，在動工前一次寫出能開工的 `handoff-doc.md`，貼上主 Issue。章節骨架與 `final` 相同，另標明必須遵守的設計決策與可調整的實作方向。 |
| `implement-issue` | 取代 `implement-spec`：用子 agent 依序做完一個 issue 的全部票。issue 在自己的分支上開發，開場選用獨立的 worktree 或直接用主 checkout；主 session 負責調度與審查，以主 checkout 的路徑操作，不必在 repo 內執行。每張票交給新的 worker，做完由主 session 先審並壓成一個票級 commit，再依開場選的關卡（逐票確認或批次確認）停下或繼續；worker 保留到你確認該票，事後的修正續接給它；審查一律由主 session 另開新的 agent。全票完成後做整體驗證並停下，是否審查由你決定。開場指定 worker 與審查方各用 Claude 或 Codex。 |
| `implement-stepwise` | 沒有可用的子 agent 工具，或想逐個 commit 過目時使用：單一 session 做完整張票，每個 commit 送出前停下等你過目，收尾驗證後停在定稿前，最後壓成一個票級 commit 並寫回 ticket。**不自動跑 Matt 的雙審 skill（`code-review`）**。 |
| `to-acceptance-map` | branch 開發完畢後於**獨立 session** 盤點測試覆蓋，產出 `acceptance-map.md`。驗證基準只認規格文件的 `VC-xx`，全程唯讀。 |
| `to-change-request` | 開發中途改動的**再入點**：討論或 grill 完接這一支，一次做完 `spec.md` delta、規格文件與未完成 ticket 的修訂。 |
| `to-gitlab-issue` | 把文件發布到**使用者指定 URL** 的主 Issue：`feature-doc.md` 或 `handoff-doc.md` 替換主內文，ticket 與 `acceptance-map.md` 各留言一則，缺的部分跳過；有開發紀錄時另附 MR 內文讓使用者自行貼上。這是「GitLab 只讀」的明確例外，只能由使用者調用。 |

> `to-feature-doc` 與 `to-handoff-doc` 的選擇只看由誰實作，與改動大小無關。

> 實作以 `implement-issue` 為主線，下方流程圖都以它表示；沒有可用的子 agent 工具時，把它換成逐張執行的 `implement-stepwise`。選 worktree 時一個 issue 一個 worktree，同一個 repo 可以同時進行多個 issue；選主 checkout 時實作期間不能在主 checkout 切分支或改檔。

## 工作流

每個 repo 第一次使用前跑一次 `setup-matt-preset`。

### 完整流程

```mermaid
flowchart TD
    A["grill-me / grill-with-docs"] --> B["to-spec"]
    B --> C["to-feature-doc brief"]
    C --> E["to-tickets"]
    E --> F["implement-issue"]
    F --> G["to-feature-doc final"]
    G --> H["to-acceptance-map"]
    H --> I["to-gitlab-issue"]
```

> 建議所有票做完後，先跑一次本地 code review（不是 Matt 的雙審 skill）再進 `to-feature-doc final`，這樣修正能一起反映在文件裡，不必事後回頭改。

### 交給別人實作

```mermaid
flowchart LR
    A["grill-me / grill-with-docs"] --> B["to-spec"] --> C["to-handoff-doc"] --> D["to-gitlab-issue"] --> E["實作者開工"]
```

### 開發中途要改

```mermaid
flowchart LR
    A["討論或 grill"] --> B["to-change-request"] --> C["implement-issue"]
```

### 其他走法

本 plugin 的設計與 Matt 的工作流一致，可依需求簡化流程，例如：

Issue 已有開發文件：

```mermaid
flowchart LR
    A["grill-me / grill-with-docs"] --> B["to-spec"] --> C["to-tickets"] --> D["implement-issue"] --> E["to-gitlab-issue"]
```

需求小到一個 context window 做得完（Matt 原生的最簡流程）：

```mermaid
flowchart LR
    A["grill-me / grill-with-docs"] --> B["implement"]
```

> 本 plugin 的規劃需要落地開發紀錄，這條路不會留下 spec 與 ticket，不建議這樣省略。

## 實作規範

由四份 reference 提供（`plugins/support-matt/references/`），`implement-stepwise` 與 `implement-issue` 的 worker 依階段各讀一次：

| Reference | 內容 |
| --- | --- |
| `token-discipline.md` | 探索優先序（圖譜優先）、三條防呆、回合數成本 |
| `implementation-rules.md` | TDD 三條覆寫、程式碼與註解規範、commit 格式、邊做邊記 |
| `testing-rules.md` | 測試層級（入場規則與成本歸屬）、Test Consolidation、重跑範圍 |
| `wrap-up-rules.md` | 收尾的驗證、跨層重複檢查、驗收條件判定、定稿前停點、冷眼審查的建議條件與執行、寫回 ticket |

## 待補

後續規劃中的 skill 與流程調整尚未定案，確定後補上。
