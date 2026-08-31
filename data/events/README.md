# `data/events/` — 型號變動 event 紀錄

**這個目錄現在是空的，而空的不是故障。**

event 紀錄由 `tools/detect_changes.py --write` 產生，它需要**兩份**平台快照才能比對。
目前 `data/platform/` 只有一份（`platform-snapshot-2026-08-23.json`），
所以還沒有任何東西可比 —— 這是「還沒有量測」，不是「量測結果為 0」。

要產生第一筆 event：

```bash
export AITK_API_KEY=sk-...        # 唯讀端點（list_models），不扣額度
python3 tools/fetch_platform_models.py --out data/platform/platform-snapshot-$(date +%F).json
python3 tools/detect_changes.py --write
```

## 每一筆紀錄的三個欄位比其他所有欄位重要

| 欄位 | 意義 |
|---|---|
| `verdict` | 機器只會寫 `PENDING_HUMAN` 或 `NO_CHANGE`。**沒有任何程式路徑會把它寫成「已判讀」** |
| `published` | 恆為 `false`。本 repo 沒有任何會自動發布的東西 |
| `reviewed_by` / `review_note` | **只能由人手動填**。填完就 commit，紀錄本身就是留痕 |

**偵測自動、判讀人工、發布人工——三段不得合併。**
理由不是流程潔癖：一個會自動發文的比較系統，遲早會發出一篇沒有人檢查過的比較。
