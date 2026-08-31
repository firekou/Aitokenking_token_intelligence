# S2 · Benchmark ＋ Token Cost Intelligence — 本 repo 的落地規格

**上游策略（單一事實來源）：** `firekou/aitokenking_mediahouse` 的
`OPEN_SOURCE_LEVERAGE_STRATEGY_REVIEW_2026-08-30.md` §4.2（Top 5 第二條，評級 S+）
**兌心落地判定：** `firekou/virtual-strategy-lab` 的
`projects/atk-leverage-infrastructure/02-benchmark-cost-lab.md`
**本文件的角色：** 上游回答「該佔哪個節點」，落地判定回答「兌心手上有什麼」，
**本文件回答「這個 repo 裡的哪一支程式對應規格的哪一條」。**
**建立日：** 2026-08-31｜**Owner：** Edwin（R）／Alice（A）／Kappa（C，BR-3 成本）

---

## §0 一句話

> **不是新建一個 benchmark 系統，是把 AFR 從「人工月刊」變成「事件觸發」。**

上游要的是這條鏈：

```
model / pricing event → detect change → run benchmark → run real workflows
→ calculate token + cost → update dataset → update GitHub → update model picker
→ generate article / chart / social material
```

本 repo 實作了前段（`detect change`、`real workflows` 的帳本），
**刻意在 `update model picker` 之前停下來**，理由見 §2。

---

## §1 規格 → 程式的逐條對映

| 規格條目 | 落地位置 | 狀態 |
|---|---|---|
| §3.1 事件偵測（唯一可現在做、成本 0） | `tools/detect_changes.py` | ✅ 已實作 ＋ 15 項回歸測試 |
| §3.1 event 紀錄 → 觸發人工判讀 | `data/events/`＋`/events` 頁面 | ✅ 目錄已建，**內容為空且說明了為什麼空** |
| §3.2 真實任務 benchmark（不複製學術 benchmark） | `data/benchmarks/real-task-benchmarks.json`＋`tools/benchmark_ledger.py` | ✅ 三項 E1 實測入帳 |
| §4 與 AFR 分工，不另建資料庫 | `data/radar/`＋`data/platform/`（同一份資料，同一個服務） | ✅ |
| §5 煞車 BR-3（單月 > NT$5,000 停跑並升級 Kappa） | `tools/benchmark_ledger.py --budget` | ⚠️ **CANNOT_EVALUATE**，見 §3 |
| §5 不自動發文 | `verdict` 只寫 `PENDING_HUMAN`／`NO_CHANGE`；`published` 恆 `false` | ✅ 由回歸測試鎖死 |
| 上游「calculate token + cost」→ S5 Cost Engine | **不在本 repo**，見 §5 | ⬜ 未做（刻意） |

---

## §2 ★ 三段不得合併，而且它是程式結構不是流程規定

```
偵測（自動） → 判讀（人工） → 發布（人工）
```

上游紅線③寫的是「不得製造假 benchmark 或選擇性呈現結果」。
把它翻成一句可以驗收的話：

> **一個會自動發文的比較系統，遲早會發出一篇沒有人檢查過的比較。**

所以這條紀律不是寫在文件裡請大家遵守，是寫成三個測試：

- `detect_changes.py` **沒有任何程式路徑**會把 `verdict` 寫成「已判讀」
- `published` 恆為 `false`
- `reviewed_by` 只能由人手動填進 JSON 並 commit

---

## §3 BR-3 煞車現況：`CANNOT_EVALUATE`，而這是正確輸出

帳本裡的錢是 **US$**，煞車的門檻是 **NT$5,000**，中間需要一個匯率，
**而我方沒有一個具名來源的匯率**。

兩種寫法，我們選了第二種：

| | 結果 |
|---|---|
| (a) 隨手填 31 | 煞車會給出一個看起來很精確的判定 |
| **(b) 輸出 `CANNOT_EVALUATE` 並回非 0 退出碼** | ✅ 採用 |

理由與 `NO_BASELINE_AVAILABLE` 同源：**一道量不到的煞車，不能報告自己是綠的。**
0 與「未量測」在報表上長得一模一樣，而意思相反。

**要讓它能動：** 把 `data/benchmarks/real-task-benchmarks.json` 的
`budget.fx` 三個欄位（`usd_twd`／`as_of`／`source`）填上並 commit。
**這是人的動作，不是程式能替自己解決的事。**
另有一條相關紀律：**credits 與 US$ 不互換**——沒有具名換算率之前，
8 credits 就是 8 credits，不是「大約 US$0.x」。

---

## §4 ★ 從 AFR 繼承的兩個已經踩過的坑

本條之所以排在 Phase 5，不是因為它不重要，是因為 AFR 已經替它踩過路。

### ① CR-07 → CR-08：平均數掩蓋集中風險

> **同一件事，用型號數量問 ＝ 2.8%（REFUTED）；用實際花費問 ＝ 81.2%。**

所以 `detect_changes.py` 的 `counts` 一律附帶 `exposure_note`：
**數量是數量，曝險要用花費加權**，而花費加權那一層在 S5 Cost Engine，不在這裡。
一個自動化 benchmark 若用型號數當分母，會很穩定地給出錯的安心感。

### ② 時態錯誤犯了三次，寫成規則才不再犯

`tools/validate.py` 已經是這條教訓的產物。本 repo 把同一個做法用在新工具上：
規格裡每一條「不得如何」，在 `tests/test_tools.py` 都有一個會紅的測試。

---

## §5 刻意不做的事

| 不做 | 理由 |
|---|---|
| **S5 Cost Engine（花費集中度／退役曝險／替代成本試算）** | 那是 Top 5 第五條，有自己的規格（`05-cost-engine.md`）與自己的驗收（必須自行算出 PF-3 的 81.2%）。本 repo 是 S2 的落地，不順手把 S5 一起做掉 |
| **自動發文／自動更新 model picker** | §2 |
| **跨供應商比價** | 無實測（ATKL-G6），**不得宣稱 AI Token King 比別家便宜** |
| **runtime 呼叫付費 API** | 每有人開網頁就打閘道，等於把「看報表」變成「花錢」 |

---

## §6 缺口（不隱藏）

| ID | 缺口 | 影響 |
|---|---|---|
| **ATKL-G13** | `price` 欄位形如 `"2.5/7.5"`，**單位與是否含 cache 折扣未向平台確認** | 價格變動偵測只能回報「字串變了」與「假設同單位下的方向」，**不得輸出金額差** |
| **ATKL-G14 / PF-1** | 閘道疑似未透傳 `reasoning_effort` | **benchmark 跑出來的成本可能不是使用者實際會付的成本**——這是整條的真正前置 |
| **ATKL-G12** | AFR 證據強度 E1/E2/E3 僅 65.8% | 自動化不會提升證據強度，**只會更快地產出弱證據** |
| **TI-G1（新）** | `data/platform/` 只有一份快照 | **還沒有任何 event 可產生**。這是「還沒有量測」，不是「量測結果為 0」 |
| **TI-G2（新）** | BR-3 無具名匯率 | 煞車目前 `CANNOT_EVALUATE`，見 §3 |
| **TI-G3（新）** | GXS 案例數兩份內部文件說法不同（39 vs 41） | 已在帳本內**並列不取捨**，標記 `UNRESOLVED`，待 Alice 回查測試庫版本 |

---

## §7 Kill Criteria（任一成立即停做）

1. 連續兩期的 event 沒有改變過任何一個決定 → 這是新聞剪報不是尺
2. 有人把 `verdict` 改成自動判讀，或加上自動發布路徑 → 本條的存在理由消失
3. BR-3 連續兩期仍是 `CANNOT_EVALUATE` 而沒有人去補匯率 → 一道沒有人維護的煞車等於沒有煞車
4. benchmark 帳本開始出現非 E1 的條目 → 它就不再是「我方實測」的帳本

---

## §8 鐵律

1. **偵測自動、判讀人工、發布人工——三段不得合併。**
2. **數量不是曝險**——不得以型號數佔比推論退役或成本風險（CR-07 已否證）。
3. **成本查不到寫 `NOT_MEASURED`，不得寫 0。**
4. **credits 與 US$ 不互換**，除非有具名來源的換算率。
5. **本帳本只收 E1（我方親自跑過）**；他人自述屬 E6，不進表。
6. **服務 runtime 不呼叫任何付費 API**；差集一律走離線快照並標 `measured_at`。
7. **金鑰不入庫**——`AITK_API_KEY` 只走環境變數，快照輸出不含金鑰。
8. **來源矛盾直接並列，不替讀者取捨。**
9. 本 repo 所有輸出均為**研究性整理，非投資建議、非採購建議、不構成任何對外承諾**。
