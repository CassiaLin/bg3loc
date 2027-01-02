# 柏德之門 3 — 台灣繁體中文重譯

[English](README.en.md)

非官方社群重譯。對話、任務、法術、物品、介面共 230,921 句，全部從英文重新翻譯：有意思的名字照意思翻，音譯名用台灣常見寫法或玩家熟悉的譯名，規則用語照桌遊 D&D（見[D&D 規則術語表](docs/DND_TERMS.md)）。詳見[譯名原則](docs/NAMING_GUIDE.md)、[口吻原則](docs/VOICE_GUIDE.md)與[介面與遊戲機制字串](docs/UI_STRINGS.md)。

本專案提供兩種用法：

- **玩家模式**：下載我們翻好的 Mod，裝完直接玩。
- **開發模式**：用本 repo 的 BG3Loc 工具，從你自己的遊戲取出文字，交給 AI agent 翻成你喜歡的版本。

## 玩家模式：裝完直接玩

需要 Windows 10／11 與正版《柏德之門 3》（對應 2026-12-10 更新後的版本）。不需要安裝任何程式。

1. 在本頁按「Code → Download ZIP」下載，解壓縮到任一資料夾
2. 關閉遊戲，雙擊 `Install_TW_Mod.bat`
3. 輸入 `1` 安裝
4. 遊戲語言設為**繁體中文**，重開遊戲即生效。不需要在模組管理器啟用

有新版時再執行一次、輸入 `1` 就會更新；要移除輸入 `3`。

> Windows 可能對下載的批次檔顯示安全性警告。確認來源是本倉庫後，按「其他資訊 → 仍要執行」。

安裝程式（[player/install_mod.ps1](player/install_mod.ps1)）只用 Windows 內建的 PowerShell：從本倉庫的 [Releases](https://github.com/CassiaLin/bg3loc/releases) 下載最新的 `BG3LocRetranslation.pak`，核對 SHA-256 後放進 `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Mods\`。

不想執行批次檔，也可以自己到 Releases 下載 PAK，放進上面的資料夾；移除時刪掉它即可。

## 開發模式：自己翻譯

想換用詞、補翻或整份重翻：

1. BG3Loc 從你的遊戲取出文字，自動分類、排好劇情順序、切成批次
2. 你用 AI 工具（Claude Code、Codex 等）翻譯，工作區附好給 AI 的指示，並自動檢查格式、標點、台灣用語與術語一致
3. 打包成只含你譯文的 Mod PAK，自動放進遊戲

需要 Python、Git、[LSLib](https://github.com/Norbyte/lslib/releases) 與一個 AI agent。詳見[開發模式指南](docs/DEVELOPER_GUIDE.md)。

## 注意事項

- 兩種模式都**不修改遊戲檔案**：Mod 放在使用者的 Mods 資料夾，刪掉就恢復官方繁中。
- Mod 只含中文譯文，不含英文原文或官方譯文；沒有翻到的地方會顯示官方繁中。
- 遊戲大改版後，部分句子可能暫時顯示官方繁中，等 Mod 更新即可。

## 問題回報

請到本倉庫的 [Issues](https://github.com/CassiaLin/bg3loc/issues) 回報翻譯錯誤或安裝問題，附原句或截圖與發生位置即可。請勿上傳遊戲檔案。

## 授權與聲明

這是非官方的玩家翻譯，以 AI agent 翻譯後再經校對，與 Larian Studios 無關。工具程式碼採 [MIT License](LICENSE)；Mod 不適用 MIT，可以免費使用，但請勿轉傳到其他網站，要分享請貼 Releases 連結。詳見[翻譯資料與第三方權利聲明](docs/TRANSLATION_NOTICE.md)。
