# AI Token King · Token Intelligence —— Claude Code 執行規則

**語言：本 repo 所有回覆一律使用繁體中文，不要切換成英文。**

---

## ★ 最高宗旨（優先於本檔其餘所有規則）

**不要自己亂想，不要擅自擴大使用者的範圍和說法。**

1. **做被交代的那一件事，不多做。** 使用者說 A，就做 A。
2. **不要擴大使用者的說法。** 說「寫進去」就是寫文件與設定；不是去呼叫它、不是去花錢跑它。
3. **不確定範圍就先問，不要先做。**
4. **不要把「我需要某個前提才能做」講成事實**——先確認那個前提是不是自己加上去的。

---

## 這個 repo 是什麼

上游策略 Top 5 第二條（**Benchmark ＋ Token Cost Intelligence**，Decision / Event 節點）的落地。
規格對映表見 `docs/00-token-cost-intelligence.md` §1——**動任何程式前先看那張表**。

```
data/radar/<YYYY-MM>.json   Feature Radar 每月一期（單一事實來源）
data/platform/*.json        平台上架清單快照（帶 measured_at）
data/events/*.json          型號變動 event（機器產出，等待人工判讀）
data/benchmarks/*.json      真實任務 benchmark 帳本（只收 E1）
tools/                      全部是 Python 標準庫，無第三方依賴
tests/test_tools.py         把規格裡每一條「不得如何」變成會紅的測試
```

---

## 動任何程式之前必讀的四條

1. **改 `tools/` 之前先跑 `tests/test_tools.py`，改完再跑一次。**
   一把壞掉的尺，量什麼都會過。
2. **不得新增任何自動發布路徑。** `verdict` 只能是 `PENDING_HUMAN`／`NO_CHANGE`，
   `published` 恆為 `false`，`reviewed_by` 只能由人填。這三條有測試鎖死。
3. **服務 runtime 不得呼叫任何付費 API。** 要取數就跑離線腳本產快照。
4. **搬動資料路徑時，驗收條件是量測結果不變**——`completeness.py` 必須仍輸出 75.5%。

---

## 提交前

```bash
python3 tests/test_tools.py            # 回歸測試
python3 tools/validate.py              # Feature Radar 七類檢核
python3 tools/completeness.py          # 完整度（門檻 75%）
python3 tools/benchmark_ledger.py --check
```

**全部回 0 才算做完。狀態是被檢核推進的，不是被宣稱的。**

`--budget` 目前回 1（`CANNOT_EVALUATE`），**這是正確行為，不要為了讓它變綠而填一個假匯率。**

---

## 鐵律（九條）

1. **偵測自動、判讀人工、發布人工——三段不得合併。**
2. **數量不是曝險**（CR-07 2.8% vs CR-08 81.2%——平均數掩蓋集中風險）。
3. **成本查不到寫 `NOT_MEASURED`，不得寫 0。**
4. **credits 與 US$ 不互換**，除非有具名來源的換算率。
5. **benchmark 帳本只收 E1**；他人自述（E6）不進表。
6. **觀察（`observed`）與詮釋（`meaning`）不得混寫。**
7. **每條判讀必須帶 `falsification`／`owner`／`due`**，三欄缺一不得列入。
8. **金鑰不入庫、不入文件、不貼進對話視窗。** 只走 `AITK_API_KEY` 環境變數。
9. **來源矛盾直接並列，不替讀者取捨。**

---

## 缺口（不得隱藏，改動時一併更新）

| ID | 缺口 |
|---|---|
| TI-G1 | 只有一份平台快照 → 還沒有任何 event 可產生 |
| TI-G2 | BR-3 無具名匯率 → `CANNOT_EVALUATE` |
| TI-G3 | GXS 案例數 39 vs 41，內部文件互相矛盾，`UNRESOLVED` |
| ATKL-G13 | `price` 單位與 cache 折扣未確認 |
| ATKL-G14 | `reasoning_effort` 疑未透傳 → benchmark 成本可能不等於實付成本 |

---

## 刻意不在本 repo 做的事

- **S5 Cost Engine**（花費集中度／退役曝險／替代成本試算）——那是 Top 5 第五條，有自己的規格與驗收
- 自動發文、自動更新 model picker
- 跨供應商比價（無實測，ATKL-G6）
