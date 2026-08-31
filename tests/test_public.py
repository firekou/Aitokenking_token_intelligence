#!/usr/bin/env python3
"""對外資料集與服務的回歸測試

★ 這個 repo 是公開的，所以測試的第一件事不是「功能對不對」，是「有沒有東西不該在這裡」。

  三道，方向都一樣——**寧可少給，不可多給**：

    ① 對外資料集不得含內部詞彙（人名、專案代號、內部路徑）
    ② 對外資料集不得含判讀層（`meaning`）——那整段是內部決策含義
    ③ 內部視圖（成本、預算煞車、待審佇列）預設不得對外，即使有人忘了設環境變數

用法：python3 tests/test_public.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import server  # noqa: E402

FORBIDDEN = [
    "Frank", "Edwin", "Alice", "Kappa", "Vincent", "Jet", "Lauren", "Penny",
    "Yulenda", "Rex", "GXS", "OSAR", "MHL", "AIGK", "Kit-GOV", "DRAMA-",
    "ATKL", "PF-1", "PF-3", "兌心", "虛擬策略", "報價單", "我方",
    "virtual-strategy-lab", "aitokenking_mediahouse",
]

RESULTS: list[tuple[bool, str]] = []


def ok(cond, name):
    RESULTS.append((bool(cond), name))


def blob(x) -> str:
    return json.dumps(x, ensure_ascii=False)


def t_public_dataset_has_no_internal_terms():
    for f in sorted((REPO / "public" / "radar").glob("*.json")):
        text = f.read_text(encoding="utf-8")
        hits = [b for b in FORBIDDEN if b in text]
        ok(not hits, f"① {f.name} 不得含內部詞彙（實得 {hits}）")


def t_public_dataset_has_no_meaning():
    for f in sorted((REPO / "public" / "radar").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        ok(all("meaning" not in x for x in d["features"]),
           f"② {f.name} 的每一筆都不得帶 meaning")
        ok(d.get("_public_build", {}).get("known_omission"),
           f"② {f.name} 必須自己講出少了什麼——缺不畫成零")


def t_no_internal_data_dirs_in_repo():
    for p in ("data/radar", "data/platform", "data/benchmarks", "data/events"):
        ok(not (REPO / p).exists(),
           f"③ 公開 repo 不得存在內部資料目錄 {p}")


def t_server_defaults_to_public():
    ok(server.INTERNAL is False,
       "④ 未設 INTERNAL 時必須是對外模式——預設值必須是最嚴格的那一個")
    ok(server.DATA_DIR == REPO / "public" / "radar",
       "④ 對外模式必須讀 public/radar/")


def t_served_pages_have_no_internal_terms():
    periods = server.list_periods()
    ok(periods, "⑤ 至少有一期資料")
    html = server.render_home(periods[0], server.load_period(periods[0]), periods).decode()
    hits = [b for b in FORBIDDEN if b in html]
    ok(not hits, f"⑤ 首頁 HTML 不得含內部詞彙（實得 {hits}）")
    src = server.render_sources().decode()
    hits = [b for b in FORBIDDEN if b in src]
    ok(not hits, f"⑤ 資訊源頁不得含內部詞彙（實得 {hits}）")


def t_sources_registry_is_honest():
    d = server.load_sources()
    ok(d and d.get("sources"), "⑥ 資訊源清單存在")
    ok(d.get("known_gaps"), "⑥ 資訊源清單必須列出已知缺口——公開缺口才有機會被補")
    blocked = [s for s in d["sources"] if s.get("status") in ("blocked", "unknown")]
    ok(blocked, "⑥ 取不到的來源必須留在清單上，不得刪掉——"
                "取得失敗 ≠ 未發布，把它刪掉等於謊稱涵蓋完整")


def t_fetch_policy_forbids_disguise():
    d = server.load_sources()
    pol = blob(d.get("fetch_policy"))
    ok("robots.txt" in pol, "⑦ 抓取原則必須明訂先讀 robots.txt")
    ok("不偽裝" in pol or "偽裝" in pol, "⑦ 抓取原則必須明訂不偽裝身分")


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
