# AI 翻譯流程規格

原則：AI 接手翻譯前的所有素材，都由程式從使用者自己的遊戲檔案確定性地產生，不使用 AI；直到開始翻譯才交給 AI agent。

## 目標

跑一次程式取出素材，交給 AI agent（Codex、Claude Code 等）翻譯，再檢查、打包成只含譯文的 Mod PAK。素材是給 AI 看的精簡格式，充分利用 token。全部由 AI 翻譯，包含 agent 之間的分工與接力（批次領取、時效、術語先登記先贏）。

## 1. 預設不給官方繁中

AI 素材只含英文、術語與上下文，不含官方繁中（約佔 41% token，而且容易造成錨定）。

## 2. 上下文以排序代替重複

- 依類別分檔（法術、物品、狀態、UI、任務、對話、Bark……），類別寫在檔頭。
- 同一實體（名稱／說明／提示）相鄰排列。
- 對話依對話樹順序排列；說話者 `sp` 只在換人時出現；分支以 `after` 指向前一列 id。

## 3. 重複原文

- 名稱、UI、物品、法術等短字串：相同英文只送一次，譯文自動套用到所有 UID，標 `n`（套用數）。
- 對話、Bark、說明文字：不合併，留在原位置。

## 4. 格式標記

- `<i>` `<b>` `<br>` `<hl>` 與 `[1]` 參數原樣保留。
- `<LSTag …>` 以 `<t1>…</t1>` 短代號表示，回填時還原原始完整標籤；Tooltip 鍵對應術語表。
- 回填自動檢查標籤種類／數量／巢狀與參數；錯誤列另出重翻檔。

## 5. 排除範圍

- 明確的內部字串自動排除並輸出略過清單：配音標籤（`…<br>var N`）、程式 ID（`A_B_C`）、`%%%` 佔位文字。
- 官方繁中沒有譯文的句子獨立成一類（`new`），排在最後。

## 6. 批次與回填格式

- 依 token 切檔，預設每批約 6,000 輸入 token；同一實體或對話不跨檔。
- 檔頭只列本批用到的術語與 2–3 句同類別範例。

```json
{"batch":"spell-0001","cat":"spell","terms":{"Advantage":"優勢"},"examples":[{"en":"…","zh":"…"}]}
{"id":1,"en":"Fireball","n":3}
{"id":2,"en":"Hurl a bright flame … <t1>Dexterity Saving Throw</t1> …"}
```

- 回填每行 `{"id":1,"zh":"火球術"}`；選填 `"q":"疑問"`、`"term":{"英文":"譯名"}`、`"noterm":["英文"]`。
- 未回傳的列視為未翻。

## 7. Agent 流程

- 工作區的 `AGENTS.md`：規則、風格、標記、回填格式；另附 `CLAUDE.md` 指向同一份。規則更新後以 `bg3loc ai docs --dir <工作區>` 重寫，不影響進度。
- 指令：
  - `bg3loc ai next --agent <名稱>`：領取下一批，回傳路徑（JSON）。
  - `bg3loc ai submit <回填檔>`：立即檢查，回傳通過數與錯誤 id／原因。
  - `bg3loc ai status`：進度統計（含 agent 標記 `q` 的句數 `flagged`）。
- 循環：next → 翻譯 → submit → 只重翻錯誤列 → next。

## 8. 接力與風格一致

- 進度存在檔案，不依賴 agent 記憶；任何 agent 跑 `next` 即可接續。
- 一致性：同一份 `AGENTS.md`、術語強制檢查、批次範例句、自動檢查（全形標點、「……」、台灣用語禁用詞）。
- 每句記錄 `by`（翻譯的 agent）。

## 9. 術語：先登記先贏

- agent 遇到新術語自行決定，以 `term` 登記，立即生效；後續所有 agent 強制沿用。
- 同時登記不同譯法：先登記者為準，後者該列退回重翻。
- `--glossary` 匯入的術語為鎖定術語，一律強制。
- **長術語包含短術語**：只有至少一處**不在**更長已登記術語之內時才要求短術語（例如「Crown of Karsus」裡的 Crown 不另外要求「王冠」）。檔頭清單、回填檢查、使用次數與 `terms apply` 都用同一規則。
- **一般單字只當提示**：統計工作區英文原文中每個字小寫出現次數（`lower`）與非句首大寫次數（`capmid`），存在 `_bg3loc/word-freq.json`。單字術語若 `lower ≥ 5` 且 `lower > capmid`，視為一般單字（例如 Light、Help），列在檔頭的 `hint`，不強制。
- **一詞多義**：術語可加 `alt` 列出同一英文詞其他意思的譯法：`"Bane": {"zh": "災禍術", "alt": ["班恩"]}`。譯文含 `zh` 或任一 `alt` 就通過；檔頭顯示為「災禍術／班恩」，agent 依句意擇一。
- 其他例外（例如一般英文用法）以該列的 `noterm` 標記。

## 10. 多 agent 同資料夾協作

- `next` 以領取（claim）發放批次，附時效（預設 2 小時），逾時自動釋放。
- 以檔案原子操作實作，不需資料庫或伺服器。

## 11. 長時間連續工作

- `AGENTS.md` 的「連續工作規則」：submit 通過後不回報、不總結，直接執行回傳的 `then` 指令；只有 `done`、`wait` 連續 3 次或同批連續 3 次失敗才停；譯文只寫進檔案，不貼到對話。
- 指令輸出是單行 JSON，減少每批佔用的對話空間；所有狀態都在檔案中，可在任兩批之間清理對話。
- 支援子代理的工具可由主代理只做 `next` 派工，每批交給新的子代理翻譯並 submit。
- 建議以 venv 中 `python.exe -m bg3loc` 的完整路徑執行（正斜線），不用 pip 產生的 `bg3loc.exe`：該啟動器未簽章，可能被 Windows 應用程式控制封鎖。

---

# 處理流程（可重現）

以下每一步都由 `bg3loc ai extract` 自動執行；括號內是可單獨重跑或沿用快取的方式。程式碼位於 `src/bg3loc/ai/`。

## 前置

- Windows、Python 3.11/3.12、`pip install` 本 repo。
- 另行取得 LSLib（Divine.exe 與同目錄的 LSLib.dll），設定 `BG3LOC_DIVINE_EXE`。
- 對話樹批次轉換會使用 PowerShell 7（`pwsh`）與 LSLib.dll；沒有時改為逐檔轉換（較慢）。
- **遊戲語言檔必須是官方原版**。`build` 前會比對提取當下語言檔的 SHA256；若已安裝修改過的 PAK，請先還原或在 Steam 驗證檔案完整性。

## 步驟

| # | 步驟 | 程式 | 輸入 | 輸出（工作區 `_bg3loc/work/`） | 實測時間 |
|---|---|---|---|---|---|
| 1 | 掃描遊戲 | `scanner.build_manifest` | 遊戲目錄 | `scan-manifest.json` | 數秒 |
| 2 | 提取語言檔 | `extractor.run_extract` | English、ChineseTraditional PAK | `extract/`（normalized、aligned） | 約 30 秒 |
| 3 | 建立驗證基準 | `builder.run_build`（basic、jsonl） | 步驟 2 | `build/`（供 build 階段驗證用） | 數秒 |
| 4 | 遊戲資料分類 | `ai.classify`（一個 LSLib 行程讀出文字檔，不做格式轉換） | `Public/*/Stats/Generated/Data/*.txt`、`Story/Journal/**/*.lsx`、`GUI/**/*.xaml`、`Public/*/CharacterCreation{,Presets}/*.lsx` | 記憶體（每句的類別、分組、名稱/描述） | 約 18 秒 |
| 5 | 對話樹 | `research.dialogue_export` | `Story/DialogsBinary/**/*.lsf`、`Story/Dialogs/**/*.lsj` | `dialogue/dialogue-{node,occurrence,edge}.jsonl` | 約 3 分鐘（`--dialogue <資料夾>` 沿用） |
| 6 | 說話者名稱 | `ai.speakers` | `Mods/*/{Levels,Globals}/*/Characters/_merged.lsf`、`Public/*/RootTemplates/_merged.lsf`、`Public/*/Origins/Origins.lsx` | `speakers/speaker-names.json` | 約 40 秒（`--speakers <json>` 沿用） |
| 7 | 建立翻譯單位 | `ai.units` | 步驟 2、4、5、6 | 記憶體 | 數秒 |
| 8 | 切批次、寫工作區 | `ai.workspace.create` | 步驟 7 | `batches/`、`AGENTS.md`、`CLAUDE.md`、`terms.json`、`skipped.jsonl` | 數秒 |

完整首次提取約 6 分鐘。

### 步驟 4：分類

直接讀數值、任務日誌、介面、創角外觀四類文字檔；戰鬥喊話（bark）由步驟 5 的對話匯出判定。

**創角外觀選項**：語言檔依 uid 排序，看不出一個短字串是髮型、刺青還是物品名；遊戲的創角資料檔有這個資訊。`CharacterCreationAppearanceVisuals`、`CharacterCreationSharedVisuals`、`CharacterCreationAppearanceMaterials`、`CharacterCreationAccessorySets` 與 `CharacterCreationPresets/` 的眼睛、頭髮、膚色清單，每個選項節點都有 `DisplayName`（語言 handle，等於 ContentUid）和 `SlotName`（Hair、Beard、Horns、DragonbornChin／Jaw／Top、Tail、Head、Piercing、Private Parts）或 `MaterialType`（Tattoo、Makeup、Scar、Passive 等）。工具依此把每個選項名歸到 `appearance` 類別，分組是 slot。這些選項名照字面翻很容易翻錯（Cap 翻成船長、Gorgon 翻成怪物），譯法見[介面與遊戲機制字串](UI_STRINGS.md)第二節。

### 步驟 6：說話者名稱的規則

1. 對話節點的 `speakerlist` 以角色 UUID 指向說話者。
2. 從角色資料檔收集每個物件的 `MapKey`（或 `GlobalTemplate`）、`DisplayName` 語言 handle、`TemplateName` 父範本。
3. 沿父範本鏈找到第一個有 `DisplayName` 的物件，以英文語言檔取得名字（名字維持英文，由 agent 翻譯並登記為術語）。
4. 玩家：不寫死 UUID。沒有名字、出現 ≥1000 個節點且過半是玩家選項／擲骰（TagQuestion、ActiveRoll、PassiveRoll）的 UUID 視為玩家。
5. 標籤優先序：玩家選項 → 玩家 → 英文名字 → 旁白（slot -666）→ `角色N`。

### 步驟 7：翻譯單位的規則

- 排除：配音標籤、程式 ID、`%%%` 佔位文字，列入 `skipped.jsonl`。
- 分類：對話樹（說話者、分支）＞ Bark ＞ 創角外觀、任務 ＞ Stats（依 `entryType` 分法術／被動／狀態／物品）＞ UI；其餘依長度分「短字串／內文」。官方繁中沒有譯文者歸「new」，排最後。
- 合併：UI、短字串與 Stats 名稱欄位的相同英文只送一次（`n` 表示套用數）。創角外觀選項另外合併，不跟其他用途共用譯文：名叫 Bardic Inspiration 的髮型，不會套用被動能力「吟遊靈感」的譯名。
- 創角外觀選項：批次的列帶 `slot`（髮型、鬍型、角、刺青、膚色等，換類別時才出現），檔頭帶 `note` 提醒，AGENTS.md 有「創角外觀選項」一節寫翻譯規則。
- 排序：類別順序 ui → appearance → spell → passive → status → item → stats → quest → dialogue → bark → short → text → new；Stats 依實體、名稱在前；對話依對話樹深度優先（子節點索引順序）。
- 標記：`<LSTag …>` 換成 `<tN>`，其他標記原樣保留。

### 規模（Build 25605617）

| 項目 | 數值 |
|---|---|
| 英文句數 | 232,878 |
| 略過內部字串 | 1,955 |
| 翻譯單位 | 218,313 列，涵蓋 230,923 句 |
| 批次 | 1,139（每批約 6,000 token） |
| 輸入 token 估計 | 約 520 萬 |

```powershell
$env:BG3LOC_DIVINE_EXE = '<LSLib>\Divine.exe'
bg3loc ai extract --game-dir '<BG3>' --output '<新工作區>' --speakers auto
```

### 注意

- LSLib 打包會略過以「.」開頭的資料夾中的檔案，所以工作區內部資料夾叫 `_bg3loc/`，`ai extract`、`ai build` 會拒絕含「.」開頭資料夾的路徑。
- 工作區的 `workspace.json` 與 `_bg3loc/work/` 內的清單存的是絕對路徑；搬移或改名工作區資料夾後，`build` 會找不到素材。

## 翻譯完成後

### 校對後修改：`ai revise`

`ai revise FILE --dir <工作區> --agent <名稱> [--note 原因]`：FILE 每行 `{"batch","id","zh","before"?,"noterm"?,"resolve"?,"uid"?}`。

- 每列做與 submit 相同的標記、標點與術語檢查；有 `before` 時必須與目前譯文相同（防止覆蓋別人剛改的）。任何一列有錯就整個檔都不套用。
- 通過後原 `by` 保留，另記 `revised: {by, at, note}`，前後對照寫到 `<工作區>/reports/revised-<時間>.jsonl`。
- `"resolve": true` 清除該列的 `q` 標記，原本的說明移到 `qResolved` 保留。
- 同一段英文在不同地方意思不同時（例如 Strength 同時是屬性「力量」和拍照模式的「強度」），用 `"uid": {"<ContentUid>": "譯文"}` 讓這一列的部分 uid 改用另一段譯文，其他 uid 照用 `zh`。只能指定這一列自己的 uid，且不能全部都指定（那樣直接改 `zh`）；這些譯文只檢查標記，不檢查術語。再送一次 `uid` 會整個取代舊的設定，`{}` 清除；沒寫 `uid` 則保留原設定。改版沿用時，已經不在這一列的 uid 會被丟掉。
- 改譯名時先改 `terms.json`（或用 `ai terms apply`），否則舊譯法會被術語檢查擋下。

### 依類別校對創角外觀：`ai appearance`

`ai appearance --dir <工作區> [--output FILE]`：重新從遊戲讀取創角資料檔（唯讀），把工作區裡所有外觀選項名依類別列出，寫到 `<工作區>/review/appearance.jsonl`（每行 `{"slot","batch","id","en","zh","uids"?,"mixed"?}`，同一類依英文排序）。舊的工作區（在這個分類加入之前提取的）也能用。

- 整批看一次：讀起來像不像這類選項、同一系列的格式是否一致（顏色、左右、編號）。
- 要修改時照 `ai revise` 的格式寫 `batch`、`id`、`zh`。
- `mixed`：這個翻譯單位還套用到不是外觀選項的 uid（例如同名的被動能力）；列上的 `uids` 就是屬於外觀選項的那幾個，用 revise 的 `uid` 覆寫只改它們。
- 輸出含遊戲文字，只供自己校對，不要公開。

### 物品名對照說明與書本內容：`ai items`

`ai items --dir <工作區> [--output FILE] [--mismatch-only]`：從遊戲讀取物品模板（`Public/*/RootTemplates/_merged.lsf`）、關卡裡放置的物品（`Mods/*/Levels/*/Items/_merged.lsf`）和書本內文表（檔名含 book 的 `Localization/*.lsf`），全部唯讀。

- 每個物品節點有 `DisplayName`（名稱）和 `Description`（說明）兩個語言 handle；可閱讀的物品另有 `BookId`，對到書本內文表裡的一篇內文（`TranslatedStringKey` 的 `UUID` → `Content`）。節點沒寫的欄位沿用 `ParentTemplateId` 指向的上層模板。
- 工具依此把工作區裡每個物品名和它的說明、內文並列，寫到 `<工作區>/review/items.jsonl`，每行 `{"batch","id","en","zh","items":[{"names","desc"?,"book"?}],"titleMismatch"?}`：
  - `names`：用到這個名稱的物品內部名稱（例如 `BOOK_...`），方便辨認是書、武器還是雜物。
  - `desc`：說明的 `batch`、`id`、`en`、`zh`。
  - `book`：內文的 `batch`、`id`，開頭 200 字的 `en`、`zh`；內文以粗體標題開頭時另列 `title`（`en`、`zh`）。
  - 同一個名稱對到好幾組不同的說明或內文時，`items` 每組列一項。
- `titleMismatch`：內文的粗體標題和物品名英文相同，兩邊譯文卻不同。`--mismatch-only` 只輸出這些列。
- 校對方式：照說明和內文判斷名稱的意思（見[介面與遊戲機制字串](UI_STRINGS.md)第四節）；要修改時照 `ai revise` 的格式寫。同一個名稱用在不同東西上時，用 revise 的 `uid` 覆寫分開。
- 輸出含遊戲文字，只供自己校對，不要公開。

### 重建語言檔：`ai build`

驗證全部已接受的譯文並重建完整語言 PAK（含未改動的官方譯文，**僅供自用**）。若遊戲語言檔在提取後有變動，會以 SOURCE_CHANGED 拒絕。

### Mod PAK：`ai mod`、`ai install-mod`

- `bg3loc ai mod --dir <工作區> [--name <顯示名稱>] [--folder <英數資料夾名>] [--author <作者>]`：PAK 只含 `Localization/<Target>/<folder>.loca`（只有本工作區已通過的譯文）與 `Mods/<Folder>/meta.lsx`。
- 語言檔用獨立檔名，不與官方語言檔同名，不會取代整份官方語言檔。
- 模組 UUID 在第一次建立時產生並存入工作區，之後重建沿用；版本 `1.0.0.N`，每次成功打包遞增；打包失敗不會用掉版本號。
- `ai install-mod --dir <工作區>`：產生 Mod PAK，複製到 `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods`（先寫暫存檔、核對 SHA-256，再原子替換），把安裝位置與雜湊記進工作區。再次執行即更新同一個檔。可用 `--mods-dir` 或 `BG3LOC_MODS_DIR` 指定資料夾。
- `uninstall-mod`：刪除工作區記錄的那個檔；若檔案已被替換（雜湊不符）則拒絕，`--force` 才刪。
- 實測：只含語言檔的 Mod PAK 放進 `Mods\` 就會覆蓋官方同 UID 的句子，重開遊戲即生效，不需要在 Mod 管理器啟用，也不修改遊戲安裝資料夾或 `modsettings.lsx`。Mod 管理器的清單看不到這種 Mod；移除方式是刪掉 PAK。

## 遊戲改版：沿用舊譯文

`ai extract --output <新工作區> --carry-from <舊工作區>`：先照常從新版遊戲建立工作區，再逐列比對舊工作區：

1. 同一個 uid、英文沒變 → 沿用舊譯文（`sameUid`）。
2. uid 不同但英文一字不差 → 沿用（`sameText`）。
3. uid 還在但英文改了 → 留待翻譯，任務檔附上 `prev`（舊英文＋舊譯文），AGENTS.md 說明「照新的 en 翻譯，沒變的部分沿用舊用字」（`changed`）。
4. 舊版沒有的句子 → 一般待翻譯（`new`）。舊版有、新版已刪除的句子只計數（`removed`）。

沿用的列保留原本的 `by`／`at`／`revised`，另記 `carried: {from, at, match}`；`terms.json` 整份沿用（`--glossary` 鎖定的術語優先）；舊工作區的 Mod 識別碼也一起沿用，下次 `install-mod` 會升級原本的 Mod。報告寫在 `<新工作區>/reports/carried-<時間>.json`。

## 資料與散布規則

不是法律意見；目的是不散布 Larian 的著作。

| 內容 | 公開 repo / Release | 私有 repo | 本機 |
|---|---|---|---|
| 工具程式碼、文件、合成測試資料 | 可以 | 可以 | 可以 |
| 遊戲 PAK、語言檔、英文原文、官方譯文（含 `batches/`、`tasks/`、`_bg3loc/units/`、`_bg3loc/work/`） | 不可以 | 不放 | 是 |
| 整份重建的語言 PAK | 不可以 | 不放 | 是 |
| 只含譯文的 Mod PAK（`ai mod`／`install-mod` 產生） | 可以（Release 附檔） | 可以 | 是 |
| 自己的譯文與術語（`_bg3loc/done/`、`terms.json`） | 不放 | 可以備份 | 是 |

## 測試與 CI

- 單元測試：`tests/test_ai_workspace.py`（標記編碼、分類、對話排序、說話者、批次、領取、術語、退回重翻、revise、改版沿用、Mod PAK）。
- 整合測試：`tests/test_ai_pipeline_e2e.py` 以合成遊戲（zip 模擬 PAK、XML 模擬 LOCA）只替換 archive backend，實際走 scan → extract → 工作區 → next/submit → build → mod；並測試提取後遊戲語言檔變動時 build 會拒絕。
- CI：`.github/workflows/ci.yml` 每次 push 在 Windows／Ubuntu × Python 3.11／3.12 執行全部測試，只用合成資料。
- 繁中 Windows（cp950）本機另需不加 `PYTHONUTF8` 執行一次，CI 的英文 Windows 抓不到這類編碼問題。
- 需要真實遊戲資料的驗證不上 GitHub，只在本機執行；遊戲檔案不離開本機，也不作為 artifact 上傳。
