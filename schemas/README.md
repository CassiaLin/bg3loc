# Schemas / 機器可讀規格

Machine-readable contracts for the manifests the pipeline stages write; the code validates against them.
各階段輸出的 manifest 的機器可讀規格，程式以此驗證。

| File | Purpose | 用途 |
| --- | --- | --- |
| `scan.schema.json` | `scan-manifest.json` | 遊戲掃描結果 |
| `extract-manifest.schema.json` | `extract-manifest.json` | 語言檔提取結果 |
| `build-manifest.schema.json` | Validation baseline manifest | 驗證基準 manifest |
| `validate-manifest.schema.json` | Validation result manifest | 譯文驗證結果 |
| `rebuild-manifest.schema.json` | Rebuild artifact manifest | 語言檔重建結果 |
| `research/dialogue-context-evidence-v1.schema.json` | Dialogue-tree export records | 對話樹匯出紀錄 |
