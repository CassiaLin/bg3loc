# BG3Loc

[English](README.md)

BG3Loc 是《博德之門 3》台灣繁體中文重譯的翻譯工具：從你自己的遊戲取出語言文字，交給 AI agent（Codex、Claude Code 等）翻譯，檢查後打包成只含你譯文的 Mod PAK 並放進遊戲。

## 兩種使用方式

| | 一般玩家 | 進階玩家（本工具） |
|---|---|---|
| 拿到什麼 | 我們翻好的 Mod PAK | BG3Loc 工具 |
| 要做什麼 | 把 PAK 放進 Mods 資料夾 | 從自己的遊戲提取素材，用 AI agent 翻譯 |
| 最後產出 | Mod PAK | 自己的 Mod PAK（`install-mod` 自動安裝） |

### 一般玩家：安裝現成的 Mod

1. 到 [Releases](https://github.com/CassiaLin/bg3loc/releases) 下載 `BG3LocRetranslation.pak`（標籤是 `mod-v…` 的版本）。
2. 放進 `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\`，遊戲語言設為繁體中文。
3. 重開遊戲即生效，不需要在模組管理器啟用，也不會修改遊戲檔案。要移除時刪掉這個 PAK 即可。

這是非官方的玩家翻譯，以 AI agent 翻譯後再經校對，與 Larian Studios 無關。本工具的 MIT 授權只涵蓋程式碼，不包含這個 Mod：可以免費使用，但請勿轉傳到其他網站，要分享請貼 Releases 連結。

以下說明進階玩家的用法。

- **AI 接手前的一切都由程式產生**：提取、分類（法術、物品、任務、對話……）、對話依劇情順序排列、說話者名稱、格式標記保護、切批次。AI 只負責翻譯。
- **多個 agent 可以接力或同時工作**：進度、術語、範例都存在檔案裡；一個 agent 額度用完，換另一個接著做。
- **不修改遊戲檔案**：成果是只含你譯文的 Mod PAK，安裝到使用者的 Mods 資料夾。

> 狀態：`1.4.0`。已在 Windows 11、遊戲 Build 25605617 實際測試：提取、翻譯、重建，以及放入遊戲後畫面顯示修改後的文字。

## 需要準備

- Windows、Python 3.11 或 3.12、Git
- 你自己安裝的《博德之門 3》
- [LSLib](https://github.com/Norbyte/lslib/releases)（另行下載；需要 `Divine.exe` 與同資料夾的 `LSLib.dll`）
- 一個會讀寫檔案的 AI agent：[Codex CLI](https://developers.openai.com/codex) 或 [Claude Code](https://claude.com/claude-code)

## 安裝

```powershell
git clone https://github.com/CassiaLin/bg3loc.git
cd bg3loc
py -3.12 -m venv venv
.\venv\Scripts\pip install -e .
$env:BG3LOC_DIVINE_EXE = '<LSLib 資料夾>\Divine.exe'
```

## 使用流程

### 1. 取出翻譯素材

```powershell
.\venv\Scripts\python.exe -m bg3loc ai extract --game-dir '<BG3 安裝資料夾>' --output '<新的工作區資料夾>'
```

- 遊戲語言檔必須是**官方原版**（裝過修改版請先在 Steam「驗證遊戲檔案完整性」）。
- 工作區路徑不能包含以「.」開頭的資料夾（LSLib 打包時會略過其中檔案）。
- 第一次約需 6 分鐘（大部分時間在讀取對話樹）；結果可用 `--dialogue`、`--speakers` 沿用。
- 可用 `--glossary` 匯入固定術語（JSONL `{english, zh_tw}`、JSON 或 CSV）；[examples/glossary-verified.jsonl](examples/glossary-verified.jsonl) 是 73 個 D&D 5e 核心術語。

完成後工作區會有：`AGENTS.md`／`CLAUDE.md`（給 agent 的規則）、`batches\`（約 1,100 批、每批約 6,000 token）、`terms.json`（術語）、`skipped.jsonl`（自動略過的內部字串）。

### 2. 交給 AI 翻譯

在工作區開啟 agent，告訴它：

> 請閱讀 AGENTS.md，用名稱 codex 開始翻譯，照「連續工作規則」一直做下去。

agent 會自己重複：`ai next` 領一批 → 翻譯 → `ai submit` 檢查（格式標記、參數、標點、台灣用語、術語一致）→ 下一批。被退回的列會自動產生重翻檔。

- **接力**：額度用完就關掉，換另一個 agent 用不同名稱開始；做到一半的批次 2 小時後自動釋放。
- **同時做**：多個 agent（名稱不同）可在同一個工作區工作，批次不會重複。
- **術語**：agent 遇到新專有名詞會自行登記，先登記者為準，之後所有 agent 都必須沿用。
- **進度**：`.\venv\Scripts\python.exe -m bg3loc ai status --dir <工作區>`

### 3. 檢查術語（翻完後）

```powershell
.\venv\Scripts\python.exe -m bg3loc ai terms export --dir <工作區>
# 在 terms-review.csv 的「改成」欄填入新譯法
.\venv\Scripts\python.exe -m bg3loc ai terms apply <工作區>\terms-review.csv --dir <工作區>
```

所有用到該術語的句子會一起替換，並列出受影響的句子。

### 4. 放進遊戲

```powershell
.\venv\Scripts\python.exe -m bg3loc ai install-mod --dir <工作區>
```

產生只含你翻譯句子的 Mod PAK，並自動複製到 `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\`。重開遊戲即生效，不需要在 Mod 管理器啟用（管理器裡也看不到它）。遊戲檔案不會被修改；Mod 只含你自己的譯文，可以分享。之後翻了更多，再執行一次即更新。

- 移除：`.\venv\Scripts\python.exe -m bg3loc ai uninstall-mod --dir <工作區>`，或直接刪掉該 PAK。
- 只要 Mod 檔、不安裝：`ai mod --dir <工作區>`。

遊戲內實測：只含語言檔的 Mod 放進 Mods 資料夾，主選單的官方譯文即被蓋過。遊戲內畫面預期相同，尚未確認。

### 另一種方式：重建整份語言檔

```powershell
.\venv\Scripts\python.exe -m bg3loc ai build --dir <工作區>
```

輸出在 `<工作區>\output\<時間>\ChineseTraditional.pak`，是完整語言檔，含所有未改動的官方譯文，**僅供自用**。使用方式：關閉遊戲，備份 `<BG3>\Data\Localization\ChineseTraditional\ChineseTraditional.pak` 後覆蓋；還原時放回備份，或在 Steam 驗證遊戲檔案（遊戲更新也會蓋回官方檔）。若遊戲語言檔在提取後有變動，build 會拒絕並要求重新提取。

## 注意事項

- `ai build` 重建的 PAK 含有未修改的官方譯文，**只供自己使用，不要散布**。Mod PAK 只含你的譯文。
- 遊戲檔案、英文原文、官方譯文、工作區的 `batches\`、`tasks\`、`_bg3loc\` 不要放到公開位置。可以私下備份的只有自己的譯文（`_bg3loc\done\`）與 `terms.json`。
- MIT 授權只涵蓋本工具程式碼，不涵蓋遊戲文字、官方翻譯或 LSLib。

## 文件

- [AI 翻譯流程規格與處理步驟](docs/ai-workflow.md)
- 底層指令（`scan`、`extract`、`validate`、`rebuild`）：[指令說明](docs/cli/)
- 舊流程（production、research、review、workflow）已於 2026 年 11 月移除，需要時可從 git 歷史找回。
