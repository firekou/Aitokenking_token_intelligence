#!/usr/bin/env python3
"""回歸測試 — 把本 repo 的結論鎖死在程式裡

★ 為什麼要有這一支：

  `tools/validate.py` 的開頭已經寫過同一件事——**教訓寫在文件裡，下期還是會犯；
  寫成規則才不會。** 本檔把 S2 規格裡每一條「不得如何」變成一個會紅的測試。

  最重要的六個，全部是「不誤報」與「不自欺」：

    ① 同一份快照與自己比對 → 必須 0 變動（順序、大小寫不得造成假變動）
    ② 端點缺席 → 該分類記 unknown，**不得判成整批下架**
    ③ 換分類 → 一筆 moved，**不得算成一新增一消失**
    ④ 「—」與 null 互換 → **不是價格變動**
    ⑤ 價格變動不得輸出金額差（單位未確認，ATKL-G13）
    ⑥ BR-3 在沒有具名匯率時必須回 CANNOT_EVALUATE 且退出碼非 0
       —— 一道量不到的煞車不能報告自己是綠的

用法：python3 tests/test_tools.py
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import benchmark_ledger as bl  # noqa: E402
import detect_changes as dc  # noqa: E402

SNAP = REPO / "data" / "platform" / "platform-snapshot-2026-08-23.json"
BASE = json.loads(SNAP.read_text(encoding="utf-8"))

RESULTS: list[tuple[bool, str]] = []


def ok(cond, name):
    RESULTS.append((bool(cond), name))


def run(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, cwd=REPO)


# ── detect_changes ────────────────────────────────────────────────────────
def t_self_diff():
    ev = dc.diff(BASE, copy.deepcopy(BASE), "a.json", "b.json")
    ok(ev["counts"]["total"] == 0, "① 自我比對必須 0 變動")
    ok(ev["verdict"] == "NO_CHANGE", "① 無變動時 verdict = NO_CHANGE")


def t_order_and_case_insensitive():
    new = copy.deepcopy(BASE)
    ms = new["endpoints"]["text"]["models"]
    ms.reverse()
    ms[0] = dict(ms[0], id=str(ms[0]["id"]).upper())  # 大小寫不同
    ev = dc.diff(BASE, new, "a", "b")
    ok(ev["counts"]["total"] == 0, "① 排序與大小寫不得造成假變動")


def t_missing_endpoint_is_unknown():
    new = copy.deepcopy(BASE)
    removed_n = len(new["endpoints"]["video"]["models"])
    del new["endpoints"]["video"]
    ev = dc.diff(BASE, new, "a", "b")
    ok("video" in ev["unknown_categories"], "② 端點缺席 → 記入 unknown_categories")
    ok(ev["counts"]["removed"] == 0,
       f"② 端點缺席不得判成 {removed_n} 個型號下架（實得 {ev['counts']['removed']}）")


def t_empty_list_is_real_removal():
    """★ 對照組：端點在、但清單真的空了，那才是下架。unknown 與 fail 必須分得開。"""
    new = copy.deepcopy(BASE)
    n = len(new["endpoints"]["image"]["models"])
    new["endpoints"]["image"]["models"] = []
    ev = dc.diff(BASE, new, "a", "b")
    ok("image" not in ev["unknown_categories"], "② 對照組：清單為空不算 unknown")
    ok(ev["counts"]["removed"] == n, "② 對照組：清單真的空了才算下架")


def t_moved_category():
    new = copy.deepcopy(BASE)
    m = new["endpoints"]["text"]["models"].pop(0)
    new["endpoints"]["image"]["models"].append(m)
    ev = dc.diff(BASE, new, "a", "b")
    ok(ev["counts"]["moved_category"] == 1, "③ 換分類記為 1 筆 moved")
    ok(ev["counts"]["added"] == 0 and ev["counts"]["removed"] == 0,
       "③ 換分類不得同時算成新增與消失")


def t_duplicate_id_across_categories():
    """★ 同一個 id 同時出現在兩個分類時，不得有任何一筆被安靜地覆蓋掉。"""
    new = copy.deepcopy(BASE)
    m = copy.deepcopy(new["endpoints"]["text"]["models"][0])
    new["endpoints"]["image"]["models"].append(m)
    ev = dc.diff(BASE, new, "a", "b")
    ok(ev["counts"]["added"] == 1 and ev["counts"]["moved_category"] == 0,
       "③ 同 id 跨分類並存 → 算新增，不算換分類（也不得覆蓋掉原本那筆）")


def t_no_price_equivalence():
    new = copy.deepcopy(BASE)
    hit = 0
    for m in new["endpoints"]["image"]["models"]:
        if m.get("price") == "—":
            m["price"] = None
            hit += 1
    ok(hit > 0, "④ 前置：找得到 price 為「—」的型號")
    ev = dc.diff(BASE, new, "a", "b")
    ok(ev["counts"]["price_changed"] == 0, "④ 「—」與 null 互換不是價格變動")


def t_price_change_has_no_money_delta():
    new = copy.deepcopy(BASE)
    tgt = next(m for m in new["endpoints"]["text"]["models"] if "/" in str(m.get("price")))
    tgt["price"] = "1.0/2.0"
    ev = dc.diff(BASE, new, "a", "b")
    pc = ev["changes"]["price_changed"]
    ok(len(pc) == 1, "⑤ 價格字串變動偵測得到")
    rec = pc[0]
    ok(rec["unit_verified"] is False, "⑤ 價格變動必須標記 unit_verified=False（ATKL-G13）")
    blob = json.dumps(rec, ensure_ascii=False)
    ok("delta" not in blob and "diff_usd" not in blob,
       "⑤ 價格變動不得輸出任何金額差")
    ok(rec["direction"] in ("up", "down", "mixed", "UNPARSEABLE"), "⑤ 方向必為四種之一")


def t_never_auto_publishes():
    new = copy.deepcopy(BASE)
    new["endpoints"]["text"]["models"].append(
        {"id": "brand-new-model", "owned_by": "X", "provider": "X",
         "context_length": 1000, "price": "1/2"})
    ev = dc.diff(BASE, new, "a", "b")
    ok(ev["verdict"] == "PENDING_HUMAN", "⑥ 有變動時一律 PENDING_HUMAN")
    ok(ev["published"] is False, "⑥ published 恆為 False——本工具不發布任何東西")
    ok(ev["reviewed_by"] is None, "⑥ reviewed_by 只能由人填")


def t_exposure_note_present():
    ev = dc.diff(BASE, copy.deepcopy(BASE), "a", "b")
    ok("花費加權" in ev["exposure_note"],
       "⑦ counts 必須附曝險說明——CR-07 的教訓（型號數 2.8% vs 花費 81.2%）")


def t_event_id_idempotent():
    a = dc.diff(BASE, copy.deepcopy(BASE), "a", "b")["event_id"]
    b = dc.diff(BASE, copy.deepcopy(BASE), "a", "b")["event_id"]
    ok(a == b, "⑧ 同一對快照的 event_id 必須相同（重跑不得產生重複紀錄）")


# ── benchmark_ledger ──────────────────────────────────────────────────────
def t_br3_cannot_evaluate():
    d = bl.load()
    res = bl.br3(d)
    ok(res["status"] == "CANNOT_EVALUATE", "⑨ 無具名匯率 → BR-3 必須 CANNOT_EVALUATE")
    ok(res["twd_total"] is None, "⑨ 無匯率時不得生出一個 NT$ 數字")
    p = run("tools/benchmark_ledger.py", "--budget")
    ok(p.returncode != 0, "⑨ 無法評估的煞車，退出碼不得為 0")


def t_br3_evaluates_when_rate_named():
    d = bl.load()
    d["budget"]["fx"] = {"usd_twd": 31.0, "as_of": "2026-08-31", "source": "TEST"}
    res = bl.br3(d)
    ok(res["status"] == "OK", "⑩ 有具名匯率且未超標 → OK")
    ok(res["twd_total"] is not None, "⑩ 有匯率才算得出 NT$")
    d["budget"]["monthly_limit_twd"] = 1
    ok(bl.br3(d)["status"] == "STOP_AND_ESCALATE", "⑩ 超標 → STOP_AND_ESCALATE")


def t_rate_without_source_is_blocked():
    d = bl.load()
    d["budget"]["fx"] = {"usd_twd": 31.0, "as_of": "2026-08-31", "source": None}
    blocks, _ = bl.check(d)
    ok(any("source" in b for b in blocks), "⑪ 填了匯率卻無來源 → BLOCK")


def t_zero_cost_is_blocked():
    d = bl.load()
    d["tasks"][0]["cost"]["usd"] = 0
    blocks, _ = bl.check(d)
    ok(any("0" in b for b in blocks), "⑫ 成本寫 0 → BLOCK（查不到要寫 NOT_MEASURED）")


def t_non_e1_is_blocked():
    d = bl.load()
    d["tasks"][0]["evidence"] = "E6"
    blocks, _ = bl.check(d)
    ok(any("E1" in b for b in blocks), "⑬ 他人自述（非 E1）不得進 benchmark 帳本")


def t_ledger_as_shipped_is_clean():
    blocks, _ = bl.check(bl.load())
    ok(not blocks, f"⑭ 現行帳本必須 0 BLOCK（實得 {blocks}）")


# ── 既有工具沒被搬壞 ──────────────────────────────────────────────────────
def t_ported_tools_still_run():
    ok(run("tools/validate.py").returncode == 0, "⑮ validate.py 搬遷後仍回 0")
    p = run("tools/completeness.py")
    ok(p.returncode == 0 and "75.5%" in p.stdout,
       "⑮ completeness.py 搬遷後分數不變（75.5%）——搬家不得改變量測結果")


def t_server_imports_and_finds_data():
    sys.path.insert(0, str(REPO / "tools"))
    import server  # noqa: E402
    ok(server.list_periods() == ["2026-08"], "⑯ server 找得到 data/radar/ 的期別")
    ok(server.load_period("2026-08") is not None, "⑯ server 讀得到當期資料")


def main() -> int:
    for fn in [v for k, v in sorted(globals().items()) if k.startswith("t_")]:
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            RESULTS.append((False, f"{fn.__name__} 拋出例外：{exc!r}"))

    print()
    for passed, name in RESULTS:
        print(f"  {'✅' if passed else '❌'}  {name}")
    bad = [n for p, n in RESULTS if not p]
    print(f"\n  {len(RESULTS) - len(bad)}/{len(RESULTS)} 通過\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
