#!/usr/bin/env python3
"""真實任務 benchmark 帳本檢核 ＋ BR-3 成本煞車 — S2 §3.2／§5 的落地

★ 這支程式有兩個工作，第二個比第一個重要：

  ① 檢核帳本結構（每一筆有沒有證據強度、有沒有把「未量測」寫成 0）
  ② **執行 BR-3 煞車**：benchmark 會反覆呼叫模型（B 組扣費工具）。
     規格寫的是「單月 > NT$5,000 自動停跑並升級 Kappa」。

★ 關於 BR-3 最重要的一個設計決定：

  帳本裡的錢是 US$，煞車的門檻是 NT$。中間需要一個匯率，
  而**我方沒有一個具名來源的匯率**。

  這時有兩種寫法：

    (a) 隨手填一個 31 → 煞車會給出一個看起來很精確的判定
    (b) 輸出 `CANNOT_EVALUATE` 並拒絕給綠燈

  本程式採 (b)，而且 `--budget` 在無法評估時**回傳非 0**。
  理由與 `NO_BASELINE_AVAILABLE` 同源：**一道量不到的煞車，不能報告自己是綠的。**
  0 與「未量測」在報表上長得一模一樣，而意思相反。

  要讓煞車能動，就去把 `budget.fx` 三個欄位（rate／as_of／source）填上——
  這是一個人的動作，不是程式可以替自己解決的事。

★ 另一條紀律：**credits 與 US$ 不互換。**
  沒有具名換算率之前，8 credits 就是 8 credits，不是「大約 US$0.x」。
  所以 previz 那一筆不進金額累計，只進 credits 累計，且報表會講出來。

用法：
    python3 tools/benchmark_ledger.py            # 印帳本
    python3 tools/benchmark_ledger.py --check    # 只檢核結構（BLOCK → 回 1）
    python3 tools/benchmark_ledger.py --budget   # 執行 BR-3 判定（無法評估 → 回 1）
    python3 tools/benchmark_ledger.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
LEDGER = REPO / "data" / "benchmarks" / "real-task-benchmarks.json"

VALID_EV = {"E1", "E2", "E3", "E4", "E5", "E6"}
NOT_MEASURED = "NOT_MEASURED"


def load() -> dict:
    return json.loads(LEDGER.read_text(encoding="utf-8"))


# ── ① 結構檢核 ────────────────────────────────────────────────────────────
def check(d: dict) -> tuple[list[str], list[str]]:
    blocks, warns = [], []

    for key in ("schema", "budget", "tasks", "rules"):
        if not d.get(key):
            blocks.append(f"[結構] 缺少必要欄位 `{key}`")
    if blocks:
        return blocks, warns

    for t in d["tasks"]:
        tid = t.get("id", "?")
        for key in ("title", "source_project", "run_date", "evidence", "workload", "cost"):
            if not t.get(key):
                blocks.append(f"[{tid}] 缺少 `{key}`")
        ev = t.get("evidence")
        if ev not in VALID_EV:
            blocks.append(f"[{tid}] evidence `{ev}` 不在 E1–E6 內")
        elif ev != "E1":
            # 帳本的定義就是「我方實測」；他人自述不進本表
            blocks.append(f"[{tid}] evidence 為 {ev}——本帳本只收 E1 實測，他人自述不得進表")

        cost = t.get("cost") or {}
        for unit in ("usd", "credits"):
            if unit not in cost:
                blocks.append(f"[{tid}] cost 缺少 `{unit}` 欄位（可為 null 或 NOT_MEASURED，但不得省略）")
                continue
            v = cost[unit]
            if v == 0:
                blocks.append(f"[{tid}] cost.{unit} 寫成 0——查不到要寫 \"{NOT_MEASURED}\"，"
                              f"0 看起來像量測結果")
        if cost.get("usd") in (None, NOT_MEASURED) and cost.get("credits") in (None, NOT_MEASURED):
            warns.append(f"[{tid}] 兩種幣別都沒有數字——這一筆對 BR-3 完全不可見")

        if not t.get("gaps"):
            warns.append(f"[{tid}] `gaps` 留空——寫不出缺口通常代表還沒去找")
        for f in t.get("findings", []):
            if not f.get("note"):
                warns.append(f"[{tid}] finding「{f.get('metric')}」缺 note，只有數字沒有意義")

    fx = (d["budget"].get("fx") or {})
    if fx.get("usd_twd") is not None and not fx.get("source"):
        blocks.append("[budget] 填了匯率卻沒有 `source`——沒有來源的匯率不得用於煞車判定")
    return blocks, warns


# ── ② BR-3 煞車 ───────────────────────────────────────────────────────────
def br3(d: dict) -> dict:
    b = d["budget"]
    fx = b.get("fx") or {}
    usd_total, credits_total, uncounted = 0.0, 0, []

    for t in d["tasks"]:
        c = t.get("cost") or {}
        if isinstance(c.get("usd"), (int, float)):
            usd_total += float(c["usd"])
        elif isinstance(c.get("credits"), (int, float)):
            credits_total += c["credits"]
            uncounted.append(f"{t['id']}（{c['credits']} credits，無換算率故不進金額累計）")
        else:
            uncounted.append(f"{t['id']}（成本未量測）")

    rate = fx.get("usd_twd")
    if rate is None or not fx.get("source"):
        return {
            "status": "CANNOT_EVALUATE",
            "reason": "budget.fx 未填具名來源的匯率——無法把 US$ 帳目換算為 NT$ 門檻判定",
            "usd_total": round(usd_total, 4),
            "credits_total": credits_total,
            "twd_total": None,
            "limit_twd": b.get("monthly_limit_twd"),
            "uncounted": uncounted,
            "escalate_to": b.get("escalate_to"),
        }

    twd = usd_total * float(rate)
    limit = float(b.get("monthly_limit_twd") or 0)
    return {
        "status": "STOP_AND_ESCALATE" if twd > limit else "OK",
        "reason": ("累計已超過單月上限，依 BR-3 停跑並升級" if twd > limit
                   else "累計在單月上限內"),
        "usd_total": round(usd_total, 4),
        "credits_total": credits_total,
        "twd_total": round(twd, 2),
        "limit_twd": limit,
        "fx": fx,
        "uncounted": uncounted,
        "escalate_to": b.get("escalate_to"),
    }


# ── 報表 ──────────────────────────────────────────────────────────────────
def render(d: dict, res: dict, blocks: list, warns: list) -> str:
    o = [f"\n  {d['title']} · 彙整 {d['compiled_at']}\n"]
    for t in d["tasks"]:
        c = t["cost"]
        money = (f"US${c['usd']}" if isinstance(c.get("usd"), (int, float))
                 else (f"{c['credits']} credits" if isinstance(c.get("credits"), (int, float))
                       else "未量測"))
        o.append(f"  ▸ {t['id']}　{t['title']}")
        o.append(f"      {t['run_date']}　證據 {t['evidence']}　成本 {money}")
        for f in t.get("findings", []):
            o.append(f"      · {f['metric']}：{f['value']}")
        for g in t.get("gaps", []):
            o.append(f"      ⬜ {g}")
        o.append("")

    o.append("  ── BR-3 成本煞車 ──")
    o.append(f"  狀態：{res['status']}　{res['reason']}")
    o.append(f"  已計金額：US${res['usd_total']}"
             + (f"　≈ NT${res['twd_total']}（上限 NT${res['limit_twd']}）"
                if res["twd_total"] is not None else
                f"　NT$ 換算：無（上限 NT${res['limit_twd']}）"))
    if res["credits_total"]:
        o.append(f"  另有 {res['credits_total']} credits 未換算成金額")
    for u in res["uncounted"]:
        o.append(f"  ⬜ 未進金額累計：{u}")
    o.append(f"  升級對象：{res['escalate_to']}")

    o.append("\n  ── 結構檢核 ──")
    for b in blocks:
        o.append(f"  ⛔ BLOCK  {b}")
    for w in warns:
        o.append(f"  ⚠️ WARN   {w}")
    if not blocks and not warns:
        o.append("  ✅ 全部通過")
    o.append(f"\n  {len(blocks)} BLOCK · {len(warns)} WARN\n")
    return "\n".join(o)


def main() -> int:
    ap = argparse.ArgumentParser(description="真實任務 benchmark 帳本（離線，不呼叫任何 API）")
    ap.add_argument("--check", action="store_true", help="只跑結構檢核")
    ap.add_argument("--budget", action="store_true", help="只跑 BR-3 判定")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if not LEDGER.is_file():
        print(f"讀不到帳本：{LEDGER}", file=sys.stderr)
        return 2

    d = load()
    blocks, warns = check(d)
    res = br3(d)

    if args.json:
        print(json.dumps({"br3": res, "blocks": blocks, "warns": warns},
                         ensure_ascii=False, indent=2))
    elif args.budget:
        print(f"\n  BR-3：{res['status']}　{res['reason']}\n"
              f"  US${res['usd_total']}"
              + (f" ≈ NT${res['twd_total']} / 上限 NT${res['limit_twd']}\n"
                 if res["twd_total"] is not None
                 else f" · NT$ 換算不可得 / 上限 NT${res['limit_twd']}\n"))
    elif args.check:
        print(render(d, res, blocks, warns))
    else:
        print(render(d, res, blocks, warns))

    if args.check:
        return 1 if blocks else 0
    if args.budget:
        # ★ 無法評估與超標都不得回 0——一道量不到的煞車不能報告自己是綠的
        return 0 if res["status"] == "OK" else 1
    return 1 if blocks else 0


if __name__ == "__main__":
    sys.exit(main())
