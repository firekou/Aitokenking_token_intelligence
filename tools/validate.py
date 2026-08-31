#!/usr/bin/env python3
"""AI Feature Radar 資料檢核 — 把本期學到的錯誤，做成下期會擋下的規則

★ 為什麼要有這支程式：

  2026-08 這一期，同一類錯誤犯了不只一次：

    FIX-1／FIX-2／FIX-9  時態錯誤 —— 把 6 月、7 月的事實當成 8 月的狀態（犯三次）
    FIX-6                取樣錯誤 —— 涵蓋範圍少三家，導致 CR-01 的結論整個反了
    FIX-10               取得失敗 ≠ 未發布 —— 官方頁回 503，卻寫成「本期無發布」

  這些教訓如果只寫在文件裡，下期一定再犯。憲章鐵律說得很直接：
  **學到的東西 24 小時內沒落成 skill／agent／文件，視同沒發生。**
  所以它們在這裡變成規則。

  ★ 設計原則沿用 MHL 的七支 CI check：**能擋下 PR 的檢核會逼出假欄位。**
     所以絕大多數是 WARN 不是 BLOCK——只有「結構壞掉」才 BLOCK。

用法：
    python3 tools/validate.py              # 檢核最新一期
    python3 tools/validate.py 2026-08      # 檢核指定期別
    退出碼：0 = 無 BLOCK；1 = 有 BLOCK
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data" / "radar"
SNAPSHOTS = REPO / "data" / "platform"
VALID_EV = {"E1", "E2", "E3", "E4", "E5", "E6"}

# 「取得失敗」的語彙 —— 出現這些字，就不該同時斷言「沒有發布」
FETCH_FAIL = ("503", "404", "403", "取得失敗", "未取得", "抓取失敗", "連續回")
NO_RELEASE = ("未檢索到發布", "無發布", "零發布", "未發布")


def check(period: str) -> tuple[list, list]:
    d = json.loads((DATA / f"{period}.json").read_text(encoding="utf-8"))
    w_from, w_to = d.get("window", {}).get("from", ""), d.get("window", {}).get("to", "")
    warns, blocks = [], []

    # ① 結構完整性（BLOCK）
    for key in ("period", "window", "evidence_note", "axes", "vendors", "regions", "features"):
        if not d.get(key):
            blocks.append(f"[結構] 缺少必要欄位 `{key}`")

    axis_ids = {a["id"] for a in d.get("axes", [])}
    vendor_ids = {v["id"] for v in d.get("vendors", [])}

    for f in d.get("features", []):
        fid = f.get("id", "?")
        # ② 欄位完整性
        for key in ("observed", "meaning", "evidence"):
            if not f.get(key):
                blocks.append(f"[{fid}] 缺少 `{key}` —— 觀察與詮釋必須分開且都要寫")
        if f.get("axis") not in axis_ids:
            blocks.append(f"[{fid}] axis `{f.get('axis')}` 不在 axes 定義內")
        if f.get("vendor") not in vendor_ids:
            blocks.append(f"[{fid}] vendor `{f.get('vendor')}` 不在 vendors 定義內")
        if f.get("evidence") not in VALID_EV:
            blocks.append(f"[{fid}] evidence `{f.get('evidence')}` 不是合法等級")

        # ③ ★ 時態檢核（FIX-1／FIX-2／FIX-9，本期犯三次）
        dt = f.get("date")
        if dt and re.match(r"^\d{4}-\d{2}", str(dt)):
            in_window = (w_from[:7] <= str(dt)[:7] <= w_to[:7])
            if not in_window and not f.get("date_note"):
                warns.append(f"[{fid}] date `{dt}` 落在觀測期（{w_from[:7]}）之外，"
                             f"但沒有 date_note 說明 —— **把過去的事實當成本期狀態，是本期最高頻的錯誤**")

        # ④ ★ 取得失敗 ≠ 未發布（FIX-10）
        # ⚠️ 只掃 observed，且排除元敘述——條目若在引述這條規則本身（含「不得寫」「FIX-」等），
        #    不算違規。v1.3 曾因未排除元敘述而產生一次誤報：
        #    **留著永久誤報的警告，會讓人養成忽略警告的習慣，那比沒有檢核更糟。**
        blob = f.get("observed", "")
        meta = any(m in blob for m in ("不得寫", "FIX-", "依教訓", "此處只能寫"))
        if not meta and any(s in blob for s in NO_RELEASE) and any(s in blob for s in FETCH_FAIL):
            warns.append(f"[{fid}] `observed` 同時出現「取得失敗」與「未發布」語彙 —— "
                         f"**官方頁抓不到只能寫「未取得」，不得寫「未發布」**（FIX-10）")

        # ⑤ 來源
        if not f.get("sources"):
            warns.append(f"[{fid}] 未附任何 sources —— E4 以下條目沒有來源等於無法覆核")

    # ⑥ ★ 可推翻門檻三欄（外部覆核 R-A4）
    for c in d.get("cross_reads", []):
        cid = c.get("id", "?")
        miss = [k for k in ("falsification", "owner", "due") if not c.get(k)]
        if miss:
            blocks.append(f"[{cid}] 缺少 {'／'.join(miss)} —— "
                          f"**沒有可推翻門檻的判讀只是評論，不是尺**")
        fr = c.get("falsification_result")
        if fr:
            if fr.get("status") not in ("CONFIRMED", "REFUTED", "INCONCLUSIVE"):
                warns.append(f"[{cid}] 實驗結果 status `{fr.get('status')}` 不在合法值域")
            if not fr.get("limitations"):
                warns.append(f"[{cid}] 實驗結果未寫 limitations —— "
                             f"**沒有標明限制的實驗結果，會被當成比它實際上更強的證據**")

    # ⑦ KOL：verified 不得由程式設為 true
    for k in d.get("kol", {}).get("items", []):
        if k.get("verified"):
            warns.append(f"[KOL] `{(k.get('title') or '')[:24]}…` verified=true —— "
                         f"**「看完影片確認內容相符」只能由人工完成，程式不得標記**")

    # ⑧ 涵蓋範圍對齊（FIX-6）
    snaps = sorted(SNAPSHOTS.glob("platform-snapshot-*.json"))
    if not snaps:
        warns.append("[涵蓋] 找不到平台快照 —— **無法驗證本表涵蓋範圍是否與實際採購對齊**（FIX-6 的成因）")

    return warns, blocks


def main() -> int:
    period = sys.argv[1] if len(sys.argv) > 1 else \
        sorted(p.stem for p in DATA.glob("[0-9]*.json"))[-1]
    warns, blocks = check(period)
    print(f"\n  AI Feature Radar 資料檢核 · {period}\n")
    for b in blocks:
        print(f"  🔴 BLOCK  {b}")
    for w in warns:
        print(f"  🟡 WARN   {w}")
    if not warns and not blocks:
        print("  ✅ 全部通過")
    print(f"\n  {len(blocks)} BLOCK · {len(warns)} WARN\n")
    return 1 if blocks else 0


if __name__ == "__main__":
    sys.exit(main())
