# AI Token King · Token Intelligence

> **不是一份「這個月有什麼新功能」的新聞剪報——是一把每月量一次的尺，**
> **量的是「我們的選型假設有沒有被打破」。**

新聞剪報永遠不會過期，也永遠不需要負責。本 repo 的每一筆都必須回答一個問題：
**這件事會不會改變某個決定？** 不會，就不該進表。

**線上：** https://ai-radar-production-2352.up.railway.app

---

## 這個 repo 是什麼

上游策略（`firekou/aitokenking_mediahouse` 的
`OPEN_SOURCE_LEVERAGE_STRATEGY_REVIEW_2026-08-30.md`）把高 Token 使用者的路徑拆成六個節點：

```
Discovery → Workflow → Execution → Model Decision → Cost Decision → Routing → Token Consumption
  Skills    StarterKit    MCP        Benchmark        Cost Intel      Gateway
```

**本 repo 佔的是中間那一段：Decision / Event 節點**（Top 5 第二條，評級 S+）。
落地規格見 [`docs/00-token-cost-intelligence.md`](docs/00-token-cost-intelligence.md)。

三個組成：

| 頁面 | 內容 | 規格出處 |
|---|---|---|
| `/` | **AI 新功能表 Feature Radar** — 每月盤點十二家模型廠，跨區域對照表 ＋ 可推翻判讀 CR-01~CR-08 | `docs/01-feature-radar.md` |
| `/events` | **型號變動 Events** — 兩份平台快照離線比對，產出待人工判讀的 event | S2 §3.1 |
| `/benchmarks` | **真實任務 Benchmark ＋ BR-3 成本煞車** — 三項 E1 實測，不複製學術 benchmark | S2 §3.2／§5 |

---

## 六個設計決定（每一個都有代價，代價寫在旁邊）

**① JSON 是事實來源，服務只是產物。**
服務不寫入任何東西、沒有資料庫、沒有登入、沒有「標記已讀」按鈕。
要改內容就改 `data/` 並推 commit——**GitHub 是唯一事實來源**。
畫面與 repo 不一致時，**錯的一定是畫面**。

**② 觀察與詮釋在資料結構上就分開。**
每筆功能有 `observed`（廠商宣布了什麼）與 `meaning`（我方認為那代表什麼）兩個欄位。
把「Gemini 降價一半」和「所以閘道的成本套利空間縮小」寫在同一句話裡，
三個月後沒有人分得出哪一半是事實。

**③ 證據強度印出來，而且印的是弱點。**
目前 E1/E2/E3 佔 65.8%，其餘為 E4。頁首橫幅不可關閉。
**一份看起來很完整、但沒有人知道它有多可信的功能表，比沒有功能表更危險。**

**④ 每條判讀必須能被推翻。** `falsification`／`owner`／`due` 三欄缺一不得列入。
沒有可推翻門檻的判讀，只是一份加了評論的新聞剪報。

**⑤ 偵測自動、判讀人工、發布人工——三段不得合併。**
`verdict` 只會是 `PENDING_HUMAN` 或 `NO_CHANGE`，`published` 恆為 `false`。
理由不是流程潔癖：**一個會自動發文的比較系統，遲早會發出一篇沒有人檢查過的比較。**

**⑥ 服務 runtime 不呼叫任何付費 API。**
每有人開網頁就打閘道，等於把「看報表」變成「花錢」；
而且快照有 `measured_at`，即時查詢沒有——**不標時點的差集無法被覆核。**

---

## 用法

```bash
# 看一眼（無第三方依賴，只用 Python 標準庫）
python3 tools/server.py            # → http://localhost:8080

# 檢核與計分
python3 tests/test_tools.py        # 回歸測試（先確認尺沒壞）
python3 tools/validate.py          # Feature Radar 資料檢核（七類）
python3 tools/completeness.py      # 完整度計分（門檻 75%）
python3 tools/benchmark_ledger.py  # benchmark 帳本 ＋ BR-3 煞車

# 產生新快照與 event（唯讀端點，不扣額度）
export AITK_API_KEY=sk-...         # ★ 絕不寫進 repo
python3 tools/fetch_platform_models.py --out data/platform/platform-snapshot-$(date +%F).json
python3 tools/detect_changes.py --write
```

**新增一期功能表：** 在 `data/radar/` 放一個 `YYYY-MM.json`，**不必改程式**。

---

## 現在量不到的東西（不隱藏）

| ID | 缺口 |
|---|---|
| **TI-G1** | `data/platform/` 只有一份快照 → **還沒有任何 event 可產生**。這是「還沒有量測」，不是「量測結果為 0」 |
| **TI-G2** | BR-3 煞車無具名來源的匯率 → 目前輸出 `CANNOT_EVALUATE`。**一道量不到的煞車，不能報告自己是綠的** |
| **TI-G3** | GXS 案例數兩份內部文件說法不同（39 vs 41）→ 帳本內並列不取捨，標 `UNRESOLVED` |
| **ATKL-G13** | `price` 欄位單位與 cache 折扣未向平台確認 → 價格變動**不得換算成金額差** |
| **ATKL-G14** | 閘道疑似未透傳 `reasoning_effort` → **benchmark 成本可能不是使用者實際會付的成本** |

---

## 鐵律

1. **偵測自動、判讀人工、發布人工——三段不得合併。**
2. **數量不是曝險**——不得以型號數佔比推論退役或成本風險（CR-07 已被 CR-08 否證：2.8% vs 81.2%）。
3. **成本查不到寫 `NOT_MEASURED`，不得寫 0**——0 看起來像量測結果。
4. **credits 與 US$ 不互換**，除非有具名來源的換算率。
5. **benchmark 帳本只收 E1（我方親自跑過）**；他人自述屬 E6，不進表。
6. **金鑰不入庫、不入文件、不貼進對話視窗。**
7. **不得因為某家「這個月很熱鬧」就加大投入**——判準是它有沒有打破我方的某個假設。
8. **不得宣稱 AI Token King 比別家便宜**——無跨供應商實測（ATKL-G6）。
9. **來源矛盾直接並列，不替讀者取捨。**
10. 本 repo 所有輸出均為**研究性整理，非投資建議、非採購建議、不構成任何對外承諾**。

---

兌心科技股份有限公司 · 虛擬策略研究室
