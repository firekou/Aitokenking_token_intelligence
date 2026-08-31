# AI Token King · Token Intelligence

> **不是一份「這個月有什麼新功能」的新聞剪報——是一張可以查、可以接、可以被指正的公開資料表。**

十二家模型廠每個月發布了什麼，逐筆標明**出處**與**證據強度**。
新聞剪報永遠不會過期，也永遠不需要負責；本表的每一筆都必須說得出「憑什麼這樣說」。

**線上：** https://ai-radar-production-2352.up.railway.app

---

## 三件事你現在就能做

| 你想做的 | 怎麼做 |
|---|---|
| **查** | 首頁上方的搜尋與篩選（廠商／功能軸／證據強度）。純前端，不記錄你查了什麼 |
| **接** | `GET /api/v1/features?vendor=anthropic&evidence=E2`　開放 CORS，見下方 API |
| **指正** | 發現哪一筆錯了、或我們漏了誰 → [提報](https://github.com/firekou/Aitokenking_token_intelligence/issues/new/choose)。**被指出錯誤是這張表最有價值的輸入** |

---

## API

```
GET /api/v1                 端點清單與授權
GET /api/v1/periods         有哪些期別
GET /api/v1/vendors         涵蓋哪些廠商
GET /api/v1/axes            功能軸定義
GET /api/v1/features        查詢。period / vendor / axis / evidence / q / since / limit
GET /api/v1/sources         資訊源清單（含我們取不到的那幾家）
```

```bash
curl 'https://ai-radar-production-2352.up.railway.app/api/v1/features?q=r2v'
```

`Access-Control-Allow-Origin: *`　資料 **CC BY 4.0**、程式 **MIT**。
引用請標明來源與該筆的 `date`／證據強度。

---

## 讀這張表之前，先讀這三件事

**① 每一筆都標了證據強度，而且我們印的是弱點。**

| | 意思 |
|---|---|
| **E1** | 編輯部親自實測 |
| **E2** | 廠商官方 release notes／API changelog 原始頁 |
| **E4** | 第三方聚合器與媒體轉述 |
| **E6** | 廠商自宣基準 —— **不得作為選型唯一依據** |

本期 E1/E2/E3 佔 **65.8%**，其餘為 E4。
**一份看起來很完整、但沒有人知道它有多可信的功能表，比沒有功能表更危險。**

**② 這張公開版沒有「判讀層」。**

每一筆只有「廠商宣布了什麼」（`observed`），沒有「這代表什麼」。
原因不是藏起來，是**內部判讀整段寫的是內部決策含義**，塗黑之後不會變成對外版。
對外判讀要另外寫，寫好之前這裡就是缺一層。

> **這是缺，不是零。** 我們不拿一句話填滿版面。

**③ 「我們沒看到」不等於「它沒發生」。**

OpenAI 的 changelog 對本工具回 HTTP 403、快手可靈官方站無法擷取——
這兩家的條目因此證據強度偏低。**取得失敗 ≠ 未發布**，而取不到的來源會留在
[資訊源清單](https://ai-radar-production-2352.up.railway.app/sources)上，不會被刪掉裝作涵蓋完整。

---

## 資料從哪裡來、以及我們不做什麼

只讀**官方** RSS／changelog／API 文件頁。抓取前先讀該站 `robots.txt`，禁止即記為 `blocked`。
使用誠實的 User-Agent，**不偽裝成瀏覽器、不輪換 IP**。

> **對方明確不想要你做的事，不看它用哪一層擋你**——UA 閘控與 IP 層 429 是同一件事的兩種說法。

自動抓進來的一律進待審區，**不直接上表**：

```
偵測（自動）  →  判讀（人工）  →  發布（人工）
★ 三段不得合併
```

不是流程潔癖：**一個會自動發文的比較系統，遲早會發出一篇沒有人檢查過的比較。**

---

## 這個 repo 裡有什麼、沒有什麼

```
public/radar/<YYYY-MM>.json   對外資料集（脫敏產物，不是原稿）
data/sources/registry.json    資訊源清單 ＋ 抓取原則 ＋ 已知缺口
tools/server.py               服務。無資料庫、無登入、不寫入任何東西
tests/test_public.py          第一道測的不是功能，是「有沒有東西不該在這裡」
```

**沒有的：** 原稿、內部判讀、成本帳本、內部治理欄位。它們在內部 repo，不在這裡。
本 repo 的資料是**產物**——要修內容，改的是原稿然後重新產生，不是直接改這裡的 JSON。

```bash
python3 tools/server.py        # → http://localhost:8080
python3 tests/test_public.py   # 回 0 才算做完
```

---

## 鐵律

1. **偵測自動、判讀人工、發布人工——三段不得合併。**
2. **取得失敗 ≠ 未發布**；取不到的來源留在清單上，不刪。
3. **來源矛盾直接並列，不替讀者取捨。**
4. **E6（廠商自宣基準）不得作為選型唯一依據。**
5. **不偽裝身分取資料**；robots.txt 禁止即不抓。
6. **服務不呼叫任何付費 API**、不寫入、不記錄訪客查了什麼。
7. **缺就說缺，不畫成 0**——0 看起來像量測結果。
8. 本表為**研究性整理，非投資建議、非採購建議、不構成任何對外承諾**。

---

由 AI Token King 編輯部維護。
