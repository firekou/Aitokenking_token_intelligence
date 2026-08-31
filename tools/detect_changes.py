#!/usr/bin/env python3
"""平台型號變動偵測器 — S2 §3.1 的落地

★ 這支程式做的是「偵測」，不是「判讀」，更不是「發布」。

  S2 規格（`docs/00-token-cost-intelligence.md` §3.1）把這條鏈明確切成三段：

      偵測（自動） → 判讀（人工） → 發布（人工）
      ★ 三段不得合併。

  理由寫在上游紅線③「不得製造假 benchmark 或選擇性呈現結果」——
  **一個會自動發文的比較系統，遲早會發出一篇沒有人檢查過的比較。**
  所以本程式的輸出是一筆 `verdict: PENDING_HUMAN` 的 event 紀錄，
  它不會、也沒有能力把任何東西送到任何地方去。

★ 三個刻意的設計，全部是為了「不誤報」（規格的驗收條件就是這一句）：

  ① **端點缺席 ≠ 該類全部下架。**
     舊快照有 video 而新快照沒有（抓取失敗、權限變更、格式改版），
     正確結論是「這一類我們沒看到」，記為 `unknown`，**不是 37 個型號全部消失**。
     這正是 AFR 的 FIX-10 教訓（官方頁回 503 卻寫成「本期無發布」）的同一種錯誤。

  ② **換分類 ≠ 一新增一消失。**
     同一個 id 從 text 移到 image，是一筆 `moved_category`，不是兩筆事件。
     否則每次平台重整目錄，都會產生一份看起來很嚴重、實際什麼也沒發生的清單。

  ③ **「—」與 null 是同一個狀態：沒有公布價格。**
     它們之間的互換不是價格變動。

★ 一個不做的事：**不把變動數換算成風險百分比。**

  CR-07 已經證明過這個錯誤的代價——用「型號數量佔比」問退役風險得到 2.8%（REFUTED），
  用「實際花費」問同一件事得到 81.2%。**平均數掩蓋集中風險。**
  所以本程式輸出的 `counts` 一律附帶 `exposure_note`：
  **數量是數量，曝險要用花費加權，而那一層在 S5 Cost Engine，不在這裡。**

★ 價格欄位的已知缺口（ATKL-G13）：
  `price` 形如 `"2.5/7.5"`，**單位與是否含 cache 折扣皆未向平台確認**。
  因此本程式只回報「這個字串變了」與「在假設兩邊同單位下的方向」，
  **絕不輸出任何金額差**。標記為 `unit_verified: false`。

用法：
    python3 tools/detect_changes.py                      # 自動取 data/platform/ 最新兩份
    python3 tools/detect_changes.py A.json B.json        # 指定兩份
    python3 tools/detect_changes.py --write              # 另外寫出 event 紀錄
    python3 tools/detect_changes.py --json               # 只輸出 JSON

    退出碼恆為 0（偵測到變動不是失敗）；只有讀不到快照才回 2。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SNAPSHOTS = REPO / "data" / "platform"
EVENTS = REPO / "data" / "events"

# 這三個字面值都代表「沒有公布價格」，互換不算變動
NO_PRICE = {None, "", "—", "-", "–", "N/A", "n/a"}

EXPOSURE_NOTE = (
    "數量是數量，不是曝險。以型號數佔比判斷退役或成本風險已被 CR-07 否證"
    "（型號數 2.8% vs 實際花費 81.2%）。曝險必須以花費加權，那一層是 S5 Cost Engine。"
)


# ── 快照讀取與正規化 ──────────────────────────────────────────────────────
def norm_id(v) -> str:
    return " ".join(str(v or "").split()).lower()


def norm_price(v):
    """把各種「沒有價格」的寫法收斂成 None，其餘去空白。"""
    if isinstance(v, str):
        v = v.strip()
    return None if v in NO_PRICE else v


def index_snapshot(snap: dict) -> tuple[dict, set]:
    """→ ({(分類, model_id): {...}}, {有資料的分類})。

    ★ 鍵刻意是 (分類, id) 而不是 id：同一個 id 可能同時出現在兩個分類，
      只用 id 當鍵會讓其中一筆被安靜地覆蓋掉——那是「資料消失但沒有人發現」。
    """
    idx, present = {}, set()
    for kind, block in (snap.get("endpoints") or {}).items():
        if not isinstance(block, dict) or not isinstance(block.get("models"), list):
            continue  # 端點缺席／格式壞掉 → 不當成「這一類全空」
        present.add(kind)
        for m in block["models"]:
            mid = norm_id(m.get("id"))
            if not mid:
                continue
            idx[(kind, mid)] = {
                "id": m.get("id"),
                "category": kind,
                "owned_by": m.get("owned_by"),
                "provider": m.get("provider"),
                "context_length": m.get("context_length"),
                "price": norm_price(m.get("price")),
            }
    return idx, present


def parse_price_pair(p):
    """'2.5/7.5' → (2.5, 7.5)；解析不出來回 None。★ 單位未確認，只用來判方向。"""
    if not isinstance(p, str):
        return None
    parts = [x.strip() for x in p.split("/")]
    try:
        nums = [float(x) for x in parts]
    except ValueError:
        return None
    return tuple(nums) if nums else None


def price_direction(old, new):
    a, b = parse_price_pair(old), parse_price_pair(new)
    if not a or not b or len(a) != len(b):
        return "UNPARSEABLE"
    if all(y < x for x, y in zip(a, b)):
        return "down"
    if all(y > x for x, y in zip(a, b)):
        return "up"
    return "mixed"


# ── 主比對 ────────────────────────────────────────────────────────────────
def diff(old_snap: dict, new_snap: dict, old_name: str, new_name: str) -> dict:
    old, old_present = index_snapshot(old_snap)
    new, new_present = index_snapshot(new_snap)

    # ① 端點缺席 → 該分類判 unknown，兩邊都不比對，避免整批誤報
    unknown_cats = sorted((old_present | new_present) - (old_present & new_present))
    comparable = old_present & new_present

    def in_scope(key):
        return key[0] in comparable

    old_c = {k: v for k, v in old.items() if in_scope(k)}
    new_c = {k: v for k, v in new.items() if in_scope(k)}
    # id → 該 id 在可比對範圍內出現過的分類，用來把「換分類」與「新增／消失」分開
    old_by_id, new_by_id = {}, {}
    for (cat, mid) in old_c:
        old_by_id.setdefault(mid, set()).add(cat)
    for (cat, mid) in new_c:
        new_by_id.setdefault(mid, set()).add(cat)

    added, removed, moved, price_ch, ctx_ch, meta_ch = [], [], [], [], [], []
    moved_ids = set()

    for key in sorted(set(new_c) - set(old_c)):
        cat, mid = key
        rec = new_c[key]
        gone_from = sorted(old_by_id.get(mid, set()) - new_by_id.get(mid, set()))
        if gone_from:
            # ② 換分類：同一個 id 在舊快照的某分類存在、在新快照已不在那個分類
            moved.append({"id": rec["id"], "from": gone_from[0], "to": cat})
            moved_ids.add((gone_from[0], mid))
            continue
        added.append({"id": rec["id"], "category": cat,
                      "provider": rec["provider"], "price": rec["price"]})

    for key in sorted(set(old_c) - set(new_c)):
        if key in moved_ids:
            continue  # 已在 moved 記過一次
        rec = old_c[key]
        removed.append({"id": rec["id"], "category": rec["category"],
                        "provider": rec["provider"], "price": rec["price"]})

    for key in sorted(set(old_c) & set(new_c)):
        o, n = old_c[key], new_c[key]
        if o["price"] != n["price"]:
            price_ch.append({
                "id": n["id"], "category": n["category"], "provider": n["provider"],
                "from": o["price"], "to": n["price"],
                "direction": price_direction(o["price"], n["price"]),
                # ★ ATKL-G13：單位與 cache 折扣未經平台確認
                "unit_verified": False,
                "direction_assumes_same_unit": True,
                "note": "只回報字串變動與方向，不換算金額——單位未確認前任何金額差都是猜的",
            })
        if o["context_length"] != n["context_length"]:
            ctx_ch.append({"id": n["id"], "from": o["context_length"], "to": n["context_length"]})
        for field in ("provider", "owned_by"):
            if o[field] != n[field]:
                meta_ch.append({"id": n["id"], "field": field, "from": o[field], "to": n[field]})

    total = len(added) + len(removed) + len(moved) + len(price_ch) + len(ctx_ch) + len(meta_ch)
    ev_id = (f"EVT-{old_snap.get('measured_at', 'unknown')}"
             f"__{new_snap.get('measured_at', 'unknown')}")

    caveats = [
        "本紀錄為機器偵測結果，尚未經人判讀。偵測自動、判讀人工、發布人工——三段不得合併。",
        "價格變動僅為欄位字串比對；`price` 單位與 cache 折扣未向平台確認（ATKL-G13）。",
    ]
    if unknown_cats:
        caveats.append(
            f"分類 {', '.join(unknown_cats)} 只出現在其中一份快照，已整批排除比對並記為 unknown——"
            "「我們沒看到」不等於「它下架了」。")

    return {
        "event_id": ev_id,
        "schema": "atk-token-intelligence/event/v1",
        "detected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "verdict": "PENDING_HUMAN" if total else "NO_CHANGE",
        "published": False,
        "reviewed_by": None,
        "review_note": None,
        "from_snapshot": {"file": old_name, "measured_at": old_snap.get("measured_at"),
                          "evidence": old_snap.get("evidence")},
        "to_snapshot": {"file": new_name, "measured_at": new_snap.get("measured_at"),
                        "evidence": new_snap.get("evidence")},
        "compared_categories": sorted(comparable),
        "unknown_categories": unknown_cats,
        "counts": {"added": len(added), "removed": len(removed), "moved_category": len(moved),
                   "price_changed": len(price_ch), "context_changed": len(ctx_ch),
                   "metadata_changed": len(meta_ch), "total": total},
        "exposure_note": EXPOSURE_NOTE,
        "changes": {"added": added, "removed": removed, "moved_category": moved,
                    "price_changed": price_ch, "context_changed": ctx_ch,
                    "metadata_changed": meta_ch},
        "caveats": caveats,
    }


# ── CLI ───────────────────────────────────────────────────────────────────
def latest_two() -> list[Path]:
    return sorted(SNAPSHOTS.glob("platform-snapshot-*.json"))[-2:]


def render(ev: dict) -> str:
    c, out = ev["counts"], []
    out.append(f"\n  平台型號變動偵測 · {ev['from_snapshot']['measured_at']} → "
               f"{ev['to_snapshot']['measured_at']}\n")
    if ev["verdict"] == "NO_CHANGE":
        out.append("  ✅ 兩份快照在可比對分類上無差異\n")
    else:
        out.append(f"  判定：{ev['verdict']}（需人工判讀，本工具不發布任何東西）\n")
        for key, label in (("added", "新增型號"), ("removed", "消失型號"),
                           ("moved_category", "換分類"), ("price_changed", "價格欄位變動"),
                           ("context_changed", "context 變動"), ("metadata_changed", "詮釋資料變動")):
            items = ev["changes"][key]
            if not items:
                continue
            out.append(f"  {label}（{len(items)}）")
            for it in items[:12]:
                if key == "price_changed":
                    out.append(f"    · {it['id']}：{it['from']} → {it['to']}"
                               f"（方向 {it['direction']}，單位未確認）")
                elif key == "moved_category":
                    out.append(f"    · {it['id']}：{it['from']} → {it['to']}")
                elif key in ("context_changed", "metadata_changed"):
                    out.append(f"    · {it['id']}：{it.get('field', 'context_length')} "
                               f"{it['from']} → {it['to']}")
                else:
                    out.append(f"    · {it['id']}（{it['category']}／{it['provider']}）")
            if len(items) > 12:
                out.append(f"    …另有 {len(items) - 12} 筆")
            out.append("")
    if ev["unknown_categories"]:
        out.append(f"  ⬜ unknown 分類：{', '.join(ev['unknown_categories'])}"
                   "（只出現在一份快照，已排除比對）")
    out.append(f"  ★ {ev['exposure_note']}\n")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="平台型號變動偵測（離線比對兩份快照，不呼叫任何 API）")
    ap.add_argument("snapshots", nargs="*", help="兩份快照路徑；省略則取 data/platform/ 最新兩份")
    ap.add_argument("--write", action="store_true", help="把 event 紀錄寫進 data/events/")
    ap.add_argument("--json", action="store_true", help="只輸出 JSON")
    args = ap.parse_args()

    paths = [Path(p) for p in args.snapshots] if args.snapshots else latest_two()
    if len(paths) != 2:
        print("需要兩份快照才能比對。目前 data/platform/ 只有 "
              f"{len(list(SNAPSHOTS.glob('platform-snapshot-*.json')))} 份。\n"
              "★ 這不是錯誤，是還沒有東西可比——請先跑 tools/fetch_platform_models.py "
              "產生新快照（唯讀端點，不扣額度）。", file=sys.stderr)
        return 2
    for p in paths:
        if not p.is_file():
            print(f"讀不到快照：{p}", file=sys.stderr)
            return 2

    snaps = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    order = sorted(zip(snaps, paths), key=lambda t: str(t[0].get("measured_at") or ""))
    (old_s, old_p), (new_s, new_p) = order
    ev = diff(old_s, new_s, old_p.name, new_p.name)

    if args.json:
        print(json.dumps(ev, ensure_ascii=False, indent=2))
    else:
        print(render(ev))

    if args.write:
        EVENTS.mkdir(parents=True, exist_ok=True)
        out = EVENTS / f"{ev['event_id']}.json"
        out.write_text(json.dumps(ev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"✓ event 紀錄已寫入 {out.relative_to(REPO)}"
              f"（verdict={ev['verdict']}，等待人工判讀）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
